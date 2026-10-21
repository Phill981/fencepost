package api

import (
	"context"
	"fmt"
	"strings"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
)

const chromeJA4 = "t13d1516h2_8daaf6152771_02713d6af862"

func browserReq(ip, ua, fp string) *DecideRequest {
	return &DecideRequest{
		IP: ip, Method: "GET", Path: "/", UA: ua, JA4: fp,
		Hdr: [][2]string{{"accept", "text/html"}, {"accept-language", "en"}, {"referer", "https://example.org/"}},
	}
}

// Regression (audit M3): one tenant rotating UAs over a common JA4 must not
// put ja4:ua_rotation on other sites' (or other networks') visitors.
func TestJA4RotationIsScopedToSiteAndNetwork(t *testing.T) {
	_, fresh := testServer(t)
	fresh.JA4 = ja4.NewMemory()
	ctx := context.Background()
	baseline := fresh.decide(ctx, "site_victim", browserReq("203.0.113.9", "Mozilla/5.0 Chrome/120.0", chromeJA4)).Score

	_, s := testServer(t)
	s.JA4 = ja4.NewMemory()
	for i := 0; i < 10; i++ {
		s.decide(ctx, "site_attacker", browserReq("198.51.100.7",
			fmt.Sprintf("Mozilla/5.0 Chrome/%d.0", 100+i), chromeJA4))
	}
	// Same site, same /24: the rotation is real evidence there.
	if own := s.decide(ctx, "site_attacker", browserReq("198.51.100.8", "Mozilla/5.0 Chrome/99.0", chromeJA4)); own.Score <= baseline {
		t.Fatalf("rotating network scored %d, want above the baseline %d", own.Score, baseline)
	}
	if got := s.decide(ctx, "site_victim", browserReq("203.0.113.9", "Mozilla/5.0 Chrome/120.0", chromeJA4)).Score; got != baseline {
		t.Errorf("other site: score %d, want the baseline %d (rotation leaked across tenants)", got, baseline)
	}
	if got := s.decide(ctx, "site_attacker", browserReq("192.0.2.4", "Mozilla/5.0 Chrome/120.0", chromeJA4)).Score; got != baseline {
		t.Errorf("other network: score %d, want the baseline %d", got, baseline)
	}
}

func TestOversizedOrMalformedJA4IsIgnored(t *testing.T) {
	for _, fp := range []string{strings.Repeat("a", 65), "t13d1909<script>", "T13D1909_ABC"} {
		if ja4.Valid(fp) {
			t.Errorf("Valid(%q) = true", fp)
		}
		if sigs := ja4.Signals(fp, ja4.Stats{DistinctUAs: 99}); len(sigs) != 0 {
			t.Errorf("Signals(%q) = %v, want none", fp, sigs)
		}
	}
	if !ja4.Valid(chromeJA4) || !ja4.Valid("t13d1909_x") {
		t.Error("a real JA4 must be valid")
	}
}
