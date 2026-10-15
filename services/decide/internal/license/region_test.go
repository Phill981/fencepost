package license

import (
	"context"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/golang-jwt/jwt/v5"
)

func TestIssueRegionRoundTrip(t *testing.T) {
	tok, err := IssueRegion(secret, "site_us", "growth", " US ", "v1", time.Now())
	if err != nil {
		t.Fatal(err)
	}
	c, err := Validate(secret, tok)
	if err != nil {
		t.Fatal(err)
	}
	if c.Region != "us" || c.DataRegion() != "us" {
		t.Fatalf("region = %q / %q, want us", c.Region, c.DataRegion())
	}
}

func TestIssueDefaultsToEU(t *testing.T) {
	tok, _ := Issue(secret, "site_abc", "growth", "v1", time.Now())
	c, err := Validate(secret, tok)
	if err != nil {
		t.Fatal(err)
	}
	if c.DataRegion() != "eu" {
		t.Fatalf("Issue region = %q, want eu", c.DataRegion())
	}
}

// A token minted before regions existed has no region claim at all; it must
// mean the default region (where every event was stored until now).
func TestPreRegionTokenMeansDefaultRegion(t *testing.T) {
	type oldClaims struct {
		Site   string `json:"site"`
		Plan   string `json:"plan"`
		Quota  int64  `json:"quota"`
		Tables string `json:"tables"`
		jwt.RegisteredClaims
	}
	now := time.Now()
	tok, err := jwt.NewWithClaims(jwt.SigningMethodHS256, oldClaims{
		Site: "site_old", Plan: "free", Tables: "v1",
		RegisteredClaims: jwt.RegisteredClaims{ExpiresAt: jwt.NewNumericDate(now.Add(time.Hour))},
	}).SignedString(secret)
	if err != nil {
		t.Fatal(err)
	}
	c, err := Validate(secret, tok)
	if err != nil {
		t.Fatal(err)
	}
	if c.Region != "" || c.DataRegion() != DefaultRegion {
		t.Fatalf("old token region = %q / %q", c.Region, c.DataRegion())
	}
	var nilClaims *Claims
	if nilClaims.DataRegion() != DefaultRegion {
		t.Fatal("nil claims must mean the default region")
	}
}

func TestEntitlementCarriesRegion(t *testing.T) {
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.Header.Get("X-Fencepost-Key") {
		case "fp_live_us":
			w.Write([]byte(`{"site_id":"site_us","plan":"growth","status":"active","region":"us"}`))
		default: // an older control plane: no region field
			w.Write([]byte(`{"site_id":"site_eu","plan":"growth","status":"active"}`))
		}
	}))
	defer ts.Close()
	v := NewKeyValidator(ts.URL, "")
	us, err := v.Validate(context.Background(), "fp_live_us")
	if err != nil || us.Region != "us" {
		t.Fatalf("us entitlement = %+v, %v", us, err)
	}
	eu, err := v.Validate(context.Background(), "fp_live_old")
	if err != nil || eu.Region != "eu" {
		t.Fatalf("region-less entitlement = %+v, %v (want eu)", eu, err)
	}
	dev, _ := NewKeyValidator("", "").Validate(context.Background(), "fp_test_dev")
	if dev.Region != "eu" {
		t.Fatalf("dev key region = %q", dev.Region)
	}
}

func TestNormalizeRegion(t *testing.T) {
	for in, want := range map[string]string{"": "eu", " ": "eu", "EU": "eu", "us": "us", " Us\n": "us", "apac": "apac"} {
		if got := NormalizeRegion(in); got != want {
			t.Errorf("NormalizeRegion(%q) = %q, want %q", in, got, want)
		}
	}
}
