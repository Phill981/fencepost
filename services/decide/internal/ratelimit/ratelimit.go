// Package ratelimit provides the per-IP request-rate counter used by the
// behaviour layer. Redis-backed when REDIS_URL is set, otherwise an
// in-memory sliding window. Counting always fails open (returns 0 on error).
package ratelimit

import (
	"context"
	"fmt"
	"sync"
	"time"

	"github.com/redis/go-redis/v9"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelog"
)

// Counter reports the approximate requests/min for a key, counting this hit.
type Counter interface {
	Hit(ctx context.Context, key string) int
}

// ---- In-memory sliding window ----

type window struct {
	cur, prev int
	curStart  time.Time
}

// Memory is an in-memory two-bucket sliding-window counter.
type Memory struct {
	mu   sync.Mutex
	win  map[string]*window
	now  func() time.Time
	hits int
}

// NewMemory builds an in-memory counter.
func NewMemory() *Memory {
	return &Memory{win: map[string]*window{}, now: time.Now}
}

const minute = time.Minute

// Hit counts one request and returns the estimated rate/min for the key.
func (m *Memory) Hit(_ context.Context, key string) int {
	m.mu.Lock()
	defer m.mu.Unlock()

	now := m.now()
	w := m.win[key]
	if w == nil {
		w = &window{curStart: now.Truncate(minute)}
		m.win[key] = w
	}
	switch {
	case now.Sub(w.curStart) >= 2*minute:
		w.prev, w.cur = 0, 0
		w.curStart = now.Truncate(minute)
	case now.Sub(w.curStart) >= minute:
		w.prev, w.cur = w.cur, 0
		w.curStart = w.curStart.Add(minute)
	}
	w.cur++

	// Classic sliding-window estimate: previous bucket weighted by overlap.
	frac := 1 - float64(now.Sub(w.curStart))/float64(minute)
	est := w.cur + int(float64(w.prev)*frac)

	// Lazy eviction so the map cannot grow without bound.
	m.hits++
	if m.hits%16384 == 0 {
		for k, v := range m.win {
			if now.Sub(v.curStart) >= 2*minute {
				delete(m.win, k)
			}
		}
	}
	return est
}

// ---- Redis-backed ----

// Redis counts in per-minute Redis keys (INCR + EXPIRE), combining the
// current and previous minute as a sliding-window estimate.
type Redis struct {
	rdb *redis.Client
	now func() time.Time
}

// NewRedis builds a Redis-backed counter from an existing client.
func NewRedis(rdb *redis.Client) *Redis {
	return &Redis{rdb: rdb, now: time.Now}
}

// Hit counts one request; on any Redis error it returns 0 (fail open).
func (r *Redis) Hit(ctx context.Context, key string) int {
	now := r.now()
	curMin := now.Unix() / 60
	curKey := fmt.Sprintf("fp:rl:%s:%d", key, curMin)
	prevKey := fmt.Sprintf("fp:rl:%s:%d", key, curMin-1)

	pipe := r.rdb.Pipeline()
	incr := pipe.Incr(ctx, curKey)
	pipe.Expire(ctx, curKey, 2*minute)
	prev := pipe.Get(ctx, prevKey)
	if _, err := pipe.Exec(ctx); err != nil && err != redis.Nil {
		ratelog.Warn("ratelimit", "ratelimit: redis error, failing open", "err", err)
		return 0
	}
	cur := int(incr.Val())
	prevN, _ := prev.Int()
	frac := 1 - float64(now.Unix()%60)/60
	return cur + int(float64(prevN)*frac)
}
