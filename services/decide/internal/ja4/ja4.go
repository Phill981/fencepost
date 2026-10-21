// Package ja4 implements the layer-4b JA4 TLS-fingerprint heuristics:
// per-fingerprint counters (distinct UA strings in a 10 min window, request
// rate) plus a small embedded seed list of raw-tool TLS shapes. A single TLS
// stack rotating through many User-Agent strings is a classic evasion
// pattern; a browser UA on a Go/Python TLS shape is a contradiction. State is
// Redis-backed when REDIS_URL is set, otherwise in memory (same fallback
// pattern as internal/ratelimit); everything fails open to neutral. A
// missing/empty ja4 is always neutral.
package ja4

import (
	"context"
	"fmt"
	"hash/fnv"
	"net/netip"
	"strings"
	"sync"
	"time"

	"github.com/redis/go-redis/v9"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelog"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

const (
	// RotationThreshold: strictly more distinct UA strings than this within
	// uaWindow triggers the UA-rotation signal.
	RotationThreshold = 5
	uaWindow          = 10 * time.Minute
	maxTrackedUAs     = 64 // cap per fingerprint so one ja4 can't grow a set unbounded
)

// rawToolSeed is a deliberately small embedded SEED list of JA4 prefixes
// (the ja4_a segment) for TLS client shapes typical of raw HTTP tools.
// These are illustrative seed values, NOT an authoritative fingerprint
// database — production replaces/extends them via the table publisher, the
// same caveat as the datacenter CIDR seed in internal/score.
var rawToolSeed = []string{
	"t13d1909", // Go crypto/tls (net/http default client), TLS 1.3
	"t13d1908", // Go crypto/tls without ALPN
	"t13d1715", // Python requests / urllib3 (OpenSSL 3)
	"t13d1716", // Python httpx with h2 (OpenSSL 3)
	"t13d1613", // curl built against OpenSSL
	"t12d1409", // legacy python-urllib on TLS 1.2 (OpenSSL 1.1)
}

// MaxLen bounds an accepted fingerprint. A real JA4 is 36 characters
// ("t13d1516h2_8daaf6152771_02713d6af862"); the field comes from the
// customer's SDK, so anything longer or outside [a-z0-9_] is ignored
// entirely (Valid) rather than stored in a Redis key or a reputation lookup.
const MaxLen = 64

// Valid reports whether fp looks like a JA4 fingerprint: 1..MaxLen bytes of
// lower-case letters, digits and "_". Invalid fingerprints are neutral.
func Valid(fp string) bool {
	if fp == "" || len(fp) > MaxLen {
		return false
	}
	for i := 0; i < len(fp); i++ {
		c := fp[i]
		if !(c >= 'a' && c <= 'z' || c >= '0' && c <= '9' || c == '_') {
			return false
		}
	}
	return true
}

// RotationKey scopes the UA-rotation counter to one fingerprint from one
// source network (/24 or /48) on one site. A global per-fingerprint counter
// let any tenant's traffic (or a forged ja4 field) raise the score of every
// visitor sharing a common browser JA4 on every other site, and millions of
// real users share one Chrome JA4 with many UA strings. The fingerprint is
// hashed so keys stay short and fixed-size. "" when ip is invalid.
func RotationKey(site string, ip netip.Addr, fp string) string {
	if !ip.IsValid() {
		return ""
	}
	bits := 48
	if ip.Is4() || ip.Is4In6() {
		ip, bits = ip.Unmap(), 24
	}
	pfx, err := ip.Prefix(bits)
	if err != nil {
		return ""
	}
	h := fnv.New64a()
	h.Write([]byte(fp))
	b := make([]byte, 0, len(site)+64)
	b = append(b, site...)
	b = append(b, ':')
	b = pfx.Masked().AppendTo(b)
	b = append(b, ':')
	sum := h.Sum64()
	for shift := 60; shift >= 0; shift -= 4 {
		b = append(b, "0123456789abcdef"[sum>>uint(shift)&15])
	}
	return string(b)
}

// Stats are the per-fingerprint counters after recording one request.
type Stats struct {
	DistinctUAs int // distinct UA strings seen with this ja4 in the window
	RatePM      int // requests/min for this ja4 (sliding estimate)
}

// Tracker records one (key, ua) observation and returns the counters. The
// key is a scoped counter key (RotationKey, or h2fp.RotationKey), never a
// raw client-supplied fingerprint.
type Tracker interface {
	Observe(ctx context.Context, fp, ua string) Stats
}

// MatchesRawToolSeed reports whether fp starts with a seed raw-tool prefix.
func MatchesRawToolSeed(fp string) bool {
	for _, p := range rawToolSeed {
		if strings.HasPrefix(fp, p) {
			return true
		}
	}
	return false
}

// Signals maps a fingerprint and its counters to score signals. An empty
// fingerprint is neutral (many SDK transports cannot capture JA4).
func Signals(fp string, st Stats) []score.Signal {
	if !Valid(fp) {
		return nil
	}
	var sigs []score.Signal
	if st.DistinctUAs > RotationThreshold {
		sigs = append(sigs, score.Signal{Weight: score.WJA4Rotation, Evidence: "ja4:ua_rotation"})
	}
	if MatchesRawToolSeed(fp) {
		sigs = append(sigs, score.Signal{Weight: score.WJA4RawTool, Evidence: "ja4:raw_tool_shape"})
	}
	return sigs
}

func uaHash(ua string) uint64 {
	h := fnv.New64a()
	h.Write([]byte(ua))
	return h.Sum64()
}

// ---- In-memory tracker ----

type entry struct {
	uas      map[uint64]struct{}
	winStart time.Time
	// two-bucket sliding-window rate, same shape as ratelimit.Memory
	cur, prev int
	curStart  time.Time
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
func (m *Memory) Observe(_ context.Context, fp, ua string) Stats {
	if fp == "" {
		return Stats{}
	}
	m.mu.Lock()
	defer m.mu.Unlock()

	now := m.now()
	e := m.entries[fp]
	if e == nil {
		e = &entry{uas: map[uint64]struct{}{}, winStart: now, curStart: now.Truncate(time.Minute)}
		m.entries[fp] = e
	}
	if now.Sub(e.winStart) >= uaWindow {
		e.uas = map[uint64]struct{}{}
		e.winStart = now
	}
	if len(e.uas) < maxTrackedUAs {
		e.uas[uaHash(ua)] = struct{}{}
	}

	switch {
	case now.Sub(e.curStart) >= 2*time.Minute:
		e.prev, e.cur = 0, 0
		e.curStart = now.Truncate(time.Minute)
	case now.Sub(e.curStart) >= time.Minute:
		e.prev, e.cur = e.cur, 0
		e.curStart = e.curStart.Add(time.Minute)
	}
	e.cur++
	frac := 1 - float64(now.Sub(e.curStart))/float64(time.Minute)
	rate := e.cur + int(float64(e.prev)*frac)

	m.hits++
	if m.hits%16384 == 0 {
		for k, v := range m.entries {
			if now.Sub(v.winStart) >= uaWindow && now.Sub(v.curStart) >= 2*time.Minute {
				delete(m.entries, k)
			}
		}
	}
	return Stats{DistinctUAs: len(e.uas), RatePM: rate}
}

// ---- Redis-backed tracker ----

// Redis keeps the counters in Redis (one pipeline per observation):
//
//	fp:ja4:ua:<key>       set of UA hashes (SADD, EXPIRE 10m, SCARD)
//	fp:ja4:rl:<key>:<min> per-minute request counter (INCR, EXPIRE 2m)
//
// <key> is RotationKey(site, ip, ja4) (or the h2fp equivalent): bounded
// length, scoped to one site and source network.
//
// Any Redis error fails open to zero counters (neutral).
type Redis struct {
	rdb *redis.Client
	now func() time.Time
}

// NewRedis builds a Redis-backed tracker from an existing client.
func NewRedis(rdb *redis.Client) *Redis {
	return &Redis{rdb: rdb, now: time.Now}
}

// Observe implements Tracker.
func (r *Redis) Observe(ctx context.Context, fp, ua string) Stats {
	if fp == "" {
		return Stats{}
	}
	now := r.now()
	uaKey := "fp:ja4:ua:" + fp
	curMin := now.Unix() / 60
	curKey := fmt.Sprintf("fp:ja4:rl:%s:%d", fp, curMin)
	prevKey := fmt.Sprintf("fp:ja4:rl:%s:%d", fp, curMin-1)

	pipe := r.rdb.Pipeline()
	pipe.SAdd(ctx, uaKey, fmt.Sprintf("%016x", uaHash(ua)))
	pipe.Expire(ctx, uaKey, uaWindow)
	card := pipe.SCard(ctx, uaKey)
	incr := pipe.Incr(ctx, curKey)
	pipe.Expire(ctx, curKey, 2*time.Minute)
	prev := pipe.Get(ctx, prevKey)
	if _, err := pipe.Exec(ctx); err != nil && err != redis.Nil {
		ratelog.Warn("ja4", "ja4: redis error, failing open", "err", err)
		return Stats{}
	}
	prevN, _ := prev.Int()
	frac := 1 - float64(now.Unix()%60)/60
	return Stats{
		DistinctUAs: int(card.Val()),
		RatePM:      int(incr.Val()) + int(float64(prevN)*frac),
	}
}
