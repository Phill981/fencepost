package api

import (
	"context"
	"fmt"
	"maps"
	"strings"
	"sync"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

const (
	h2ChromeUA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
	h2GoFP     = "2:0;4:4194304;5:1048576;6:10485760|1073741824|0|a,m,p,s"
	h2ChromeFP = "1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p"
)

func h2Body(ip, ua, h2 string) map[string]any {
	b := map[string]any{
		"site": "site_dev", "ip": ip, "method": "GET", "path": "/blog/x", "ua": ua,
		"hdr": [][]string{{"accept", "text/html"}, {"accept-language", "de-AT"}, {"referer", "https://example.org/"}},
	}
	if h2 != "" {
		b["h2"] = h2
	}
	return b
}

func TestDecideH2LibraryFingerprintRaisesScore(t *testing.T) {
	ts, _ := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	base, _ := postDecide(t, ts, jwt, h2Body("84.112.33.20", h2ChromeUA, ""))
	lib, code := postDecide(t, ts, jwt, h2Body("84.112.33.21", h2ChromeUA, h2GoFP))
	if code != 200 {
		t.Fatalf("status %d", code)
	}
	if lib.Score != base.Score+score.WH2LibraryFP {
		t.Errorf("browser UA on Go h2 fp scored %d, want %d", lib.Score, base.Score+score.WH2LibraryFP)
	}
	// Evidence only — never a block on its own.
	if lib.Score >= 60 || lib.Verdict == "block" {
		t.Errorf("h2 alone escalated to %d / %s", lib.Score, lib.Verdict)
	}

	// A matching browser fingerprint is a small credit (floored at 0).
	br, _ := postDecide(t, ts, jwt, h2Body("84.112.33.22", h2ChromeUA, h2ChromeFP))
	if want := max(0, base.Score+score.WH2BrowserFP); br.Score != want {
		t.Errorf("chrome UA on chrome fp scored %d, want %d", br.Score, want)
	}

	// Malformed or absent: neutral.
	for _, h2 := range []string{"garbage", "1:1|0|0|zz", strings.Repeat("9", 4096)} {
		out, code := postDecide(t, ts, jwt, h2Body("84.112.33.23", h2ChromeUA, h2))
		if code != 200 || out.Score != base.Score {
			t.Errorf("h2=%.20q: status %d score %d, want 200 / %d", h2, code, out.Score, base.Score)
		}
	}
}

func TestDecideH2RotationUsesJA4Tracker(t *testing.T) {
	ts, s := testServer(t)
	s.JA4 = ja4.NewMemory()
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	var out DecideResponse
	for i := range ja4.RotationThreshold + 1 {
		out, _ = postDecide(t, ts, jwt, h2Body("84.112.33.30",
			fmt.Sprintf("Mozilla/5.0 (X11) AppleWebKit/537.36 Chrome/%d.0 Safari/537.36", 120+i), h2GoFP))
	}
	base, _ := postDecide(t, ts, jwt, h2Body("84.112.33.31", h2ChromeUA, ""))
	if want := base.Score + score.WH2LibraryFP + score.WH2Rotation; out.Score != want {
		t.Errorf("rotating UAs on one h2 fp scored %d, want %d", out.Score, want)
	}
}

// spyTracker records which keys were observed.
type spyTracker struct {
	inner ja4.Tracker
	mu    sync.Mutex
	keys  []string
}

func (s *spyTracker) Observe(ctx context.Context, fp, ua string) ja4.Stats {
	s.mu.Lock()
	s.keys = append(s.keys, fp)
	s.mu.Unlock()
	return s.inner.Observe(ctx, fp, ua)
}

func (s *spyTracker) h2Calls() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	n := 0
	for _, k := range s.keys {
		if strings.HasPrefix(k, "h2:") {
			n++
		}
	}
	return n
}

// Cost ordering: layer 4d runs only when layers 1-3 were inconclusive.
func TestDecideH2NotEvaluatedWhenCheapLayersConclusive(t *testing.T) {
	ts, s := testServer(t)
	spy := &spyTracker{inner: ja4.NewMemory()}
	s.JA4 = spy
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	conclusive := []map[string]any{
		// Layer 1: a declared crawler identity from the tables.
		h2Body("84.112.33.40", "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.1; +https://openai.com/gptbot)", h2GoFP),
		// Layers 2-3 already >= 60: raw tool UA from a datacenter, bare headers.
		{"site": "site_dev", "ip": "3.208.1.1", "method": "GET", "path": "/blog/x", "ua": "python-requests/2.32", "h2": h2GoFP},
	}
	for _, body := range conclusive {
		without := maps.Clone(body)
		delete(without, "h2")
		a, _ := postDecide(t, ts, jwt, without)
		b, _ := postDecide(t, ts, jwt, body)
		if a.Score != b.Score || a.Verdict != b.Verdict {
			t.Errorf("ua %v: h2 changed a conclusive decision (%d/%s -> %d/%s)", body["ua"], a.Score, a.Verdict, b.Score, b.Verdict)
		}
	}
	if n := spy.h2Calls(); n != 0 {
		t.Errorf("h2 counter touched %d times on conclusive requests", n)
	}

	// Control: an inconclusive request does engage the layer.
	postDecide(t, ts, jwt, h2Body("84.112.33.41", h2ChromeUA, h2GoFP))
	if n := spy.h2Calls(); n != 1 {
		t.Errorf("h2 counter calls on an inconclusive request = %d, want 1", n)
	}
}
