package api

import (
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
)

// Regression (audit L2): a license JWT stops working within RecheckEvery once
// its key is revoked, instead of living out its 24 h TTL.
func TestRevokedKeyTokensAreRefused(t *testing.T) {
	const key = "fp_live_abcdefghijklmnopqrstuvwxyz012345"
	var revoked atomic.Bool
	var hashChecks atomic.Int64
	control := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if kh := r.Header.Get("X-Fencepost-Key-Hash"); kh != "" {
			hashChecks.Add(1)
			if kh != license.KeyHash(key) {
				t.Errorf("re-check sent hash %q", kh)
			}
		} else if r.Header.Get("X-Fencepost-Key") != key {
			w.WriteHeader(http.StatusNotFound)
			return
		}
		if revoked.Load() {
			w.WriteHeader(http.StatusNotFound)
			return
		}
		w.Write([]byte(`{"site_id":"site_x","plan":"growth","status":"active","domains":["Example.com"]}`))
	}))
	t.Cleanup(control.Close)
	ts, s := testServer(t)
	s.Keys = license.NewKeyValidator(control.URL, "tok")
	s.Revocations = license.NewRevocations(control.URL, "tok")
	now := time.Now()
	var offset atomic.Int64
	s.Revocations.SetClock(func() time.Time { return now.Add(time.Duration(offset.Load())) })

	jwt, code := getLicense(t, ts, key)
	if code != http.StatusOK {
		t.Fatalf("license: http %d", code)
	}
	claims, err := license.Validate(s.JWTSecret, jwt)
	if err != nil || claims.KeyHash != license.KeyHash(key) || len(claims.Domains) != 1 || claims.Domains[0] != "example.com" {
		t.Fatalf("claims = %+v, %v", claims, err)
	}
	body := map[string]any{"site": "site_x", "ip": "203.0.113.5", "method": "GET", "path": "/", "ua": "curl/8"}
	if _, code := postDecide(t, ts, jwt, body); code != http.StatusOK {
		t.Fatalf("fresh token: http %d", code)
	}
	if hashChecks.Load() != 0 {
		t.Errorf("a freshly issued token must not trigger a re-check")
	}

	revoked.Store(true)
	offset.Store(int64(license.RecheckEvery + time.Second))
	postDecide(t, ts, jwt, body) // stale: schedules the re-check, still served
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		if _, code := postDecide(t, ts, jwt, body); code == http.StatusUnauthorized {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatalf("token of a revoked key still accepted (hash checks: %d)", hashChecks.Load())
}
