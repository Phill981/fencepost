package behaviour

import (
	"context"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

func TestMatchesHoneypot(t *testing.T) {
	cases := []struct {
		path     string
		patterns []string
		want     bool
	}{
		{"/.env", nil, true},
		{"/wp-admin/setup-config.php", nil, true},
		{"/blog/post-1", nil, false},
		{"/", nil, false},
		{"/trap", []string{"/trap"}, true},
		{"/trap/deep/er", []string{"/trap/*"}, true},
		{"/trapped", []string{"/trap/*"}, false},
	}
	for _, c := range cases {
		if got := MatchesHoneypot(c.path, c.patterns); got != c.want {
			t.Errorf("MatchesHoneypot(%q, %v) = %v, want %v", c.path, c.patterns, got, c.want)
		}
	}
}

func TestIsAsset(t *testing.T) {
	assets := []string{"/app.js", "/style.css", "/img/logo.png", "/f.woff2", "/a/b/c.svg"}
	for _, p := range assets {
		if !isAsset(p) {
			t.Errorf("isAsset(%q) = false, want true", p)
		}
	}
	pages := []string{"/", "/blog/post", "/index.html", "/api/v1/things", "/docs/"}
	for _, p := range pages {
		if isAsset(p) {
			t.Errorf("isAsset(%q) = true, want false", p)
		}
	}
}

func TestRatioStarved(t *testing.T) {
	if ratioStarved(5, 0) {
		t.Error("below the minimum sample count must not engage")
	}
	if !ratioStarved(ratioMinRequests, 0) {
		t.Error("html-only traffic at the sample threshold should engage")
	}
	if ratioStarved(30, 20) {
		t.Error("a browser-like asset mix must not engage")
	}
}

func TestGapStatsRegularVersusJittered(t *testing.T) {
	var regular []int64
	for i := range 12 {
		regular = append(regular, int64(i)*1000)
	}
	mean, cv, ok := gapStats(regular)
	if !ok {
		t.Fatal("twelve evenly spaced samples must produce stats")
	}
	if mean != time.Second {
		t.Errorf("regular mean gap = %v, want 1s", mean)
	}
	if cv > timingMaxCV {
		t.Errorf("metronomic traffic cv = %v, want <= %v", cv, timingMaxCV)
	}

	jitter := []int64{200, 1500, 400, 2600, 150, 3000, 700, 1900, 320, 2400, 80}
	irregular := []int64{0}
	at := int64(0)
	for _, d := range jitter {
		at += d
		irregular = append(irregular, at)
	}
	if _, cv, ok := gapStats(irregular); !ok || cv <= timingMaxCV {
		t.Errorf("jittered traffic cv = %v (ok=%v), want cv > %v", cv, ok, timingMaxCV)
	}

	if _, _, ok := gapStats([]int64{0, 1000, 2000}); ok {
		t.Error("too few samples must report ok=false")
	}
}

func TestMemoryHoneypotSignalAndOffenderMemory(t *testing.T) {
	ctx := context.Background()
	tr := NewMemory()

	sigs := tr.Observe(ctx, "site_a:198.51.100.7", "/.env", nil)
	if weightOf(sigs, "behaviour:honeypot") == 0 {
		t.Fatalf("a honeypot hit must produce a honeypot signal, got %+v", sigs)
	}

	// The offender is remembered: an ordinary later request still carries
	// reduced-weight evidence.
	later := tr.Observe(ctx, "site_a:198.51.100.7", "/blog/post", nil)
	if weightOf(later, "behaviour:honeypot_offender") == 0 {
		t.Errorf("offender memory must flag later requests, got %+v", later)
	}

	// A different source key is unaffected.
	other := tr.Observe(ctx, "site_a:198.51.100.8", "/blog/post", nil)
	if len(other) != 0 {
		t.Errorf("unrelated key must carry no signals, got %+v", other)
	}
}

func TestMemoryAssetRatioEngagesOnlyForHTMLOnlyTraffic(t *testing.T) {
	ctx := context.Background()

	scraper := NewMemory()
	var last []score.Signal
	for range ratioMinRequests + 2 {
		last = scraper.Observe(ctx, "site_a:203.0.113.5", "/blog/post", nil)
	}
	if weightOf(last, "behaviour:no_assets") == 0 {
		t.Errorf("html-only traffic must trigger the ratio heuristic, got %+v", last)
	}

	browser := NewMemory()
	for i := range ratioMinRequests * 2 {
		path := "/app.js"
		if i%3 == 0 {
			path = "/blog/post"
		}
		last = browser.Observe(ctx, "site_a:203.0.113.6", path, nil)
	}
	if weightOf(last, "behaviour:no_assets") != 0 {
		t.Errorf("browser-like traffic must not trigger the ratio heuristic, got %+v", last)
	}
}

// weightOf returns the weight of the signal whose evidence starts with prefix.
func weightOf(sigs []score.Signal, prefix string) int {
	for _, s := range sigs {
		if len(s.Evidence) >= len(prefix) && s.Evidence[:len(prefix)] == prefix {
			return s.Weight
		}
	}
	return 0
}
