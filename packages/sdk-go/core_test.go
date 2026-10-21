package fencepost

import (
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestWireContract(t *testing.T) {
	a := newFakeAPI(t)
	c := newTestClient(t, a, Config{Site: "site_test", Mode: "enforce"})
	r := newReq("GET", "/blog/x?secret=1", "Mozilla/5.0",
		"Accept", "text/html", "Cookie", "_fencepost=solved.token.7")
	d := c.Decide(r)
	if d.Source != SourceAPI {
		t.Fatalf("source = %s", d.Source)
	}
	got := a.lastDecide(t)
	if got.Site == nil || *got.Site != "site_test" || got.RID != d.RequestID || got.IP != "203.0.113.7" ||
		got.Method != "GET" || got.UA != "Mozilla/5.0" || got.JA4 != nil {
		t.Errorf("decide body = %+v", got)
	}
	if got.Path != "/blog/x" {
		t.Errorf("unsigned request must send the bare path, got %q", got.Path)
	}
	if got.Authority != "" {
		t.Errorf("unsigned request must not send authority, got %q", got.Authority)
	}
	if got.Tok == nil || *got.Tok != "solved.token.7" {
		t.Errorf("tok from _fencepost cookie = %v", got.Tok)
	}
	if len(got.Hdr) != 1 || got.Hdr[0] != [2]string{"accept", "text/html"} {
		t.Errorf("hdr = %v", got.Hdr)
	}
}

func TestSignedRequestSendsAuthorityAndQuery(t *testing.T) {
	a := newFakeAPI(t)
	c := newTestClient(t, a, Config{Mode: "enforce"})
	r := newReq("GET", "http://shop.example/p?id=7", "Mozilla/5.0",
		"Signature-Input", `sig1=("@authority" "@query");created=1;keyid="k";tag="web-bot-auth"`,
		"Signature", "sig1=:AAAA:", "Signature-Agent", `"https://chatgpt.com"`)
	c.Decide(r)
	got := a.lastDecide(t)
	if got.Authority != "shop.example" || got.Path != "/p?id=7" {
		t.Errorf("signed: authority=%q path=%q", got.Authority, got.Path)
	}
	if headerValue(got.Hdr, "signature-agent") != `"https://chatgpt.com"` || headerValue(got.Hdr, "signature") == "" {
		t.Errorf("WBA headers not forwarded: %v", got.Hdr)
	}
}

func TestDecideTimeoutFailsOpenFlagged(t *testing.T) {
	a := newFakeAPI(t)
	a.setDecide(func(decideRequest) (int, any, time.Duration) {
		return 200, map[string]any{"verdict": "block"}, 300 * time.Millisecond
	})
	c := newTestClient(t, a, Config{Mode: "enforce", OnError: "allow-flagged"})
	start := time.Now()
	rec, reached := serve(c, newReq("GET", "/", "Mozilla/5.0"))
	elapsed := time.Since(start)
	if !reached || rec.Code != 200 {
		t.Fatalf("timeout must fail open, code=%d reached=%v", rec.Code, reached)
	}
	if elapsed > 150*time.Millisecond {
		t.Errorf("decide took %v, budget is 25 ms", elapsed)
	}
	if rec.Header().Get(HeaderFlagged) != "1" {
		t.Error("allow-flagged must set X-Fencepost-Flagged")
	}
}

func TestDecideTimeoutPlainAllow(t *testing.T) {
	a := newFakeAPI(t)
	a.setDecide(func(decideRequest) (int, any, time.Duration) {
		return 200, map[string]any{"verdict": "block"}, 300 * time.Millisecond
	})
	c := newTestClient(t, a, Config{Mode: "enforce"})
	d := c.Decide(newReq("GET", "/", "Mozilla/5.0"))
	if d.Verdict != VerdictAllow || d.Source != SourceError || d.Flagged || d.Plan.Headers[HeaderFlagged] != "" {
		t.Errorf("onError allow: %+v", d)
	}
}

func TestDecideBadResponsesFailOpen(t *testing.T) {
	for name, resp := range map[string]struct {
		status int
		body   any
	}{
		"http 500":        {500, map[string]any{"verdict": "block"}},
		"unknown verdict": {200, map[string]any{"verdict": "nuke"}},
		"not an object":   {200, []int{1, 2}},
	} {
		t.Run(name, func(t *testing.T) {
			a := newFakeAPI(t)
			a.setDecide(func(decideRequest) (int, any, time.Duration) { return resp.status, resp.body, 0 })
			c := newTestClient(t, a, Config{Mode: "enforce"})
			rec, reached := serve(c, newReq("GET", "/", "Mozilla/5.0"))
			if !reached || rec.Code != 200 {
				t.Errorf("must fail open: code=%d", rec.Code)
			}
		})
	}
}

func TestLicense402IsNoop(t *testing.T) {
	a := newFakeAPI(t)
	a.licenseStatus = 402
	a.verdict(map[string]any{"verdict": "block"})
	clk := &fakeClock{t: time.Now()}
	logs := &logSink{}
	c := newTestClient(t, a, Config{Mode: "enforce"}, testOpts{clock: clk, logs: logs})
	for range 5 {
		rec, reached := serve(c, newReq("GET", "/", "curl/8"))
		if !reached || rec.Code != 200 {
			t.Fatal("402 must turn the SDK into a pass-through")
		}
	}
	if c.Decide(newReq("GET", "/", "x")).Source != SourceNoop {
		t.Error("402 decisions should be noop")
	}
	if n := a.decideCalls.Load(); n != 0 {
		t.Errorf("decide called %d times under 402", n)
	}
	if n := logs.count("402"); n != 1 {
		t.Errorf("402 warned %d times within the hour, want 1", n)
	}
	clk.advance(61 * time.Minute)
	c.Decide(newReq("GET", "/", "x"))
	if n := logs.count("402"); n != 2 {
		t.Errorf("402 should warn again after an hour, got %d", n)
	}
}

func TestLicenseUnreachableKeepsJWTUntilExpiry(t *testing.T) {
	a := newFakeAPI(t)
	clk := &fakeClock{t: time.Now()}
	a.jwtExp = clk.now().Add(2 * time.Hour)
	c := newTestClient(t, a, Config{Mode: "enforce"}, testOpts{clock: clk})
	if c.lic.jwt() == "" {
		t.Fatal("license should be loaded")
	}
	a.mu.Lock()
	a.licenseStatus = 503 // API now failing
	a.mu.Unlock()
	c.lic.refreshOnce(make(chan struct{}))
	if c.lic.jwt() == "" {
		t.Error("cached jwt must survive an unreachable API")
	}
	if d := c.Decide(newReq("GET", "/", "Mozilla/5.0")); d.Source != SourceAPI {
		t.Errorf("still deciding via API with cached jwt, got %s", d.Source)
	}
	clk.advance(3 * time.Hour)
	if d := c.Decide(newReq("GET", "/", "Mozilla/5.0")); d.Source != SourceNoop {
		t.Errorf("after jwt expiry the SDK must no-op, got %s", d.Source)
	}
}

func TestLicenseNeverReachableIsNoop(t *testing.T) {
	c := newTestClient(t, nil, Config{Mode: "enforce", APIURL: "http://127.0.0.1:1", ReadyTimeout: 50 * time.Millisecond})
	rec, reached := serve(c, newReq("GET", "/", "curl/8"))
	if !reached || rec.Code != 200 {
		t.Error("unreachable API must pass through")
	}
}

func TestHangingLicenseCostsOneReadyTimeoutInTotal(t *testing.T) {
	hang := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		<-r.Context().Done()
	}))
	defer hang.Close()
	c := newClient(Config{Key: "fp_test_dev", Mode: "enforce", APIURL: hang.URL, ReadyTimeout: 40 * time.Millisecond,
		Logf: func(string, ...any) {}}, options{})
	t.Cleanup(c.Close)
	start := time.Now()
	if d := c.Decide(newReq("GET", "/", "Mozilla/5.0")); d.Source != SourceNoop {
		t.Fatalf("first request: %s, want noop", d.Source)
	}
	if waited := time.Since(start); waited > 200*time.Millisecond {
		t.Fatalf("first request waited %v", waited)
	}
	start = time.Now()
	for range 5 {
		c.Decide(newReq("GET", "/", "Mozilla/5.0"))
	}
	if waited := time.Since(start); waited > 20*time.Millisecond {
		t.Errorf("later requests waited %v in total; the boot wait must be paid once", waited)
	}
}

func TestLicenseRefreshesPeriodically(t *testing.T) {
	a := newFakeAPI(t)
	newTestClient(t, a, Config{LicenseRefresh: 20 * time.Millisecond})
	waitFor(t, "3 license calls", func() bool { return a.licenseCalls.Load() >= 3 })
}

func TestTablesByVersionAndFastPath(t *testing.T) {
	a := newFakeAPI(t)
	a.tablesVersion = "v-test"
	a.tablesServed = testTables()
	a.policy = &Policy{Purposes: map[string]Verdict{"training": VerdictBlock}, BlockStatus: 451}
	c := newTestClient(t, a, Config{Mode: "enforce"})
	if a.tablesCalls.Load() != 1 {
		t.Fatalf("tables fetched %d times", a.tablesCalls.Load())
	}
	r := newReq("GET", "/", "GPTBot/1.1")
	r.RemoteAddr = "20.171.206.9:4000"
	rec, reached := serve(c, r)
	if reached || rec.Code != 451 {
		t.Errorf("fast-path block: code=%d reached=%v", rec.Code, reached)
	}
	if a.decideCalls.Load() != 0 {
		t.Error("fast path must not call decide")
	}
	// The impersonator goes to the API.
	r2 := newReq("GET", "/", "GPTBot/1.1")
	c.Decide(r2)
	if a.decideCalls.Load() != 1 {
		t.Error("impersonator must reach the API")
	}
}

func TestVerdictCacheHonoursTTL(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "limit", "ttl": 60})
	clk := &fakeClock{t: time.Now()}
	c := newTestClient(t, a, Config{Mode: "enforce"}, testOpts{clock: clk})
	if d := c.Decide(newReq("GET", "/", "ua-1")); d.Source != SourceAPI {
		t.Fatalf("first: %s", d.Source)
	}
	if d := c.Decide(newReq("GET", "/?q=1", "ua-1")); d.Source != SourceCache || d.Verdict != VerdictLimit {
		t.Fatalf("second: %s %s", d.Source, d.Verdict)
	}
	if d := c.Decide(newReq("GET", "/other", "ua-1")); d.Source != SourceAPI {
		t.Error("a different path is a different cache key")
	}
	if d := c.Decide(newReq("GET", "/", "ua-2")); d.Source != SourceAPI {
		t.Error("different UA is a different cache key")
	}
	clk.advance(61 * time.Second)
	if d := c.Decide(newReq("GET", "/", "ua-1")); d.Source != SourceAPI {
		t.Error("expired entry must go back to the API")
	}
	if n := a.decideCalls.Load(); n != 4 {
		t.Errorf("decide calls = %d, want 4", n)
	}
}

func TestZeroTTLAndChallengedNotCached(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "allow", "ttl": 0})
	c := newTestClient(t, a, Config{Mode: "enforce"})
	c.Decide(newReq("GET", "/", "ua"))
	c.Decide(newReq("GET", "/", "ua"))
	if n := a.decideCalls.Load(); n != 2 {
		t.Errorf("ttl 0 cached: decide calls = %d", n)
	}

	a.verdict(map[string]any{"verdict": "allow", "ttl": 300, "challenge_required": true,
		"challenge": "cGF5bG9hZA.sig", "challenge_difficulty": 16, "mode": "enforce"})
	html := "text/html"
	for range 2 {
		rec, reached := serve(c, newReq("GET", "/blog/a", "Mozilla/5.0", "Accept", html))
		if reached || rec.Code != 200 || !strings.Contains(rec.Body.String(), "Checking your browser") {
			t.Fatalf("challenge expected each time, code=%d reached=%v", rec.Code, reached)
		}
	}
	if n := a.decideCalls.Load(); n != 4 {
		t.Errorf("challenged verdict was cached: decide calls = %d", n)
	}
	if c.cache.len() != 0 {
		t.Error("cache should be empty")
	}
}

func TestMonitorNeverEnforces(t *testing.T) {
	a := newFakeAPI(t)
	// No mode on the decision: the local monitor applies.
	a.verdict(map[string]any{"verdict": "block", "status": 403})
	c := newTestClient(t, a, Config{Mode: "monitor"})
	rec, reached := serve(c, newReq("GET", "/", "curl/8"))
	if !reached || rec.Code != 200 {
		t.Errorf("monitor blocked: code=%d", rec.Code)
	}
	d := c.Decide(newReq("GET", "/", "curl/8"))
	if d.Enforced || d.Mode != ModeMonitor || d.Verdict != VerdictBlock {
		t.Errorf("monitor decision = %+v", d)
	}
}

func TestDashboardEnforceOverridesLocalMonitor(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "block", "status": 403, "mode": "enforce", "ttl": 60})
	c := newTestClient(t, a, Config{Mode: "monitor"})
	rec, reached := serve(c, newReq("GET", "/", "curl/8"))
	if reached || rec.Code != 403 {
		t.Errorf("server enforce must win over local monitor: code=%d reached=%v", rec.Code, reached)
	}
	// The cached verdict keeps the server's mode.
	d := c.Decide(newReq("GET", "/", "curl/8"))
	if d.Source != SourceCache || d.Mode != ModeEnforce || !d.Enforced {
		t.Errorf("cached decision = %+v", d)
	}
}

func TestNoServerModeUsesLocalMode(t *testing.T) {
	for _, mode := range []string{ModeMonitor, ModeEnforce} {
		a := newFakeAPI(t)
		a.verdict(map[string]any{"verdict": "block"})
		c := newTestClient(t, a, Config{Mode: mode})
		d := c.Decide(newReq("GET", "/", "curl/8"))
		if d.Mode != mode || d.Enforced != (mode == ModeEnforce) {
			t.Errorf("mode %s: decision = %+v", mode, d)
		}
	}
}

func TestFastPathUsesLocalMode(t *testing.T) {
	for _, mode := range []string{ModeMonitor, ModeEnforce} {
		a := newFakeAPI(t)
		a.tablesVersion = "v-test"
		a.tablesServed = testTables()
		a.policy = &Policy{Purposes: map[string]Verdict{"training": VerdictBlock}}
		c := newTestClient(t, a, Config{Mode: mode})
		r := newReq("GET", "/", "GPTBot/1.1")
		r.RemoteAddr = "20.171.206.9:4000"
		rec, reached := serve(c, r)
		if mode == ModeMonitor && (!reached || rec.Code != 200) {
			t.Errorf("fast-path in monitor must pass: code=%d", rec.Code)
		}
		if mode == ModeEnforce && (reached || rec.Code != 403) {
			t.Errorf("fast-path in enforce must block: code=%d", rec.Code)
		}
		if a.decideCalls.Load() != 0 {
			t.Error("fast path must not call decide")
		}
	}
}

func TestFailOpenUsesLocalMode(t *testing.T) {
	for _, mode := range []string{ModeMonitor, ModeEnforce} {
		a := newFakeAPI(t)
		a.setDecide(func(decideRequest) (int, any, time.Duration) { return 500, nil, 0 })
		c := newTestClient(t, a, Config{Mode: mode})
		d := c.Decide(newReq("GET", "/", "curl/8"))
		if d.Source != SourceError || d.Mode != mode || d.Verdict != VerdictAllow || d.Plan.Kind != PlanPass {
			t.Errorf("mode %s: fail-open decision = %+v", mode, d)
		}
	}
}

func TestInvalidModeFallsBackToMonitor(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "block"})
	c := newTestClient(t, a, Config{Mode: "enforcing"})
	rec, reached := serve(c, newReq("GET", "/", "curl/8"))
	if !reached || rec.Code != 200 {
		t.Errorf("invalid mode must behave as monitor: code=%d", rec.Code)
	}
	if d := c.Decide(newReq("GET", "/", "curl/8")); d.Mode != ModeMonitor {
		t.Errorf("mode = %q", d.Mode)
	}
}

// countingTransport records every request the SDK sends.
type countingTransport struct{ n atomic.Int32 }

func (ct *countingTransport) RoundTrip(r *http.Request) (*http.Response, error) {
	ct.n.Add(1)
	return http.DefaultTransport.RoundTrip(r)
}

func TestModeOffDoesNothing(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "block", "mode": "enforce", "ttl": 60})
	ct := &countingTransport{}
	logs := &logSink{}
	c := newClient(Config{Key: "fp_test_dev", APIURL: a.srv.URL, Mode: " OFF ",
		HTTPClient: &http.Client{Transport: ct}, FlushInterval: time.Millisecond, Logf: logs.logf}, options{})
	t.Cleanup(c.Close)
	if c.lic != nil || c.rep != nil {
		t.Fatal("off must start no license manager and no reporter")
	}
	next := http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte("origin")) })
	if h := c.Middleware(next); fmt.Sprintf("%p", h) != fmt.Sprintf("%p", next) {
		t.Error("off: Middleware must return next itself")
	}
	for _, ua := range []string{"curl/8", "GPTBot/1.1", "Mozilla/5.0"} {
		rec, reached := serve(c, newReq("GET", "/blog/a", ua, "Accept", "text/html"))
		if !reached || rec.Code != 200 || rec.Body.String() != "origin" {
			t.Errorf("off must pass untouched: code=%d reached=%v", rec.Code, reached)
		}
		for k := range rec.Header() {
			if strings.HasPrefix(strings.ToLower(k), "x-fencepost") {
				t.Errorf("off added header %s", k)
			}
		}
		d := c.Decide(newReq("GET", "/blog/a", ua))
		if d.Mode != ModeOff || d.Source != SourceOff || d.Verdict != VerdictAllow ||
			d.Plan.Kind != PlanPass || len(d.Plan.Headers) != 0 {
			t.Errorf("off decision = %+v", d)
		}
	}
	time.Sleep(20 * time.Millisecond)
	c.Close()
	if n := ct.n.Load(); n != 0 {
		t.Errorf("off made %d network calls", n)
	}
	if a.licenseCalls.Load()+a.decideCalls.Load()+a.tablesCalls.Load() != 0 || a.batches() != 0 {
		t.Error("off reached the API")
	}
	if len(logs.lines) != 0 {
		t.Errorf("off logged: %v", logs.lines)
	}
}

func TestServerMonitorRelaxesEnforce(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "block", "mode": "monitor"})
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, reached := serve(c, newReq("GET", "/", "curl/8"))
	if !reached || rec.Code != 200 {
		t.Errorf("server monitor must pass: code=%d", rec.Code)
	}
}

func TestEnforceBlock(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "block", "mode": "enforce"})
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, reached := serve(c, newReq("GET", "/", "curl/8"))
	rid := rec.Header().Get(HeaderRequestID)
	if reached || rec.Code != 403 || rid == "" {
		t.Fatalf("block: code=%d reached=%v rid=%q", rec.Code, reached, rid)
	}
	if body := rec.Body.String(); !strings.Contains(body, rid) || !strings.HasPrefix(body, "Access denied.") {
		t.Errorf("block body = %q", body)
	}
	if ct := rec.Header().Get("Content-Type"); !strings.HasPrefix(ct, "text/plain") {
		t.Errorf("content-type = %q", ct)
	}
}

func TestEnforceBlockServerStatus(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "block", "status": 451})
	c := newTestClient(t, a, Config{Mode: "enforce"})
	if rec, _ := serve(c, newReq("GET", "/", "curl/8")); rec.Code != 451 {
		t.Errorf("server status ignored: %d", rec.Code)
	}
}

func TestEnforceLimit(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "limit", "ttl": 42})
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, reached := serve(c, newReq("GET", "/", "curl/8"))
	if reached || rec.Code != 429 || rec.Header().Get("Retry-After") != "42" {
		t.Errorf("limit: code=%d retry=%q", rec.Code, rec.Header().Get("Retry-After"))
	}
	if !strings.Contains(rec.Body.String(), rec.Header().Get(HeaderRequestID)) {
		t.Error("limit body must include the request id")
	}
	a.verdict(map[string]any{"verdict": "limit"})
	if rec, _ := serve(c, newReq("GET", "/", "curl/9")); rec.Header().Get("Retry-After") != "60" {
		t.Errorf("default Retry-After = %q", rec.Header().Get("Retry-After"))
	}
}

func TestEnforceCacheHint(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "cache", "ttl": 120})
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, reached := serve(c, newReq("GET", "/", "ua"))
	if !reached || rec.Code != 200 || rec.Header().Get(HeaderCacheHint) != "120" || rec.Header().Get(HeaderRequestID) == "" {
		t.Errorf("cache: reached=%v hint=%q", reached, rec.Header().Get(HeaderCacheHint))
	}
}

func TestEnforceTarpit(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "tarpit"})
	c := newTestClient(t, a, Config{Mode: "enforce", TarpitDelay: 80 * time.Millisecond})
	start := time.Now()
	rec, reached := serve(c, newReq("GET", "/", "ua"))
	if el := time.Since(start); el < 80*time.Millisecond {
		t.Errorf("tarpit only delayed %v", el)
	}
	if !reached || rec.Code != 200 {
		t.Error("tarpit must pass after the delay")
	}
	if d := c.Decide(newReq("GET", "/", "ua")); d.Plan.Delay != 80*time.Millisecond || !d.Enforced {
		t.Errorf("Decide must report, not sleep, the delay: %+v", d.Plan)
	}
	capped := New(Config{TarpitDelay: time.Minute})
	defer capped.Close()
	if capped.tarpit != MaxTarpit {
		t.Errorf("tarpit cap = %v", capped.tarpit)
	}
}

func TestEnforceAllowPasses(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "allow"})
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, reached := serve(c, newReq("GET", "/", "ua"))
	if !reached || rec.Body.String() != "origin" {
		t.Error("allow must reach the origin")
	}
}

func TestRoutesBypass(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "block"})
	c := newTestClient(t, a, Config{Mode: "enforce", Routes: []string{"/blog/:path*"}})
	rec, reached := serve(c, newReq("GET", "/shop", "curl/8"))
	if !reached || rec.Header().Get(HeaderRequestID) != "" || a.decideCalls.Load() != 0 {
		t.Error("non-matching route must bypass with zero processing")
	}
	if rec, _ := serve(c, newReq("GET", "/blog/a", "curl/8")); rec.Code != 403 {
		t.Errorf("matching route should be enforced, got %d", rec.Code)
	}
}

func challengeVerdict() map[string]any {
	return map[string]any{"verdict": "allow", "challenge_required": true,
		"challenge": "c2l0ZXxuZXR8MXwyfDE2fG5vbmNl.sig", "challenge_difficulty": 16}
}

func TestChallengeServedOnHTMLNavigation(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(challengeVerdict())
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, reached := serve(c, newReq("GET", "/blog/a?page=2", "Mozilla/5.0",
		"Accept", "text/html,application/xhtml+xml", "Sec-Fetch-Mode", "navigate"))
	body := rec.Body.String()
	if reached || rec.Code != 200 || !strings.Contains(body, "c2l0ZXxuZXR8MXwyfDE2fG5vbmNl.sig") {
		t.Fatalf("challenge page not served: code=%d reached=%v", rec.Code, reached)
	}
	if rec.Header().Get("Cache-Control") != "no-store" || !strings.HasPrefix(rec.Header().Get("Content-Type"), "text/html") ||
		rec.Header().Get(HeaderRequestID) == "" {
		t.Errorf("challenge headers = %v", rec.Header())
	}
	if !strings.Contains(body, `"returnTo":"/blog/a?page=2"`) {
		t.Error("returnTo should keep the query")
	}
}

func TestChallengeNeverForAPICallsOrAssets(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(challengeVerdict())
	c := newTestClient(t, a, Config{Mode: "enforce"})
	for _, r := range []*http.Request{
		newReq("GET", "/api/items", "Mozilla/5.0", "Accept", "application/json"),
		newReq("GET", "/api/items", "Mozilla/5.0"),
		newReq("GET", "/static/app.js", "Mozilla/5.0", "Accept", "text/html,*/*"),
		newReq("GET", "/img/logo.svg", "Mozilla/5.0", "Accept", "text/html"),
	} {
		if rec, reached := serve(c, r); !reached || strings.Contains(rec.Body.String(), "Checking your browser") {
			t.Errorf("%s must not be challenged", r.URL)
		}
	}
}

func TestChallengeOncePerNavigation(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(challengeVerdict())
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, reached := serve(c, newReq("GET", "/blog/a?page=2&__fp_c=1", "Mozilla/5.0",
		"Accept", "text/html", "Cookie", "_fencepost=solved"))
	if !reached || rec.Body.String() != "origin" {
		t.Error("the reload after a challenge must never be challenged again")
	}
	if tok := a.lastDecide(t).Tok; tok == nil || *tok != "solved" {
		t.Errorf("solved token not sent as tok: %v", tok)
	}
}

func TestChallengeNeverInMonitor(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(challengeVerdict())
	c := newTestClient(t, a, Config{Mode: "monitor"})
	if _, reached := serve(c, newReq("GET", "/blog/a", "Mozilla/5.0", "Accept", "text/html")); !reached {
		t.Error("monitor mode must never serve the challenge")
	}
}

func TestEventsBatchingAndSampling(t *testing.T) {
	a := newFakeAPI(t)
	c := newTestClient(t, a, Config{Mode: "enforce", Site: "site_test"})
	a.verdict(map[string]any{"verdict": "allow"})
	for i := range 20 {
		c.Decide(newReq("GET", "/", fmt.Sprintf("allow-%d", i)))
	}
	a.verdict(map[string]any{"verdict": "block"})
	for i := range 3 {
		c.Decide(newReq("GET", "/x", fmt.Sprintf("block-%d", i)))
	}
	c.Close() // flushes
	evs := a.events()
	allows, blocks := 0, 0
	for _, e := range evs {
		switch e.Verdict {
		case VerdictAllow:
			allows++
		case VerdictBlock:
			blocks++
		}
		if e.RID == "" || e.Site != "site_test" || e.IP != "203.0.113.7" || e.TS == 0 {
			t.Errorf("event missing fields: %+v", e)
		}
	}
	if allows != 2 || blocks != 3 {
		t.Errorf("allows=%d blocks=%d, want 2 (1-in-10) and 3 (all)", allows, blocks)
	}
	if a.batches() != 1 {
		t.Errorf("events sent in %d batches, want 1", a.batches())
	}
}

func TestEventsFlushAt50AndOnInterval(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "block"})
	c := newTestClient(t, a, Config{Mode: "monitor"})
	for i := range 50 {
		c.Decide(newReq("GET", "/", fmt.Sprintf("b-%d", i)))
	}
	waitFor(t, "a 50-event batch", func() bool { return len(a.events()) == 50 })

	a2 := newFakeAPI(t)
	a2.verdict(map[string]any{"verdict": "block"})
	c2 := newTestClient(t, a2, Config{Mode: "monitor", FlushInterval: 30 * time.Millisecond})
	c2.Decide(newReq("GET", "/", "one"))
	waitFor(t, "an interval flush", func() bool { return len(a2.events()) == 1 })
}

func TestEventsNeverBlockRequests(t *testing.T) {
	a := newFakeAPI(t)
	a.eventsHang = make(chan struct{})
	a.verdict(map[string]any{"verdict": "block", "ttl": 60})
	c := newTestClient(t, a, Config{Mode: "monitor"})
	c.Decide(newReq("GET", "/", "ua")) // warm the cache
	start := time.Now()
	for range 5000 {
		c.Decide(newReq("GET", "/", "ua"))
	}
	if el := time.Since(start); el > 2*time.Second {
		t.Errorf("5000 decisions with a hung events endpoint took %v", el)
	}
	a.mu.Lock()
	close(a.eventsHang)
	a.eventsHang = nil
	a.mu.Unlock()
}

func TestSDKPanicIsRecovered(t *testing.T) {
	for _, stage := range []string{"routes", "extract", "fastpath", "decide", "enforce"} {
		t.Run(stage, func(t *testing.T) {
			a := newFakeAPI(t)
			a.verdict(map[string]any{"verdict": "block"})
			c := newTestClient(t, a, Config{Mode: "enforce"}, testOpts{hook: func(s string) {
				if s == stage {
					panic("injected failure in " + s)
				}
			}})
			rec, reached := serve(c, newReq("GET", "/", "curl/8"))
			if !reached || rec.Code != 200 {
				t.Errorf("panic in %s not recovered/fail-open: code=%d", stage, rec.Code)
			}
		})
	}
}

func TestApplyRecoversFromBrokenWriter(t *testing.T) {
	c := New(Config{})
	defer c.Close()
	d := Decision{Plan: Plan{Kind: PlanRespond, Status: 403, Body: "x"}}
	if c.Apply(panicWriter{}, newReq("GET", "/", "ua"), d) {
		t.Error("a panicking writer must make Apply return false, not crash")
	}
}

type panicWriter struct{}

func (panicWriter) Header() http.Header       { panic("boom") }
func (panicWriter) Write([]byte) (int, error) { panic("boom") }
func (panicWriter) WriteHeader(int)           { panic("boom") }

func TestHandlerPanicNotSwallowed(t *testing.T) {
	c := New(Config{})
	defer c.Close()
	h := c.Middleware(http.HandlerFunc(func(http.ResponseWriter, *http.Request) { panic("app bug") }))
	defer func() {
		if recover() == nil {
			t.Error("the application's own panic must propagate")
		}
	}()
	h.ServeHTTP(nil, newReq("GET", "/", "ua"))
}

func TestConcurrentRequests(t *testing.T) {
	a := newFakeAPI(t)
	var n atomic.Int32
	a.setDecide(func(decideRequest) (int, any, time.Duration) {
		v := []string{"allow", "limit", "block", "cache", "tarpit"}[n.Add(1)%5]
		return 200, map[string]any{"verdict": v, "ttl": 1}, 0
	})
	c := newTestClient(t, a, Config{Mode: "enforce", TarpitDelay: time.Millisecond, MaxCacheEntries: 16})
	var wg sync.WaitGroup
	for g := range 32 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range 20 {
				serve(c, newReq("GET", "/", fmt.Sprintf("ua-%d-%d", g, i%4)))
			}
		}()
	}
	wg.Wait()
	c.Close()
	c.Close() // idempotent
	if d := c.Decide(newReq("GET", "/", "ua")); d.Source != SourceNoop {
		t.Errorf("closed client should no-op, got %s", d.Source)
	}
}

func TestEventsCarrySampleRateVerifiedAndRefererHost(t *testing.T) {
	a := newFakeAPI(t)
	c := newTestClient(t, a, Config{Mode: "enforce", Site: "site_test"})

	a.verdict(map[string]any{"verdict": "allow"})
	for i := range 10 {
		r := newReq("GET", "/", fmt.Sprintf("allow-%d", i))
		r.Host = "example.com"
		r.Header.Set("Referer", "https://www.ChatGPT.com/c/abc?q=secret")
		c.Decide(r)
	}
	a.verdict(map[string]any{"verdict": "block", "family": "openai:gptbot", "verified": true})
	b := newReq("GET", "/x", "block-0")
	b.Host = "example.com"
	b.Header.Set("Referer", "https://example.com/internal") // same-site: not a referral
	c.Decide(b)
	c.Close()

	var allow, block *Event
	for _, e := range a.events() {
		e := e
		switch e.Verdict {
		case VerdictAllow:
			allow = &e
		case VerdictBlock:
			block = &e
		}
	}
	if allow == nil || block == nil {
		t.Fatalf("want one sampled allow and one block, got %+v", a.events())
	}
	// The kept allow stands for the ten it was sampled from; the block for itself.
	if allow.SampleRate != 10 || block.SampleRate != 1 {
		t.Errorf("sample_rate allow=%d block=%d, want 10 and 1", allow.SampleRate, block.SampleRate)
	}
	// Host only: no scheme, path, query or "www.".
	if allow.RefererHost != "chatgpt.com" {
		t.Errorf("referer_host = %q, want chatgpt.com", allow.RefererHost)
	}
	if block.RefererHost != "" {
		t.Errorf("same-site referer must be dropped, got %q", block.RefererHost)
	}
	if !block.Verified {
		t.Error("a verified family must be reported as verified")
	}
}

func TestRefererHost(t *testing.T) {
	cases := []struct{ referer, host, want string }{
		{"https://chatgpt.com/c/123", "example.com", "chatgpt.com"},
		{"https://WWW.Perplexity.ai:443/search?q=x", "example.com", "perplexity.ai"},
		{"https://user:pw@claude.ai/chat", "example.com", "claude.ai"},
		{"https://example.com/page", "example.com", ""},
		{"https://example.com/page", "example.com, proxy.example", ""},
		{"ftp://files.example/x", "example.com", ""},
		{"not a url", "example.com", ""},
		{"", "example.com", ""},
	}
	for _, c := range cases {
		if got := refererHost(c.referer, c.host); got != c.want {
			t.Errorf("refererHost(%q, %q) = %q, want %q", c.referer, c.host, got, c.want)
		}
	}
}
