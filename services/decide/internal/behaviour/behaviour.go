// Package behaviour implements the layer-4a behavioural heuristics:
// honeypot-path hits (with a 1 h memory of offending IPs), the HTML/asset
// fetch ratio (browsers pull assets, scrapers don't) and inter-request
// timing regularity (metronomic crawling). State is kept per source key
// (site:ip) — Redis-backed when REDIS_URL is set, otherwise in memory, the
// same fallback pattern as internal/ratelimit. Every path fails open: a
// storage error degrades to "no signal", never to an error on the hot path.
package behaviour

import (
	"context"
	"math"
	"strings"
	"sync"
	"time"

	"github.com/redis/go-redis/v9"

	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelog"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

// DefaultHoneypots is the embedded default honeypot list, used whenever the
// site policy carries no "honeypots" key (the control plane does not send it
// yet; the key is parsed as optional). Patterns use the same syntax as policy
// routes: exact match, or a trailing "/*" that matches the prefix and
// anything below it. These are paths no legitimate visitor of a site that
// doesn't serve them has any business requesting.
var DefaultHoneypots = []string{
	"/wp-admin/*",
	"/wp-login.php",
	"/xmlrpc.php",
	"/.env",
	"/.git/*",
	"/.aws/*",
	"/.ssh/*",
	"/.DS_Store",
	"/phpmyadmin/*",
	"/phpMyAdmin/*",
	"/cgi-bin/*",
	"/vendor/phpunit/*",
	"/server-status",
	"/actuator/*",
	"/config.php",
	"/backup.sql",
	"/etc/passwd",
}

// Tuning constants for the three heuristics.
const (
	offenderTTL      = time.Hour        // how long a honeypot hit taints an IP
	ratioWindow      = 10 * time.Minute // html/asset counter window
	ratioMinRequests = 10               // minimum observations before the ratio engages
	timingRingSize   = 16               // timestamps kept per key
	timingMinGaps    = 8                // minimum gap samples before CV engages
	timingMaxMeanGap = 10 * time.Second // metronomic only when crawling this fast
	timingMaxCV      = 0.15             // coefficient of variation threshold
)

// Tracker records one request for a source key and returns the behavioural
// signals it triggers. honeypots may be nil → DefaultHoneypots.
type Tracker interface {
	Observe(ctx context.Context, key, path string, honeypots []string) []score.Signal
}

// MatchesHoneypot reports whether path (normalised, policy.NormalizePath)
// matches any honeypot pattern (route-pattern syntax), case-insensitively:
// a probe for /WP-LOGIN.PHP is the same probe. nil patterns means the
// embedded default list.
func MatchesHoneypot(path string, patterns []string) bool {
	if patterns == nil {
		patterns = DefaultHoneypots
	}
	for _, p := range patterns {
		if policy.MatchPatternFold(p, path) {
			return true
		}
	}
	return false
}

// assetExtensions classify a path as asset-ish: things browsers fetch as
// page subresources and scrapers typically skip.
var assetExtensions = map[string]struct{}{
	"js": {}, "mjs": {}, "css": {}, "map": {},
	"png": {}, "jpg": {}, "jpeg": {}, "gif": {}, "webp": {}, "avif": {},
	"svg": {}, "ico": {},
	"woff": {}, "woff2": {}, "ttf": {}, "otf": {}, "eot": {},
	"mp4": {}, "webm": {}, "mp3": {}, "ogg": {}, "wav": {},
}

// isAsset reports whether a path looks like a page subresource by extension.
// Everything else (no extension, .html, .php, API routes, ...) counts as
// html-ish for the ratio heuristic.
func isAsset(path string) bool {
	if i := strings.IndexByte(path, '?'); i >= 0 {
		path = path[:i]
	}
	slash := strings.LastIndexByte(path, '/')
	dot := strings.LastIndexByte(path, '.')
	if dot <= slash { // no extension in the last segment
		return false
	}
	ext := strings.ToLower(path[dot+1:])
	_, ok := assetExtensions[ext]
	return ok
}

// ratioStarved reports whether the counters show html with near-zero assets:
// at least ratioMinRequests observations with assets <= 5% of the total.
func ratioStarved(html, asset int) bool {
	total := html + asset
	return total >= ratioMinRequests && asset*20 <= total
}

// gapStats computes mean gap and coefficient of variation for a chronological
// series of timestamps (unix milliseconds). ok is false with fewer than
// timingMinGaps gaps or a non-positive mean.
func gapStats(ms []int64) (mean time.Duration, cv float64, ok bool) {
	if len(ms) < timingMinGaps+1 {
		return 0, 0, false
	}
	gaps := make([]float64, 0, len(ms)-1)
	for i := 1; i < len(ms); i++ {
		gaps = append(gaps, float64(ms[i]-ms[i-1]))
	}
	var sum float64
	for _, g := range gaps {
		sum += g
	}
	m := sum / float64(len(gaps))
	if m <= 0 {
		return 0, 0, false
	}
	var varsum float64
	for _, g := range gaps {
		d := g - m
		varsum += d * d
	}
	std := math.Sqrt(varsum / float64(len(gaps)))
	return time.Duration(m) * time.Millisecond, std / m, true
}

// metronomic applies the timing thresholds to a chronological ms series.
func metronomic(ms []int64) bool {
	mean, cv, ok := gapStats(ms)
	return ok && mean < timingMaxMeanGap && cv < timingMaxCV
}

// signalsFrom assembles the signal list from the three raw observations.
// A fresh honeypot hit and the offender-memory bonus never stack: the direct
// hit already carries the larger weight.
func signalsFrom(hpHit, hpKnown, starved, regular bool) []score.Signal {
	var sigs []score.Signal
	switch {
	case hpHit:
		sigs = append(sigs, score.Signal{Weight: score.WHoneypot, Evidence: "behaviour:honeypot"})
	case hpKnown:
		sigs = append(sigs, score.Signal{Weight: score.WHoneypotRepeat, Evidence: "behaviour:honeypot_offender"})
	}
	if starved {
		sigs = append(sigs, score.Signal{Weight: score.WAssetStarvation, Evidence: "behaviour:no_assets"})
	}
	if regular {
		sigs = append(sigs, score.Signal{Weight: score.WMetronomic, Evidence: "behaviour:metronomic"})
	}
	return sigs
}

// ---- In-memory tracker ----

type entry struct {
	flaggedUntil time.Time // honeypot offender memory
	html, asset  int
	ratioStart   time.Time
	ts           [timingRingSize]int64 // unix ms ring, tsPos = next write
	tsN, tsPos   int
	lastSeen     time.Time
}

// Memory is the in-memory Tracker (used when REDIS_URL is unset).
type Memory struct {
	mu      sync.Mutex
	entries map[string]*entry
	now     func() time.Time
	hits    int
}

// NewMemory builds an in-memory tracker.
func NewMemory() *Memory {
	return &Memory{entries: map[string]*entry{}, now: time.Now}
}

// Observe implements Tracker.
func (m *Memory) Observe(_ context.Context, key, path string, honeypots []string) []score.Signal {
	hpHit := MatchesHoneypot(path, honeypots)
	asset := isAsset(path)

	m.mu.Lock()
	now := m.now()
	e := m.entries[key]
	if e == nil {
		e = &entry{ratioStart: now}
		m.entries[key] = e
	}
	e.lastSeen = now

	// Honeypot memory.
	hpKnown := e.flaggedUntil.After(now)
	if hpHit {
		e.flaggedUntil = now.Add(offenderTTL)
	}

	// HTML/asset ratio window.
	if now.Sub(e.ratioStart) >= ratioWindow {
		e.html, e.asset = 0, 0
		e.ratioStart = now
	}
	if asset {
		e.asset++
	} else {
		e.html++
	}
	starved := ratioStarved(e.html, e.asset)

	// Timing ring.
	e.ts[e.tsPos] = now.UnixMilli()
	e.tsPos = (e.tsPos + 1) % timingRingSize
	if e.tsN < timingRingSize {
		e.tsN++
	}
	series := make([]int64, 0, e.tsN)
	start := (e.tsPos - e.tsN + timingRingSize) % timingRingSize
	for i := 0; i < e.tsN; i++ {
		series = append(series, e.ts[(start+i)%timingRingSize])
	}
	regular := metronomic(series)

	// Lazy eviction, same pattern as ratelimit.Memory.
	m.hits++
	if m.hits%16384 == 0 {
		for k, v := range m.entries {
			if now.Sub(v.lastSeen) >= offenderTTL && !v.flaggedUntil.After(now) {
				delete(m.entries, k)
			}
		}
	}
	m.mu.Unlock()

	return signalsFrom(hpHit, hpKnown, starved, regular)
}

// ---- Redis-backed tracker ----

// Redis keeps the same per-key state in Redis (one pipeline per observation):
//
//	fp:bhv:hp:<key>    honeypot offender flag (SET EX 1h)
//	fp:bhv:html:<key>  html-ish counter       (INCR, EXPIRE 10m)
//	fp:bhv:asset:<key> asset-ish counter      (INCR, EXPIRE 10m)
//	fp:bhv:ts:<key>    timestamp ring         (LPUSH + LTRIM 16, EXPIRE 10m)
//
// Any Redis error fails open: only the stateless honeypot direct-hit signal
// survives, everything stateful degrades to neutral.
type Redis struct {
	rdb *redis.Client
	now func() time.Time
}

// NewRedis builds a Redis-backed tracker from an existing client.
func NewRedis(rdb *redis.Client) *Redis {
	return &Redis{rdb: rdb, now: time.Now}
}

// Observe implements Tracker.
func (r *Redis) Observe(ctx context.Context, key, path string, honeypots []string) []score.Signal {
	hpHit := MatchesHoneypot(path, honeypots)
	asset := isAsset(path)
	now := r.now()

	hpKey := "fp:bhv:hp:" + key
	htmlKey := "fp:bhv:html:" + key
	assetKey := "fp:bhv:asset:" + key
	tsKey := "fp:bhv:ts:" + key

	pipe := r.rdb.Pipeline()
	var hpGet *redis.StringCmd
	if hpHit {
		pipe.Set(ctx, hpKey, "1", offenderTTL)
	} else {
		hpGet = pipe.Get(ctx, hpKey)
	}
	incKey, otherKey := htmlKey, assetKey
	if asset {
		incKey, otherKey = assetKey, htmlKey
	}
	incCmd := pipe.Incr(ctx, incKey)
	pipe.Expire(ctx, incKey, ratioWindow)
	otherGet := pipe.Get(ctx, otherKey)
	pipe.LPush(ctx, tsKey, now.UnixMilli())
	pipe.LTrim(ctx, tsKey, 0, timingRingSize-1)
	pipe.Expire(ctx, tsKey, ratioWindow)
	tsRange := pipe.LRange(ctx, tsKey, 0, timingRingSize-1)

	if _, err := pipe.Exec(ctx); err != nil && err != redis.Nil {
		ratelog.Warn("behaviour", "behaviour: redis error, failing open", "err", err)
		return signalsFrom(hpHit, false, false, false)
	}

	hpKnown := !hpHit && hpGet.Err() == nil
	incN := int(incCmd.Val())
	otherN, _ := otherGet.Int()
	html, assetN := incN, otherN
	if asset {
		html, assetN = otherN, incN
	}

	// LRANGE returns newest first; reverse to chronological.
	raw := tsRange.Val()
	series := make([]int64, 0, len(raw))
	for i := len(raw) - 1; i >= 0; i-- {
		var ms int64
		for _, c := range raw[i] {
			if c < '0' || c > '9' {
				ms = -1
				break
			}
			ms = ms*10 + int64(c-'0')
		}
		if ms >= 0 {
			series = append(series, ms)
		}
	}

	return signalsFrom(hpHit, hpKnown, ratioStarved(html, assetN), metronomic(series))
}
