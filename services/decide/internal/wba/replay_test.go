package wba

import (
	"context"
	"testing"
	"time"
)

func TestMemoryReplayOncePerWindow(t *testing.T) {
	m := NewMemoryReplay()
	now := time.Unix(1_800_000_000, 0)
	m.now = func() time.Time { return now }
	ctx := context.Background()
	if !m.FirstUse(ctx, "k", time.Minute) || m.FirstUse(ctx, "k", time.Minute) {
		t.Fatal("second use within the window must be a replay")
	}
	now = now.Add(2 * time.Minute)
	if !m.FirstUse(ctx, "k", time.Minute) {
		t.Error("after the window the key may be used again")
	}
	m.max = 10
	for i := 0; i < 100; i++ {
		m.FirstUse(ctx, string(rune('a'+i)), time.Minute)
	}
	if len(m.seen) > 10 {
		t.Errorf("replay set grew to %d, cap 10", len(m.seen))
	}
}

func TestAuthorityAllowed(t *testing.T) {
	d := []string{"example.com", "*.shop.net"}
	for host, want := range map[string]bool{
		"example.com": true, "www.example.com": true, "example.com:8443": true,
		"badexample.com": false, "shop.net": false, "a.shop.net": true, "evil.org": false, "": false,
	} {
		if got := AuthorityAllowed(host, d); got != want {
			t.Errorf("AuthorityAllowed(%q) = %v, want %v", host, got, want)
		}
	}
}

// Regression (coordinator item to M5): a signature may not claim more than
// MaxValidity of lifetime, however far expires is set.
func TestLongLivedSignatureIsInvalid(t *testing.T) {
	pub, priv, kid := newKey(t)
	v := verifierFor(pub, kid)
	if o := v.Verify(signedRequest(t, priv, kid, t0.Unix()-10, t0.Unix()+86400)); o.Status != StatusInvalid {
		t.Errorf("24 h signature: status %v, want invalid", o.Status)
	}
	if o := v.Verify(signedRequest(t, priv, kid, t0.Unix()-10, t0.Unix()+290)); o.Status != StatusValid {
		t.Errorf("5 min signature: %+v", o)
	}
}
