// Command loadtest drives POST /v1/decide with a realistic request mix at
// increasing open-loop rates and reports latency percentiles, throughput and
// error rates (TODO: "Load test of the decision API").
//
//	go run ./cmd/loadtest -rates 500,1000,2000,4000 -duration 10s
//	go run ./cmd/loadtest -redis redis://127.0.0.1:6390/0 -rates 2000
//	go run ./cmd/loadtest -url http://127.0.0.1:8080 -key fp_test_dev
//
// By default it starts decide in-process (production packages, loopback
// HTTP, in-memory stores); -redis points every Redis-backed store at a real
// Redis; -url targets a running decide instead. -pause-cmd/-resume-cmd run a
// command (e.g. `docker pause`) at -pause-at/-resume-at into each step, and
// -window prints a per-window timeline, to show what a stalled Redis costs.
// See docs/perf/README.md for the method and the measured numbers.
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/api"
)

type config struct {
	url, key, redis, bots, mix, site string
	rates                            []int
	duration, warmup, timeout        time.Duration
	window                           time.Duration
	maxInflight, visitors, breaker   int
	storeTimeout                     time.Duration
	pauseAt, resumeAt                time.Duration
	pauseCmd, resumeCmd              string
	jsonOut, name, logLevel          string
}

func main() {
	var c config
	var rates string
	flag.StringVar(&c.url, "url", "", "target a running decide (base URL); empty = start decide in-process")
	flag.StringVar(&c.key, "key", "fp_test_dev", "secret key for GET /v1/license (with -url)")
	flag.StringVar(&c.redis, "redis", "", "in-process only: Redis URL for every Redis-backed store (empty = in-memory)")
	flag.StringVar(&c.bots, "bots", "../../packages/bots/bots.json", "bots.json the in-process decide loads and the bot class draws from")
	flag.StringVar(&c.mix, "mix", "human=60,bot=20,unknown=15,signed=5", "request mix weights")
	flag.StringVar(&c.site, "site", "site_dev", "site id in the request bodies")
	flag.StringVar(&rates, "rates", "500,1000,2000,4000", "comma-separated target rates (requests/s), one step each")
	flag.DurationVar(&c.duration, "duration", 10*time.Second, "measured duration per step")
	flag.DurationVar(&c.warmup, "warmup", 2*time.Second, "unmeasured warm-up per step at the step's rate")
	flag.DurationVar(&c.timeout, "timeout", time.Second, "client timeout per request (counted as a transport error)")
	flag.DurationVar(&c.window, "window", 0, "print a timeline with this window (e.g. 1s)")
	flag.IntVar(&c.maxInflight, "max-inflight", 4096, "client concurrency cap; requests beyond it are dropped and counted")
	flag.IntVar(&c.visitors, "visitors", 20000, "size of the human visitor pool")
	flag.DurationVar(&c.storeTimeout, "store-timeout", api.DefaultStoreTimeout, "in-process only: REDIS_HOT_PATH_TIMEOUT")
	flag.DurationVar(&c.pauseAt, "pause-at", 0, "run -pause-cmd this long into each measured step")
	flag.DurationVar(&c.resumeAt, "resume-at", 0, "run -resume-cmd this long into each measured step")
	flag.StringVar(&c.pauseCmd, "pause-cmd", "", "shell command run at -pause-at (e.g. docker pause fp-load-redis)")
	flag.StringVar(&c.resumeCmd, "resume-cmd", "", "shell command run at -resume-at")
	flag.StringVar(&c.jsonOut, "json", "", "write the results as JSON to this file")
	flag.StringVar(&c.name, "name", "", "label for the steps (default: memory / redis / url)")
	flag.IntVar(&c.breaker, "breaker", 50, "in-process only: REDIS_BREAKER_FAILURES (0 = no breaker)")
	flag.StringVar(&c.logLevel, "log", "error", "in-process decide log level on stderr (debug | info | warn | error)")
	flag.Parse()

	var level slog.Level
	if err := level.UnmarshalText([]byte(c.logLevel)); err != nil {
		fatalf("bad -log %q", c.logLevel)
	}
	slog.SetDefault(slog.New(slog.NewTextHandler(os.Stderr, &slog.HandlerOptions{Level: level})))
	for _, r := range strings.Split(rates, ",") {
		n, err := strconv.Atoi(strings.TrimSpace(r))
		if err != nil || n <= 0 {
			fatalf("bad rate %q", r)
		}
		c.rates = append(c.rates, n)
	}
	cum, err := parseMix(c.mix)
	if err != nil {
		fatalf("%v", err)
	}
	bots, err := botClaims(c.bots)
	if err != nil {
		fatalf("bots: %v", err)
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	var (
		target, jwt string
		sg          *signer
		trips       = func() int64 { return 0 }
	)
	if c.url == "" {
		p, err := startInProcess(ctx, c.bots, c.redis, c.storeTimeout, c.breaker)
		if err != nil {
			fatalf("in-process decide: %v", err)
		}
		defer p.Close()
		target, jwt, sg = p.URL, p.JWT, p.Signer
		if p.Breaker != nil {
			trips = p.Breaker.Trips
		}
		if p.RedisRTT != "" {
			fmt.Fprintf(os.Stderr, "redis PING round trip: %s\n", p.RedisRTT)
		}
		if c.name == "" {
			c.name = map[bool]string{true: "memory", false: "redis"}[c.redis == ""]
		}
	} else {
		target = strings.TrimRight(c.url, "/")
		jwt, err = fetchLicense(target, c.key)
		if err != nil {
			fatalf("license: %v", err)
		}
		sg = externalSigner()
		if c.name == "" {
			c.name = "url"
		}
	}

	client := &http.Client{Timeout: c.timeout, Transport: &http.Transport{
		MaxIdleConns: c.maxInflight, MaxIdleConnsPerHost: c.maxInflight, IdleConnTimeout: 90 * time.Second,
	}}
	fmt.Fprintf(os.Stderr, "target %s  mix %s  go %s  GOMAXPROCS %d\n", target, c.mix, runtime.Version(), runtime.GOMAXPROCS(0))

	var results []Result
	for _, rate := range c.rates {
		if ctx.Err() != nil {
			break
		}
		if c.warmup > 0 {
			runStep(ctx, client, target, jwt, &c, cum, bots, sg, rate, c.warmup, false)
		}
		before := trips()
		r := runStep(ctx, client, target, jwt, &c, cum, bots, sg, rate, c.duration, true)
		r.BreakerTrips = trips() - before
		results = append(results, r)
		fmt.Fprintf(os.Stderr, "%s %d rps: p50 %.2f  p99 %.2f  p99.9 %.2f ms  errors %.3f %%  breaker trips %d\n",
			r.Name, rate, r.P50, r.P99, r.P999, r.ErrorRate, r.BreakerTrips)
	}
	printTable(os.Stdout, results)
	for _, r := range results {
		printTimeline(os.Stdout, r)
	}
	if c.jsonOut != "" {
		data, _ := json.MarshalIndent(results, "", "  ")
		if err := os.WriteFile(c.jsonOut, data, 0o644); err != nil {
			fatalf("json: %v", err)
		}
	}
}

func fatalf(format string, args ...any) {
	fmt.Fprintf(os.Stderr, "loadtest: "+format+"\n", args...)
	os.Exit(2)
}

func fetchLicense(target, key string) (string, error) {
	req, _ := http.NewRequest(http.MethodGet, target+"/v1/license", nil)
	req.Header.Set("Authorization", "Bearer "+key)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return "", err
	}
	defer resp.Body.Close()
	var out struct {
		JWT string `json:"jwt"`
	}
	if resp.StatusCode != http.StatusOK {
		return "", fmt.Errorf("HTTP %d", resp.StatusCode)
	}
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil || out.JWT == "" {
		return "", fmt.Errorf("no jwt in response")
	}
	return out.JWT, nil
}

// externalSigner signs with a throwaway key claiming chatgpt.com: a remote
// decide cannot verify it (the key is not in OpenAI's directory), so the
// signed class there measures the parse-and-reject path, not a verification.
func externalSigner() *signer {
	p, err := startSignerOnly()
	if err != nil {
		fatalf("signer: %v", err)
	}
	return p
}

type decideOut struct {
	Verdict string `json:"verdict"`
	Reason  string `json:"reason"`
}

// runStep sends rate requests/s for d (open loop) and returns the summary
// (measured) or nothing useful (warm-up).
func runStep(ctx context.Context, client *http.Client, target, jwt string, c *config, cum []float64,
	bots []botClaim, sg *signer, rate int, d time.Duration, measured bool) Result {
	n := int(int64(rate) * int64(d) / int64(time.Second))
	samples := make([]sample, n)
	var (
		filled   atomic.Int64
		dropped  atomic.Int64
		wg       sync.WaitGroup
		vmu      sync.Mutex
		verdicts = map[string]int{}
	)
	sem := make(chan struct{}, c.maxInflight)
	auth := "Bearer " + jwt
	url := target + "/v1/decide"

	if measured && (c.pauseCmd != "" || c.resumeCmd != "") {
		go hook(ctx, c.pauseAt, c.pauseCmd)
		go hook(ctx, c.resumeAt, c.resumeCmd)
	}

	// Several dispatchers, each owning an interleaved slice of the schedule,
	// so building bodies (JSON, signatures) never limits the send rate.
	dispatchers := max(1, min(runtime.GOMAXPROCS(0)/2, rate/250))
	start := time.Now().Add(5 * time.Millisecond)
	var dw sync.WaitGroup
	for di := range dispatchers {
		dw.Add(1)
		go func() {
			defer dw.Done()
			mix := newMix(cum, uint64(time.Now().UnixNano())+uint64(di), c.visitors, bots, sg, c.site)
			for i := di; i < n; i += dispatchers {
				if ctx.Err() != nil {
					return
				}
				at := time.Duration(int64(i) * int64(time.Second) / int64(rate))
				class, body := mix.Next(uint64(i))
				if wait := time.Until(start.Add(at)); wait > 0 {
					time.Sleep(wait)
				}
				select {
				case sem <- struct{}{}:
				default:
					dropped.Add(1)
					continue
				}
				wg.Add(1)
				go func() {
					defer func() { <-sem; wg.Done() }()
					intended := start.Add(at)
					outcome, verdict := send(client, url, auth, body)
					lat := time.Since(intended)
					if !measured {
						return
					}
					k := filled.Add(1) - 1
					samples[k] = sample{at: at, latency: lat, class: classIndex(class), outcome: outcome}
					vmu.Lock()
					verdicts[verdict]++
					vmu.Unlock()
				}()
			}
		}()
	}
	dw.Wait()
	wg.Wait()
	if !measured {
		return Result{}
	}
	r := summarize(c.name, rate, d, samples[:filled.Load()], int(dropped.Load()), verdicts, c.window)
	for i := range r.Timeline {
		sec := time.Duration(r.Timeline[i].Second) * time.Second
		if c.pauseCmd != "" && sec <= c.pauseAt && c.pauseAt < sec+c.window {
			r.Timeline[i].Note = "pause: " + c.pauseCmd
		}
		if c.resumeCmd != "" && sec <= c.resumeAt && c.resumeAt < sec+c.window {
			r.Timeline[i].Note = "resume: " + c.resumeCmd
		}
	}
	return r
}

func hook(ctx context.Context, at time.Duration, cmd string) {
	if cmd == "" {
		return
	}
	select {
	case <-ctx.Done():
		return
	case <-time.After(at):
	}
	if out, err := exec.Command("sh", "-c", cmd).CombinedOutput(); err != nil {
		fmt.Fprintf(os.Stderr, "hook %q: %v: %s\n", cmd, err, out)
	}
}

func classIndex(c string) uint8 {
	for i, x := range classes {
		if x == c {
			return uint8(i)
		}
	}
	return 0
}

func send(client *http.Client, url, auth string, body []byte) (uint8, string) {
	req, err := http.NewRequest(http.MethodPost, url, bytes.NewReader(body))
	if err != nil {
		return outTransport, "error"
	}
	req.Header.Set("Authorization", auth)
	req.Header.Set("Content-Type", "application/json")
	resp, err := client.Do(req)
	if err != nil {
		return outTransport, "error:" + errKind(err)
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(resp.Body)
	if err != nil {
		return outTransport, "error:" + errKind(err)
	}
	if resp.StatusCode != http.StatusOK {
		return outHTTP, "http_" + strconv.Itoa(resp.StatusCode)
	}
	var out decideOut
	if json.Unmarshal(data, &out) != nil || out.Verdict == "" {
		return outHTTP, "bad_body"
	}
	if strings.HasPrefix(out.Reason, "error:") {
		return outFailOpen, out.Verdict
	}
	return outOK, out.Verdict
}

// errKind buckets a transport error for the verdict counts.
func errKind(err error) string {
	var ne net.Error
	msg := err.Error()
	switch {
	case errors.As(err, &ne) && ne.Timeout():
		return "timeout"
	case strings.Contains(msg, "connection reset"):
		return "reset"
	case strings.Contains(msg, "connection refused"):
		return "refused"
	case strings.Contains(msg, "EOF"):
		return "eof"
	case strings.Contains(msg, "can't assign requested address"):
		return "no_ephemeral_port"
	default:
		return "other"
	}
}
