package api

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
)

// Regression (audit H2): a client cycling unknown keys is cut off per IP, and
// a 1 MB key is refused without a control-plane call.
func TestLicenseEndpointLimitsUnknownKeysPerIP(t *testing.T) {
	var calls atomic.Int64
	control := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		calls.Add(1)
		w.WriteHeader(http.StatusNotFound)
	}))
	t.Cleanup(control.Close)
	ts, s := testServer(t)
	s.Keys = license.NewKeyValidator(control.URL, "tok")

	if _, code := getLicense(t, ts, "fp_live_"+strings.Repeat("x", 1<<20)); code != http.StatusUnauthorized {
		t.Errorf("huge key: http %d, want 401", code)
	}
	if calls.Load() != 0 {
		t.Fatalf("huge key reached the control plane")
	}
	got429 := false
	for i := 0; i < licensePerIPBurst+5; i++ {
		_, code := getLicense(t, ts, "fp_live_unknown"+strings.Repeat("0", 20)+string(rune('a'+i%26))+string(rune('a'+i/26)))
		if code == http.StatusTooManyRequests {
			got429 = true
			break
		}
	}
	if !got429 {
		t.Errorf("no 429 after %d unknown keys from one IP", licensePerIPBurst+5)
	}
	if calls.Load() > licensePerIPBurst {
		t.Errorf("control calls = %d, want at most the per-IP burst %d", calls.Load(), licensePerIPBurst)
	}
}
