package fencepost

import (
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"
)

func TestKeepAlivePingsWhileIdle(t *testing.T) {
	a := newFakeAPI(t)
	c := newTestClient(t, a, Config{KeepAliveInterval: 20 * time.Millisecond})
	waitFor(t, "2 heartbeats", func() bool { return a.heartbeats.Load() >= 2 })
	c.Close()
	n := a.heartbeats.Load()
	time.Sleep(60 * time.Millisecond)
	if got := a.heartbeats.Load(); got != n {
		t.Errorf("heartbeats after Close: %d, want %d", got, n)
	}
}

func TestKeepAliveSkipsWhileDecideIsReached(t *testing.T) {
	a := newFakeAPI(t)
	c := newTestClient(t, a, Config{KeepAliveInterval: time.Hour})
	c.Decide(newReq("GET", "/", "Mozilla/5.0"))
	c.ka.tick(make(chan struct{}))
	if a.heartbeats.Load() != 0 {
		t.Fatal("a decide call a moment ago makes the keep-alive unnecessary")
	}
	c.lastContact.Store(time.Now().Add(-2 * time.Hour).UnixNano())
	c.ka.tick(make(chan struct{}))
	if a.heartbeats.Load() != 1 {
		t.Fatalf("idle: %d heartbeats, want 1", a.heartbeats.Load())
	}
}

func TestKeepAliveFailsSilentlyAndCanBeSwitchedOff(t *testing.T) {
	hang := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { <-r.Context().Done() }))
	defer hang.Close()
	k := &keepAlive{apiURL: hang.URL, client: http.DefaultClient, jwt: func() string { return "jwt" },
		interval: time.Hour, timeout: 20 * time.Millisecond, lastContact: new(atomic.Int64)}
	start := time.Now()
	k.tick(make(chan struct{}))
	if time.Since(start) > 500*time.Millisecond || k.failed.Load() != 1 {
		t.Fatalf("hanging PoP: %v, failed=%d", time.Since(start), k.failed.Load())
	}
	k.apiURL = "http://127.0.0.1:1"
	k.tick(make(chan struct{}))
	if k.failed.Load() != 2 {
		t.Fatal("refused connection must count as a failure, silently")
	}

	a := newFakeAPI(t)
	if c := newTestClient(t, a, Config{DisableKeepAlive: true}); c.ka != nil {
		t.Fatal("DisableKeepAlive must not start the keep-alive")
	}
	if keepAliveUnavailable(func(k string) string {
		if k == "AWS_LAMBDA_FUNCTION_NAME" {
			return "fn"
		}
		return ""
	}) == "" {
		t.Fatal("Lambda must switch the keep-alive off")
	}
}

func TestBootLicenseRetriedWithBackoff(t *testing.T) {
	a := newFakeAPI(t)
	a.mu.Lock()
	a.licenseStatus = 503
	a.mu.Unlock()
	c := newTestClient(t, a, Config{LicenseRetry: 10 * time.Millisecond, ReadyTimeout: 20 * time.Millisecond})
	waitFor(t, "a retry", func() bool { return a.licenseCalls.Load() >= 2 })
	a.mu.Lock()
	a.licenseStatus = 200
	a.mu.Unlock()
	waitFor(t, "a license", func() bool { return c.lic.jwt() != "" })
	calls := a.licenseCalls.Load()
	time.Sleep(80 * time.Millisecond)
	if a.licenseCalls.Load() != calls {
		t.Error("no more bootstrap retries once licensed")
	}
}

func TestRetryDelayIsCappedDoubling(t *testing.T) {
	m := &licenseManager{}
	for attempt, want := range []time.Duration{5 * time.Second, 10 * time.Second, 20 * time.Second, 40 * time.Second,
		80 * time.Second, 160 * time.Second, 5 * time.Minute, 5 * time.Minute} {
		for range 20 {
			d := m.retryDelay(attempt)
			if d < want*8/10 || d > want*12/10 {
				t.Fatalf("attempt %d: %v, want %v ±20 %%", attempt, d, want)
			}
		}
	}
	if d := m.retryDelay(1000); d > 6*time.Minute {
		t.Fatalf("cap: %v", d)
	}
}
