package api

import (
	"context"
	"net/netip"
	"runtime"
	"slices"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/behaviour"
	"github.com/fencepost-dev/fencepost/services/decide/internal/h2fp"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/reputation"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

// Late-layer fakes with a per-call delay, so the stores finish in an order of
// the test's choosing (the reverse of the signal order below).

type fixedBehaviour struct {
	d    time.Duration
	sigs []score.Signal
}

func (b fixedBehaviour) Observe(ctx context.Context, _, _ string, _ []string) []score.Signal {
	storeDelay(ctx, b.d)
	return b.sigs
}

// rotatingJA4 reports a rotating fingerprint; h2 keys answer after dH2.
type rotatingJA4 struct{ d, dH2 time.Duration }

func (j rotatingJA4) Observe(ctx context.Context, fp, _ string) ja4.Stats {
	d := j.d
	if strings.HasPrefix(fp, "h2:") {
		d = j.dH2
	}
	storeDelay(ctx, d)
	return ja4.Stats{DistinctUAs: ja4.RotationThreshold + 5}
}

type delayedRepKV struct{ dIP, dJA4 time.Duration }

func (k delayedRepKV) Get(ctx context.Context, key string) (string, bool, error) {
	d := k.dJA4
	if strings.HasPrefix(key, "fp:rep:ip:") {
		d = k.dIP
	}
	if !storeDelay(ctx, d) {
		return "", false, ctx.Err()
	}
	return "90", true, nil
}

func evidence(sigs []score.Signal) []string {
	out := make([]string, len(sigs))
	for i, s := range sigs {
		out[i] = s.Evidence
	}
	return out
}

const lateTestJA4 = "t13d1908h1_0123456789ab_0123456789ab" // raw-tool seed shape

func lateRequest() *DecideRequest {
	return &DecideRequest{
		Site: "site_dev", IP: "84.112.33.40", Method: "GET", Path: "/blog/x",
		UA: h2ChromeUA, JA4: lateTestJA4, H2: h2GoFP,
	}
}

func TestLateSignalsKeepSequentialOrder(t *testing.T) {
	ip := netip.MustParseAddr("84.112.33.40")
	req := lateRequest()
	bhv := []score.Signal{{Weight: 7, Evidence: "behaviour:a"}, {Weight: 3, Evidence: "behaviour:b"}}

	// The order the sequential pipeline produced: behaviour, ja4, h2fp,
	// reputation ip, reputation ja4.
	instant := rotatingJA4{}
	var want []score.Signal
	want = append(want, bhv...)
	want = append(want, ja4.Signals(req.JA4, instant.Observe(context.Background(), req.JA4, req.UA))...)
	want = append(want, h2fp.Evaluate(context.Background(), instant, "site_dev", ip, req.H2, req.UA)...)
	want = append(want, reputation.New(delayedRepKV{}).Signals(context.Background(), ip, req.JA4)...)
	if len(want) < 7 {
		t.Fatalf("fixture yields too few signals to test ordering: %v", evidence(want))
	}

	// Each store answers later than the next one, so completion order is the
	// exact reverse of the signal order.
	ms := time.Millisecond
	s := &Server{
		Behaviour:  fixedBehaviour{d: 25 * ms, sigs: bhv},
		JA4:        rotatingJA4{d: 20 * ms, dH2: 15 * ms},
		Reputation: reputation.New(delayedRepKV{dIP: 10 * ms, dJA4: 5 * ms}),
	}
	for range 3 {
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		got := s.lateSignals(ctx, "site_dev", ip, req, policy.Default("site_dev"))
		cancel()
		if !slices.Equal(got, want) {
			t.Fatalf("signals = %v\nwant      %v", evidence(got), evidence(want))
		}
		s.Reputation = reputation.New(delayedRepKV{dIP: 10 * ms, dJA4: 5 * ms}) // empty cache
	}
}

func TestLateSignalsRunConcurrently(t *testing.T) {
	d := 40 * time.Millisecond
	s := &Server{
		Behaviour:  fixedBehaviour{d: d},
		JA4:        rotatingJA4{d: d, dH2: d},
		Reputation: reputation.New(delayedRepKV{dIP: d, dJA4: d}),
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	start := time.Now()
	s.lateSignals(ctx, "site_dev", netip.MustParseAddr("84.112.33.41"), lateRequest(), policy.Default("site_dev"))
	// Five 40 ms lookups: 200 ms in series, about 40 ms in parallel.
	if el := time.Since(start); el > 3*d {
		t.Fatalf("late layers took %v, want about one store call (%v)", el, d)
	}
}

// hungBehaviour ignores ctx entirely (a stuck client, a bug): only the
// abandonment in gather keeps the request inside its deadline.
type hungBehaviour struct{ release <-chan struct{} }

func (h hungBehaviour) Observe(context.Context, string, string, []string) []score.Signal {
	<-h.release
	return []score.Signal{{Weight: 50, Evidence: "behaviour:late"}}
}

type panickyBehaviour struct{}

func (panickyBehaviour) Observe(context.Context, string, string, []string) []score.Signal {
	panic("detector bug")
}

// hungLimiter honours ctx like go-redis with ContextTimeoutEnabled.
type hungLimiter struct{}

func (hungLimiter) Hit(ctx context.Context, _ string) int {
	<-ctx.Done()
	return 0
}

func repBody(ip string) map[string]any {
	return map[string]any{
		"site": "site_dev", "ip": ip, "method": "GET", "path": "/blog/x",
		"ua":  "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/128.0 Safari/537.36",
		"hdr": [][]string{{"accept", "text/html"}, {"accept-language", "de-AT"}},
	}
}

func TestHungStoreYieldsNoSignalWithinTheDeadline(t *testing.T) {
	const timeout = 50 * time.Millisecond
	release := make(chan struct{})
	t.Cleanup(func() { close(release) })

	// Reference: the same request with reputation only.
	tsRef, sRef := testServer(t)
	sRef.Reputation = reputation.New(fakeRepKV{value: "90"})
	jwt, _ := getLicense(t, tsRef, "fp_test_dev")
	want, _ := postDecide(t, tsRef, jwt, repBody("84.112.33.42"))

	ts, s := testServer(t)
	s.StoreTimeout = timeout
	s.Behaviour = hungBehaviour{release: release}
	s.Reputation = reputation.New(fakeRepKV{value: "90"})
	jwt, _ = getLicense(t, ts, "fp_test_dev")

	start := time.Now()
	got, code := postDecide(t, ts, jwt, repBody("84.112.33.42"))
	el := time.Since(start)
	if code != 200 || strings.HasPrefix(got.Reason, "error:") {
		t.Fatalf("status %d reason %q, want a normal decision", code, got.Reason)
	}
	if el > timeout+100*time.Millisecond {
		t.Errorf("decision took %v, want at most the %v deadline plus a small margin", el, timeout)
	}
	if el < timeout {
		t.Errorf("decision took %v, before the %v deadline: the hung store was not waited for", el, timeout)
	}
	// The hung detector adds nothing; the reputation signal survives.
	if got.Score != want.Score {
		t.Errorf("score %d, want %d (reputation only, no behaviour)", got.Score, want.Score)
	}
}

func TestHungRateCounterSharesTheDeadline(t *testing.T) {
	const timeout = 50 * time.Millisecond
	ts, s := testServer(t)
	s.StoreTimeout = timeout
	s.Limiter = hungLimiter{}
	s.Reputation = reputation.New(delayedRepKV{dIP: time.Hour, dJA4: time.Hour})
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	start := time.Now()
	got, code := postDecide(t, ts, jwt, repBody("84.112.33.43"))
	el := time.Since(start)
	if code != 200 || strings.HasPrefix(got.Reason, "error:") {
		t.Fatalf("status %d reason %q", code, got.Reason)
	}
	// The counter used the whole budget, so the late layers are skipped
	// instead of getting a second one.
	if el > timeout+100*time.Millisecond {
		t.Errorf("decision took %v, want about one %v budget", el, timeout)
	}
}

func TestPanickingDetectorIsRecoveredAndKeepsOtherSignals(t *testing.T) {
	tsRef, sRef := testServer(t)
	sRef.Reputation = reputation.New(fakeRepKV{value: "90"})
	jwt, _ := getLicense(t, tsRef, "fp_test_dev")
	want, _ := postDecide(t, tsRef, jwt, repBody("84.112.33.44"))

	ts, s := testServer(t)
	s.Behaviour = panickyBehaviour{}
	s.Reputation = reputation.New(fakeRepKV{value: "90"})
	jwt, _ = getLicense(t, ts, "fp_test_dev")
	got, code := postDecide(t, ts, jwt, repBody("84.112.33.44"))
	if code != 200 || got.Reason == "error:panic" {
		t.Fatalf("status %d reason %q: the panic reached the fail-open handler", code, got.Reason)
	}
	if got.Score != want.Score {
		t.Errorf("score %d, want %d (reputation kept, panicking behaviour dropped)", got.Score, want.Score)
	}
}

// countingBehaviour honours ctx and counts the calls still running.
type countingBehaviour struct{ running *atomic.Int64 }

func (c countingBehaviour) Observe(ctx context.Context, _, _ string, _ []string) []score.Signal {
	c.running.Add(1)
	defer c.running.Add(-1)
	<-ctx.Done()
	return nil
}

func TestTimedOutDetectorsDoNotLeakGoroutines(t *testing.T) {
	var running atomic.Int64
	s := &Server{
		Behaviour:  countingBehaviour{&running},
		Reputation: reputation.New(delayedRepKV{dIP: time.Hour, dJA4: time.Hour}),
	}
	req := lateRequest()
	req.H2 = "" // h2 without a tracker is pure CPU and would answer in time
	before := runtime.NumGoroutine()
	for i := range 50 {
		ctx, cancel := context.WithTimeout(context.Background(), time.Millisecond)
		ip := netip.AddrFrom4([4]byte{84, 112, byte(i), 1})
		if sigs := s.lateSignals(ctx, "site_dev", ip, req, policy.Default("site_dev")); sigs != nil {
			t.Fatalf("timed-out detectors produced %v", evidence(sigs))
		}
		cancel()
	}
	deadline := time.Now().Add(2 * time.Second)
	for running.Load() > 0 || runtime.NumGoroutine() > before+2 {
		if time.Now().After(deadline) {
			t.Fatalf("goroutines: %d before, %d after (%d detectors still running)",
				before, runtime.NumGoroutine(), running.Load())
		}
		time.Sleep(5 * time.Millisecond)
	}
}

func TestInProcessTrackersRunInline(t *testing.T) {
	if !inProcess(ja4.NewMemory()) || !inProcess(behaviour.NewMemory()) {
		t.Error("in-memory trackers must run inline")
	}
	if inProcess(rotatingJA4{}) || inProcess(slowJA4{ja4.NewMemory(), 0}) {
		t.Error("a wrapped or remote tracker must run on its own goroutine")
	}
}
