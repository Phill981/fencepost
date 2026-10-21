package ratelimit

import (
	"sync"
	"time"
)

// Buckets is an in-process token-bucket limiter per key with a bounded key
// set, for abuse limits on the non-hot-path endpoints (GET /v1/license per
// client IP, POST /v1/events per site). It never touches Redis: each decide
// instance enforces its own share, which is what these limits need (they
// protect this process and the control plane behind it).
//
// The key set is capped at maxKeys. When it is full, idle buckets (refilled
// to capacity) are dropped first; if that frees nothing, the oldest-touched
// half is dropped. A flood of distinct keys therefore costs bounded memory
// and can at worst give an evicted key a fresh (full) bucket.
type Buckets struct {
	rate    float64 // tokens per second
	burst   float64
	maxKeys int
	now     func() time.Time

	mu sync.Mutex
	m  map[string]*bucket
}

type bucket struct {
	tokens float64
	last   time.Time
}

// NewBuckets allows `rate` events per second per key with bursts of `burst`,
// tracking at most maxKeys keys.
func NewBuckets(rate, burst float64, maxKeys int) *Buckets {
	if maxKeys <= 0 {
		maxKeys = 10_000
	}
	return &Buckets{rate: rate, burst: burst, maxKeys: maxKeys, now: time.Now, m: map[string]*bucket{}}
}

// Allow takes n tokens from key's bucket and reports whether they were there.
// A nil *Buckets allows everything.
func (b *Buckets) Allow(key string, n float64) bool {
	if b == nil {
		return true
	}
	now := b.now()
	b.mu.Lock()
	defer b.mu.Unlock()
	bk := b.m[key]
	if bk == nil {
		if len(b.m) >= b.maxKeys {
			b.evict(now)
		}
		bk = &bucket{tokens: b.burst, last: now}
		b.m[key] = bk
	} else if dt := now.Sub(bk.last).Seconds(); dt > 0 {
		bk.tokens = min(b.burst, bk.tokens+dt*b.rate)
		bk.last = now
	}
	if bk.tokens < n {
		return false
	}
	bk.tokens -= n
	return true
}

// Len is the number of tracked keys (tests).
func (b *Buckets) Len() int {
	b.mu.Lock()
	defer b.mu.Unlock()
	return len(b.m)
}

func (b *Buckets) evict(now time.Time) {
	full := time.Duration(b.burst / b.rate * float64(time.Second))
	for k, bk := range b.m {
		if now.Sub(bk.last) >= full {
			delete(b.m, k)
		}
	}
	if len(b.m) < b.maxKeys {
		return
	}
	// Still full of active keys: drop the older half.
	var sum time.Duration
	for _, bk := range b.m {
		sum += now.Sub(bk.last)
	}
	avg := sum / time.Duration(len(b.m))
	for k, bk := range b.m {
		if now.Sub(bk.last) >= avg {
			delete(b.m, k)
		}
	}
	if len(b.m) >= b.maxKeys { // every key touched at the same instant
		for k := range b.m {
			delete(b.m, k)
			if len(b.m) < b.maxKeys/2 {
				break
			}
		}
	}
}
