package chaos

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"sort"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"
)

const (
	decideTimeout = 25 * time.Millisecond  // every SDK's hard decide budget
	readyTimeout  = 500 * time.Millisecond // every SDK's boot wait for the license
	requestsPer   = 10

	// Shortened for the test (production: 5 min, 5 s first retry, 10 s budget).
	keepAliveEvery = 200 * time.Millisecond
	licenseRetry   = 100 * time.Millisecond
	licenseTimeout = 300 * time.Millisecond // Node and Python only; Go and Ruby keep their 10 s
)

// driverEnv tells every driver the shortened keep-alive and license timings.
var driverEnv = []string{
	"CHAOS_KEEPALIVE_MS=" + strconv.Itoa(int(keepAliveEvery/time.Millisecond)),
	"CHAOS_LICENSE_RETRY_MS=" + strconv.Itoa(int(licenseRetry/time.Millisecond)),
	"CHAOS_LICENSE_TIMEOUT_MS=" + strconv.Itoa(int(licenseTimeout/time.Millisecond)),
}

var (
	repo   = filepath.Join("..", "..")
	slack  = envDuration("CHAOS_SLACK_MS", 50*time.Millisecond)
	report []row
	repMu  sync.Mutex
)

func envDuration(key string, def time.Duration) time.Duration {
	if v, err := strconv.Atoi(os.Getenv(key)); err == nil && v >= 0 {
		return time.Duration(v) * time.Millisecond
	}
	return def
}

// TestMain doubles as the PoP process: the harness re-executes the test
// binary with CHAOS_POP_ADDR set, so ModeKill can SIGKILL a real process.
func TestMain(m *testing.M) {
	if addr := os.Getenv("CHAOS_POP_ADDR"); addr != "" {
		ServePoP(addr, os.Getenv("CHAOS_POP_MODE"), os.Getenv("CHAOS_POP_LICENSE"))
		return
	}
	code := m.Run()
	if out := os.Getenv("CHAOS_REPORT"); out != "" && len(report) > 0 {
		if err := os.WriteFile(out, []byte(renderReport()), 0o644); err != nil {
			fmt.Fprintln(os.Stderr, "chaos report:", err)
		}
	}
	os.Exit(code)
}

// ---- the PoP child process ----

type pop struct {
	addr string
	cmd  *exec.Cmd
	done chan struct{}
}

func freeAddr(t *testing.T) string {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	return ln.Addr().String()
}

func startPoP(t *testing.T, addr, mode, license string) *pop {
	t.Helper()
	cmd := exec.Command(os.Args[0], "-test.run=^$")
	cmd.Env = append(os.Environ(), "CHAOS_POP_ADDR="+addr, "CHAOS_POP_MODE="+mode, "CHAOS_POP_LICENSE="+license)
	stdout, _ := cmd.StdoutPipe()
	cmd.Stderr = io.Discard
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	p := &pop{addr: addr, cmd: cmd, done: make(chan struct{})}
	go func() { cmd.Wait(); close(p.done) }()
	line, err := bufio.NewReader(stdout).ReadString('\n')
	if err != nil || !strings.HasPrefix(line, "listening") {
		cmd.Process.Kill()
		t.Fatalf("pop did not start on %s: %q %v", addr, line, err)
	}
	go io.Copy(io.Discard, stdout)
	t.Cleanup(p.stop)
	return p
}

func (p *pop) stop() {
	select {
	case <-p.done:
	default:
		p.cmd.Process.Kill()
		<-p.done
	}
}

func (p *pop) url() string { return "http://" + p.addr }

func (p *pop) control(t *testing.T, q string) map[string]int64 {
	t.Helper()
	resp, err := http.Get(p.url() + "/_chaos?" + q)
	if err != nil {
		t.Fatalf("pop control %s: %v", q, err)
	}
	defer resp.Body.Close()
	var out struct {
		Hits map[string]int64 `json:"hits"`
	}
	json.NewDecoder(resp.Body).Decode(&out)
	return out.Hits
}

func (p *pop) decideHits(t *testing.T) int64 { return p.control(t, "")["/v1/decide"] }

// ---- SDK drivers ----

type result struct {
	ID      int     `json:"id"`
	Passed  bool    `json:"passed"`
	MS      float64 `json:"ms"`
	Source  string  `json:"source"`
	Verdict string  `json:"verdict"`
	Err     string  `json:"err"`
	Ready   bool    `json:"ready"`
}

type driver struct {
	cmd   *exec.Cmd
	in    io.WriteCloser
	lines chan string
	next  int
}

type sdk struct {
	name  string
	check func() error
	argv  func(api string) []string
}

func lookPath(bin string) error { _, err := exec.LookPath(bin); return err }

func sdks(t *testing.T) []sdk {
	nodeDist := filepath.Join(repo, "packages", "sdk-node", "dist", "index.js")
	goDriver := filepath.Join(t.TempDir(), "godriver")
	var goErr error
	var goOnce sync.Once
	return []sdk{
		{"node", func() error {
			if err := lookPath("node"); err != nil {
				return err
			}
			if _, err := os.Stat(nodeDist); err != nil {
				return fmt.Errorf("%s missing: run pnpm --filter @fencepost/node build", nodeDist)
			}
			return nil
		}, func(api string) []string { return []string{"node", "drivers/node.mjs", nodeDist, api} }},
		{"python", func() error { return lookPath("uv") },
			func(api string) []string {
				return []string{"uv", "run", "--quiet", "--project", filepath.Join(repo, "packages", "sdk-python"),
					"python", "drivers/python_driver.py", api}
			}},
		{"go", func() error {
			goOnce.Do(func() {
				out, err := exec.Command("go", "build", "-o", goDriver, "./drivers/godriver").CombinedOutput()
				if err != nil {
					goErr = fmt.Errorf("build godriver: %v: %s", err, out)
				}
			})
			return goErr
		}, func(api string) []string { return []string{goDriver, api} }},
		{"ruby", func() error { return lookPath("ruby") },
			func(api string) []string {
				return []string{"ruby", "-I", filepath.Join(repo, "packages", "sdk-ruby", "lib"), "drivers/ruby_driver.rb", api}
			}},
		{"php", func() error { return lookPath("php") },
			func(api string) []string {
				return []string{"php", "drivers/php_driver.php", filepath.Join(repo, "packages", "sdk-php", "src"), api}
			}},
	}
}

func startDriver(t *testing.T, s sdk, api string) *driver {
	t.Helper()
	argv := s.argv(api)
	cmd := exec.Command(argv[0], argv[1:]...)
	cmd.Env = append(os.Environ(), driverEnv...)
	in, _ := cmd.StdinPipe()
	stdout, _ := cmd.StdoutPipe()
	cmd.Stderr = io.Discard
	if err := cmd.Start(); err != nil {
		t.Fatalf("start %s driver: %v", s.name, err)
	}
	d := &driver{cmd: cmd, in: in, lines: make(chan string, 16)}
	go func() {
		sc := bufio.NewScanner(stdout)
		for sc.Scan() {
			d.lines <- sc.Text()
		}
		close(d.lines)
	}()
	t.Cleanup(func() { in.Close(); cmd.Process.Kill(); cmd.Wait() })
	select {
	case l, ok := <-d.lines:
		var r result
		if !ok || json.Unmarshal([]byte(l), &r) != nil || !r.Ready {
			t.Fatalf("%s driver not ready: %q", s.name, l)
		}
	case <-time.After(60 * time.Second):
		t.Fatalf("%s driver did not start", s.name)
	}
	return d
}

// do sends one request through the SDK. A driver that does not answer in
// 10 s counts as a hung request (the SDK did not fail open).
func (d *driver) do(t *testing.T) result {
	t.Helper()
	d.next++
	id := d.next
	ip := fmt.Sprintf("84.%d.%d.%d", 112+id/65536%64, id/256%256, id%256)
	ua := "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0 Safari/537.36 r" + strconv.Itoa(id)
	fmt.Fprintf(d.in, `{"id":%d,"ip":%q,"ua":%q}`+"\n", id, ip, ua)
	timeout := time.After(10 * time.Second)
	for {
		select {
		case l, ok := <-d.lines:
			if !ok {
				return result{ID: id, Err: "driver exited", MS: 0}
			}
			var r result
			if json.Unmarshal([]byte(l), &r) == nil && r.ID == id {
				if os.Getenv("CHAOS_VERBOSE") != "" {
					t.Logf("request %d: %s", id, l)
				}
				return r
			}
		case <-timeout:
			return result{ID: id, Err: "no answer within 10 s", MS: 10000}
		}
	}
}

// keepAlive asks the PHP driver to run its keepAlive() once, the way cron
// would (PHP has no timer of its own). Passed = decide accepted it.
func (d *driver) keepAlive(t *testing.T) result {
	t.Helper()
	d.next++
	id := d.next
	fmt.Fprintf(d.in, `{"id":%d,"keepalive":true}`+"\n", id)
	timeout := time.After(10 * time.Second)
	for {
		select {
		case l, ok := <-d.lines:
			if !ok {
				return result{ID: id, Err: "driver exited"}
			}
			var r result
			if json.Unmarshal([]byte(l), &r) == nil && r.ID == id {
				return r
			}
		case <-timeout:
			return result{ID: id, Err: "keepAlive() did not return within 10 s", MS: 10000}
		}
	}
}

// ---- report ----

type row struct {
	SDK, Mode string
	N, Passed int
	P50, Max  float64
	Budget    time.Duration
	Sources   string
	Note      string
	OK        bool
}

// recordBoot is record for the boot rows, where the budget bounds the total
// wait of all requests: the ready timeout is paid once, not per request.
func recordBoot(t *testing.T, sdkName, mode string, rs []result, budget time.Duration) row {
	t.Helper()
	var total float64
	for _, x := range rs {
		total += x.MS
	}
	note := fmt.Sprintf("total wait %.0f ms over %d requests", total, len(rs))
	return recordWith(t, sdkName, mode, rs, budget, note, time.Duration(total*float64(time.Millisecond)))
}

func record(t *testing.T, sdkName, mode string, rs []result, budget time.Duration, note string) row {
	t.Helper()
	return recordWith(t, sdkName, mode, rs, budget, note, -1)
}

func recordWith(t *testing.T, sdkName, mode string, rs []result, budget time.Duration, note string,
	spent time.Duration) row {
	t.Helper()
	r := row{SDK: sdkName, Mode: mode, N: len(rs), Budget: budget, Note: note}
	var ms []float64
	src := map[string]bool{}
	var errs []string
	for _, x := range rs {
		if x.Passed {
			r.Passed++
		}
		if x.Err != "" {
			errs = append(errs, x.Err)
		}
		ms = append(ms, x.MS)
		if x.Source != "" {
			src[x.Source] = true
		}
	}
	slices.Sort(ms)
	if len(ms) > 0 {
		r.P50, r.Max = ms[len(ms)/2], ms[len(ms)-1]
	}
	keys := make([]string, 0, len(src))
	for k := range src {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	r.Sources = strings.Join(keys, ",")
	if spent < 0 {
		spent = time.Duration(r.Max * float64(time.Millisecond))
	}
	r.OK = r.Passed == r.N && spent <= budget
	if len(errs) > 0 {
		r.Note = strings.TrimSpace(r.Note + " " + errs[0])
	}
	if !r.OK {
		t.Errorf("%s/%s: %d/%d passed, max %.1f ms, budget %v: %s", sdkName, mode, r.Passed, r.N, r.Max, budget, r.Note)
	}
	repMu.Lock()
	report = append(report, r)
	repMu.Unlock()
	return r
}

func renderReport() string {
	var b strings.Builder
	b.WriteString("| SDK | failure mode | requests | passed (fail-open) | p50 ms | max ms | budget | SDK source | result | note |\n")
	b.WriteString("| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |\n")
	for _, r := range report {
		res := "ok"
		if !r.OK {
			res = "**FAIL**"
		}
		fmt.Fprintf(&b, "| %s | %s | %d | %d | %.1f | %.1f | %d ms | %s | %s | %s |\n", r.SDK, r.Mode, r.N, r.Passed,
			r.P50, r.Max, r.Budget.Milliseconds(), r.Sources, res, r.Note)
	}
	return b.String()
}

// ---- the test ----

var failureModes = []string{ModeSlow, ModeHang, ModeStall, ModeGarbage, ModeBadJSON, ModeHTTP500, ModeReset}

func TestChaos(t *testing.T) {
	if testing.Short() {
		t.Skip("chaos test starts real SDK runtimes; skipped with -short")
	}
	only := os.Getenv("CHAOS_SDKS") // e.g. "node,python"
	for _, s := range sdks(t) {
		t.Run(s.name, func(t *testing.T) {
			if only != "" && !slices.Contains(strings.Split(only, ","), s.name) {
				t.Skip("not in CHAOS_SDKS")
			}
			if err := s.check(); err != nil {
				t.Skipf("%s SDK unavailable: %v", s.name, err)
			}
			runSDK(t, s)
		})
	}
}

func runSDK(t *testing.T, s sdk) {
	budget := decideTimeout + slack
	p := startPoP(t, freeAddr(t), ModeOK, "ok")
	d := startDriver(t, s, p.url())

	waitHealthy := func(what string) time.Duration {
		start := time.Now()
		base := p.decideHits(t)
		for time.Since(start) < 5*time.Second {
			r := d.do(t)
			if r.Passed && p.decideHits(t) > base {
				return time.Since(start)
			}
			time.Sleep(50 * time.Millisecond)
		}
		t.Errorf("%s: SDK never reached decide again after %s", s.name, what)
		return -1
	}
	waitHealthy("boot")

	var base []result
	for range requestsPer {
		base = append(base, d.do(t))
	}
	record(t, s.name, "healthy PoP", base, budget, "")

	for _, mode := range failureModes {
		p.control(t, "mode="+mode)
		var rs []result
		for range requestsPer {
			rs = append(rs, d.do(t))
		}
		p.control(t, "mode="+ModeOK)
		rec := waitHealthy(mode)
		record(t, s.name, mode, rs, budget, fmt.Sprintf("back on decide %.0f ms after the PoP recovered", ms(rec)))
	}

	// Kill the PoP with a decision in flight, then call into the dead port,
	// then bring a new PoP up on the same address.
	p.control(t, "mode="+ModeKill)
	killed := []result{d.do(t)}
	select {
	case <-p.done:
	case <-time.After(5 * time.Second):
		t.Fatalf("%s: PoP did not die", s.name)
	}
	for range requestsPer - 1 {
		killed = append(killed, d.do(t))
	}
	p = startPoP(t, p.addr, ModeOK, "ok")
	rec := waitHealthy("restart")
	record(t, s.name, "kill mid-request, then refused", killed, budget,
		fmt.Sprintf("back on decide %.0f ms after the restart", ms(rec)))

	p = keepAliveModes(t, s, p, d, budget, waitHealthy)
	p.stop()

	// Boot without a PoP, and with a PoP whose license endpoint hangs: the
	// first requests wait at most the SDK's ready timeout.
	bootBudget := readyTimeout + 2*slack
	down := startDriver(t, s, "http://"+freeAddr(t))
	var rs []result
	for range 3 {
		rs = append(rs, down.do(t))
	}
	recordBoot(t, s.name, "boot: PoP down", rs, bootBudget)

	hp := startPoP(t, freeAddr(t), ModeOK, "hang")
	hung := startDriver(t, s, hp.url())
	rs = nil
	for range 5 {
		rs = append(rs, hung.do(t))
	}
	recordBoot(t, s.name, "boot: license hangs", rs, bootBudget)
	hp.stop()

	// A failed boot license fetch is retried with a capped backoff, not only
	// at the 6 h refresh (PHP retries inline after 1 min and is left out).
	if s.name != "php" {
		licenseRecovers(t, s, "503", "boot: license 503 for 1 s, then recovers", 5*time.Second)
		// The license fetch has a budget of its own: 300 ms in the Node and
		// Python drivers, the built-in 10 s in Go and Ruby.
		hangFor := licenseTimeout
		if s.name == "go" || s.name == "ruby" {
			hangFor = 10 * time.Second
		}
		licenseRecovers(t, s, "hang", "boot: license hangs for 1 s, then recovers", hangFor+3*time.Second)
	}
}

// keepAliveModes: the idle keep-alive reaches decide, and a heartbeat that
// hangs or kills the PoP never costs a request anything or crashes the SDK.
// Returns the PoP that is running afterwards.
func keepAliveModes(t *testing.T, s sdk, p *pop, d *driver, budget time.Duration,
	waitHealthy func(string) time.Duration) *pop {
	php := s.name == "php"
	// idle lets the keep-alive run for dur; for PHP the harness is the cron job.
	idle := func(dur time.Duration) (calls []result) {
		end := time.Now().Add(dur)
		for time.Now().Before(end) {
			if php {
				calls = append(calls, d.keepAlive(t))
			}
			time.Sleep(keepAliveEvery)
		}
		return calls
	}
	beats := func(p *pop) int64 { return p.control(t, "")["/v1/heartbeat"] }
	requests := func() []result {
		var rs []result
		for range requestsPer {
			rs = append(rs, d.do(t))
		}
		return rs
	}
	check := func(mode string, rs []result, ok bool, note string) {
		record(t, s.name, mode, rs, budget, note)
		if !ok {
			t.Errorf("%s/%s: %s", s.name, mode, note)
			repMu.Lock()
			report[len(report)-1].OK = false
			repMu.Unlock()
		}
	}

	before := beats(p)
	calls := idle(6 * keepAliveEvery)
	n := beats(p) - before
	note := fmt.Sprintf("%d heartbeats in %d ms idle", n, (6 * keepAliveEvery).Milliseconds())
	if php {
		note += fmt.Sprintf(" (%d keepAlive() calls, as from cron)", len(calls))
	}
	check("keep-alive: idle site", requests(), n >= 2, note)

	// Heartbeats hang: requests in between go to decide as usual.
	p.control(t, "hb="+ModeHang)
	idle(3 * keepAliveEvery)
	decided := p.decideHits(t)
	rs := requests()
	used := p.decideHits(t) - decided
	p.control(t, "hb="+ModeOK)
	// A heartbeat holding a shared connection or lock would keep every
	// request from decide for its 5 s budget. A single miss is no such sign:
	// on a loaded machine a decide call sometimes misses its 25 ms with a
	// healthy heartbeat too (and fails open, which record checks).
	check("keep-alive: heartbeat hangs", rs, used >= requestsPer/2,
		fmt.Sprintf("%d of %d requests decided by the PoP meanwhile", used, requestsPer))

	// A heartbeat kills the PoP: requests fail open, the SDK keeps running
	// and keeps sending heartbeats to the restarted PoP.
	p.control(t, "hb="+ModeKill)
	// A heartbeat still hanging from the step before holds the next one back
	// until its own 5 s budget ends.
	deadline := time.Now().Add(5*time.Second + 10*keepAliveEvery)
	died := false
	for !died && time.Now().Before(deadline) {
		if php {
			d.keepAlive(t)
		}
		select {
		case <-p.done:
			died = true
		case <-time.After(keepAliveEvery / 4):
		}
	}
	if !died {
		t.Errorf("%s: no heartbeat reached the PoP to kill it", s.name)
		p.stop()
	}
	rs = requests()
	p = startPoP(t, p.addr, ModeOK, "ok")
	rec := waitHealthy("heartbeat kill")
	before = beats(p)
	idle(6 * keepAliveEvery)
	n = beats(p) - before
	check("keep-alive: a heartbeat kills the PoP", rs, died && n >= 1,
		fmt.Sprintf("back on decide %.0f ms after the restart, then %d heartbeats", ms(rec), n))
	return p
}

// licenseRecovers boots the SDK against a PoP whose license endpoint answers
// licMode for 1 s, then recovers: requests pass meanwhile, and the SDK must
// reach decide within budget of the recovery.
func licenseRecovers(t *testing.T, s sdk, licMode, mode string, budget time.Duration) {
	p := startPoP(t, freeAddr(t), ModeOK, licMode)
	d := startDriver(t, s, p.url())
	start := time.Now()
	var rs []result
	for time.Since(start) < time.Second {
		rs = append(rs, d.do(t))
		time.Sleep(50 * time.Millisecond)
	}
	p.control(t, "license=ok")
	recovered := time.Now()
	reached := time.Duration(-1)
	for time.Since(recovered) < budget {
		rs = append(rs, d.do(t))
		if p.decideHits(t) > 0 {
			reached = time.Since(recovered)
			break
		}
		time.Sleep(50 * time.Millisecond)
	}
	note := fmt.Sprintf("on decide %.0f ms after the license API recovered", ms(reached))
	if reached < 0 {
		note = fmt.Sprintf("never reached decide within %v of the recovery", budget)
	}
	// The contract: the ready timeout is paid once, by the first requests (as
	// in "boot: license hangs"); every later one is a no-op or a decide call
	// within the decide budget. Summing ~170 requests over 10 s would add up
	// scheduling noise, not SDK waits.
	const first = 5
	var boot float64
	later := 0.0
	for i, x := range rs {
		if i < first {
			boot += x.MS
		} else {
			later = max(later, x.MS)
		}
	}
	decideBudget := decideTimeout + slack
	note += fmt.Sprintf("; first %d requests waited %.0f ms in total, the later ones at most %.1f ms", first, boot, later)
	recordWith(t, s.name, mode, rs, readyTimeout+2*slack, note, time.Duration(boot*float64(time.Millisecond)))
	bad := ""
	if reached < 0 {
		bad = "never reached decide"
	} else if later > ms(decideBudget) {
		bad = fmt.Sprintf("a later request waited %.1f ms (budget %v)", later, decideBudget)
	}
	if bad != "" {
		repMu.Lock()
		report[len(report)-1].OK = false
		repMu.Unlock()
		t.Errorf("%s/%s: %s", s.name, mode, bad)
	}
	p.stop()
}

func ms(d time.Duration) float64 { return float64(d) / float64(time.Millisecond) }
