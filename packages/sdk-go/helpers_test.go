package fencepost

import (
	"compress/gzip"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

// fakeJWT builds an unsigned jwt-shaped token expiring at exp.
func fakeJWT(exp time.Time) string {
	enc := base64.RawURLEncoding
	return enc.EncodeToString([]byte(`{"alg":"HS256"}`)) + "." +
		enc.EncodeToString([]byte(fmt.Sprintf(`{"exp":%d,"site":"site_test"}`, exp.Unix()))) + ".sig"
}

// fakeAPI is an httptest stand-in for services/decide.
type fakeAPI struct {
	srv *httptest.Server

	mu            sync.Mutex
	licenseStatus int
	jwtExp        time.Time
	tablesInline  *Tables
	tablesVersion string
	tablesServed  *Tables
	policy        *Policy
	decideFn      func(req decideRequest) (status int, body any, delay time.Duration)
	decideBodies  []decideRequest
	eventBatches  [][]Event
	eventsHang    chan struct{}

	licenseCalls atomic.Int32
	decideCalls  atomic.Int32
	tablesCalls  atomic.Int32
	heartbeats   atomic.Int32
}

func newFakeAPI(t *testing.T) *fakeAPI {
	t.Helper()
	a := &fakeAPI{licenseStatus: 200, jwtExp: time.Now().Add(24 * time.Hour)}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /v1/license", func(w http.ResponseWriter, r *http.Request) {
		a.licenseCalls.Add(1)
		a.mu.Lock()
		status, exp, inline, version, policy := a.licenseStatus, a.jwtExp, a.tablesInline, a.tablesVersion, a.policy
		a.mu.Unlock()
		if r.Header.Get("Authorization") != "Bearer fp_test_dev" {
			w.WriteHeader(401)
			return
		}
		if status != 200 {
			w.WriteHeader(status)
			_, _ = w.Write([]byte(`{"error":"x"}`))
			return
		}
		body := map[string]any{"jwt": fakeJWT(exp)}
		if inline != nil {
			body["tables"] = inline
		} else if version != "" {
			body["tables"] = version
		}
		if policy != nil {
			body["policy"] = policy
		}
		_ = json.NewEncoder(w).Encode(body)
	})
	mux.HandleFunc("GET /v1/tables/{version}", func(w http.ResponseWriter, r *http.Request) {
		a.tablesCalls.Add(1)
		a.mu.Lock()
		t := a.tablesServed
		a.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("Content-Encoding", "gzip") // like services/decide
		gz := gzip.NewWriter(w)
		_ = json.NewEncoder(gz).Encode(t)
		_ = gz.Close()
	})
	mux.HandleFunc("POST /v1/decide", func(w http.ResponseWriter, r *http.Request) {
		a.decideCalls.Add(1)
		var req decideRequest
		_ = json.NewDecoder(r.Body).Decode(&req)
		a.mu.Lock()
		a.decideBodies = append(a.decideBodies, req)
		fn := a.decideFn
		a.mu.Unlock()
		status, body, delay := 200, any(map[string]any{"verdict": "allow", "ttl": 0}), time.Duration(0)
		if fn != nil {
			status, body, delay = fn(req)
		}
		if delay > 0 {
			select {
			case <-time.After(delay):
			case <-r.Context().Done():
				return
			}
		}
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(status)
		_ = json.NewEncoder(w).Encode(body)
	})
	mux.HandleFunc("POST /v1/heartbeat", func(w http.ResponseWriter, r *http.Request) {
		if strings.HasPrefix(r.Header.Get("Authorization"), "Bearer ey") {
			a.heartbeats.Add(1)
		}
		w.WriteHeader(http.StatusNoContent)
	})
	mux.HandleFunc("POST /v1/events", func(w http.ResponseWriter, r *http.Request) {
		a.mu.Lock()
		hang := a.eventsHang
		a.mu.Unlock()
		if hang != nil {
			select {
			case <-hang:
			case <-r.Context().Done():
			}
		}
		var body struct {
			Events []Event `json:"events"`
		}
		_ = json.NewDecoder(r.Body).Decode(&body)
		a.mu.Lock()
		a.eventBatches = append(a.eventBatches, body.Events)
		a.mu.Unlock()
		w.WriteHeader(202)
	})
	a.srv = httptest.NewServer(mux)
	t.Cleanup(func() {
		a.mu.Lock()
		if a.eventsHang != nil {
			close(a.eventsHang)
			a.eventsHang = nil
		}
		a.mu.Unlock()
		a.srv.Close()
	})
	return a
}

func (a *fakeAPI) setDecide(fn func(req decideRequest) (int, any, time.Duration)) {
	a.mu.Lock()
	a.decideFn = fn
	a.mu.Unlock()
}

// verdict makes the decide endpoint always answer with body.
func (a *fakeAPI) verdict(body map[string]any) {
	a.setDecide(func(decideRequest) (int, any, time.Duration) { return 200, body, 0 })
}

func (a *fakeAPI) lastDecide(t *testing.T) decideRequest {
	t.Helper()
	a.mu.Lock()
	defer a.mu.Unlock()
	if len(a.decideBodies) == 0 {
		t.Fatal("no decide call recorded")
	}
	return a.decideBodies[len(a.decideBodies)-1]
}

func (a *fakeAPI) events() []Event {
	a.mu.Lock()
	defer a.mu.Unlock()
	var out []Event
	for _, b := range a.eventBatches {
		out = append(out, b...)
	}
	return out
}

func (a *fakeAPI) batches() int {
	a.mu.Lock()
	defer a.mu.Unlock()
	return len(a.eventBatches)
}

// logSink collects Logf output safely.
type logSink struct {
	mu    sync.Mutex
	lines []string
}

func (l *logSink) logf(format string, args ...any) {
	l.mu.Lock()
	l.lines = append(l.lines, fmt.Sprintf(format, args...))
	l.mu.Unlock()
}

func (l *logSink) count(substr string) int {
	l.mu.Lock()
	defer l.mu.Unlock()
	n := 0
	for _, s := range l.lines {
		if strings.Contains(s, substr) {
			n++
		}
	}
	return n
}

// fakeClock is a settable clock.
type fakeClock struct {
	mu sync.Mutex
	t  time.Time
}

func (f *fakeClock) now() time.Time {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.t
}

func (f *fakeClock) advance(d time.Duration) {
	f.mu.Lock()
	f.t = f.t.Add(d)
	f.mu.Unlock()
}

type testOpts struct {
	clock *fakeClock
	hook  func(string)
	logs  *logSink
}

// newTestClient wires a Client to the fake API and waits for the license.
func newTestClient(t *testing.T, a *fakeAPI, cfg Config, o ...testOpts) *Client {
	t.Helper()
	var opt testOpts
	if len(o) > 0 {
		opt = o[0]
	}
	if cfg.Key == "" {
		cfg.Key = "fp_test_dev"
	}
	if a != nil && cfg.APIURL == "" {
		cfg.APIURL = a.srv.URL
	}
	if cfg.FlushInterval == 0 {
		cfg.FlushInterval = time.Hour
	}
	if opt.logs == nil {
		opt.logs = &logSink{}
	}
	cfg.Logf = opt.logs.logf
	var internal options
	internal.hook = opt.hook
	if opt.clock != nil {
		internal.now = opt.clock.now
	}
	c := newClient(cfg, internal)
	t.Cleanup(c.Close)
	if c.lic != nil {
		select {
		case <-c.lic.ready:
		case <-time.After(3 * time.Second):
			t.Fatal("license never became ready")
		}
	}
	// Warm the keep-alive connection so the 25 ms decide budget measures
	// the API, not the TCP handshake of the first test request.
	if a != nil {
		if res, err := c.http.Get(a.srv.URL + "/warm"); err == nil {
			res.Body.Close()
		}
	}
	return c
}

func newReq(method, target, ua string, headers ...string) *http.Request {
	r := httptest.NewRequest(method, target, nil)
	r.RemoteAddr = "203.0.113.7:51234"
	if ua != "" {
		r.Header.Set("User-Agent", ua)
	}
	for i := 0; i+1 < len(headers); i += 2 {
		r.Header.Add(headers[i], headers[i+1])
	}
	return r
}

// serve runs one request through the middleware.
func serve(c *Client, r *http.Request) (*httptest.ResponseRecorder, bool) {
	var reached atomic.Bool
	h := c.Middleware(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		reached.Store(true)
		_, _ = w.Write([]byte("origin"))
	}))
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, r)
	return rec, reached.Load()
}

func waitFor(t *testing.T, what string, cond func() bool) {
	t.Helper()
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		if cond() {
			return
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatalf("timed out waiting for %s", what)
}

// testTables: one IP-verified AI family, one AI family that is also a
// search engine (the Bingbot tie), and a search engine.
func testTables() *Tables {
	return &Tables{
		Version: "v-test",
		Families: []TableFamily{
			{ID: "openai:gptbot", UATokens: []string{"GPTBot"}, Purpose: "training",
				Verify: []string{"ip", "wba"}, IPRanges: []string{"20.171.206.0/24", "2a01:4f8::/32"}},
			{ID: "microsoft:bingbot-ai", UATokens: []string{"bingbot"}, Purpose: "search",
				Verify: []string{"ip"}, IPRanges: []string{"157.55.39.0/24"}},
		},
		SearchEngines: []SearchEngine{
			{ID: "microsoft:bingbot", UATokens: []string{"bingbot"}, RDNSSuffixes: []string{".search.msn.com"}},
		},
	}
}
