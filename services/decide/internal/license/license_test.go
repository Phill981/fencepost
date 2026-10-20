package license

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

var secret = []byte("test-secret")

func TestIssueAndValidateRoundTrip(t *testing.T) {
	now := time.Now()
	tok, err := Issue(secret, "site_abc", "growth", "v2026.10.14.1", now)
	if err != nil {
		t.Fatalf("Issue: %v", err)
	}
	c, err := Validate(secret, tok)
	if err != nil {
		t.Fatalf("Validate: %v", err)
	}
	if c.Site != "site_abc" || c.Plan != "growth" || c.Tables != "v2026.10.14.1" {
		t.Errorf("claims = %+v", c)
	}
	if c.Quota != 5_000_000 {
		t.Errorf("quota = %d, want 5000000 for growth", c.Quota)
	}
	exp := c.ExpiresAt.Time
	if d := exp.Sub(now); d < 23*time.Hour || d > 25*time.Hour {
		t.Errorf("expiry %v from now, want ~24h", d)
	}
}

func TestValidateRejectsWrongSecretAndGarbage(t *testing.T) {
	tok, _ := Issue(secret, "site_abc", "growth", "v1", time.Now())
	if _, err := Validate([]byte("other-secret"), tok); err == nil {
		t.Error("token signed with another secret validated")
	}
	if _, err := Validate(secret, "not.a.jwt"); err == nil {
		t.Error("garbage token validated")
	}
}

func TestValidateRejectsExpired(t *testing.T) {
	tok, _ := Issue(secret, "site_abc", "growth", "v1", time.Now().Add(-25*time.Hour))
	if _, err := Validate(secret, tok); err == nil {
		t.Error("expired token validated")
	}
}

func TestDevKeys(t *testing.T) {
	v := NewKeyValidator("", "")
	for _, key := range []string{"fp_test_dev", "fp_live_dev"} {
		ent, err := v.Validate(context.Background(), key)
		if err != nil {
			t.Fatalf("Validate(%q): %v", key, err)
		}
		if ent.SiteID != "site_dev" || ent.Plan != "growth" || ent.Status != "active" {
			t.Errorf("entitlement for %q = %+v", key, ent)
		}
	}
	if _, err := v.Validate(context.Background(), "fp_live_other"); !errors.Is(err, ErrInvalidKey) {
		t.Errorf("unknown dev key: err = %v, want ErrInvalidKey", err)
	}
	if _, err := v.Validate(context.Background(), "sk_not_fencepost"); !errors.Is(err, ErrInvalidKey) {
		t.Errorf("bad prefix: err = %v, want ErrInvalidKey", err)
	}
}

func TestControlPlaneEntitlementsAndCache(t *testing.T) {
	var calls int
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		if r.Header.Get("X-Internal-Token") != "tok123" {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		switch r.Header.Get("X-Fencepost-Key") {
		case "fp_live_good":
			w.Write([]byte(`{"site_id":"site_42","plan":"starter","status":"active"}`))
		case "fp_live_suspended":
			w.WriteHeader(http.StatusPaymentRequired)
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer ts.Close()

	v := NewKeyValidator(ts.URL, "tok123")
	ent, err := v.Validate(context.Background(), "fp_live_good")
	if err != nil {
		t.Fatalf("good key: %v", err)
	}
	if ent.SiteID != "site_42" || ent.Plan != "starter" {
		t.Errorf("entitlement = %+v", ent)
	}
	// Second call must hit the 60 s cache, not the control plane.
	before := calls
	if _, err := v.Validate(context.Background(), "fp_live_good"); err != nil {
		t.Fatalf("cached key: %v", err)
	}
	if calls != before {
		t.Errorf("entitlement not cached: %d extra upstream calls", calls-before)
	}

	if _, err := v.Validate(context.Background(), "fp_live_suspended"); !errors.Is(err, ErrSuspended) {
		t.Errorf("402 upstream: err = %v, want ErrSuspended", err)
	}
	if _, err := v.Validate(context.Background(), "fp_live_unknown"); !errors.Is(err, ErrSuspended) {
		t.Errorf("404 upstream: err = %v, want ErrSuspended", err)
	}
}

func TestPlanQuota(t *testing.T) {
	if PlanQuota("free") != 50_000 || PlanQuota("agency") != 15_000_000 || PlanQuota("scale") != 15_000_000 {
		t.Error("plan quotas wrong")
	}
	if PlanQuota("weird") != 1_000_000 {
		t.Error("default quota wrong")
	}
}
