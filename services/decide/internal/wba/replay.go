package wba

import (
	"context"
	"sync"
	"time"

	"github.com/redis/go-redis/v9"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelog"
)

// ReplayGuard records one-time signature nonces. FirstUse reports whether key
// had not been seen within ttl (and records it). Implementations fail open:
// a store error counts as a first use, so an outage can never turn verified
// crawlers into impersonators.
type ReplayGuard interface {
	FirstUse(ctx context.Context, key string, ttl time.Duration) bool
}

// maxReplayTTL bounds how long a nonce is remembered (the longest validity
// a signature can have, plus clock skew).
const maxReplayTTL = MaxValidity + MaxSkew

func clampTTL(ttl time.Duration) time.Duration {
	if ttl <= 0 {
		return time.Second
	}
	return min(ttl, maxReplayTTL)
}

// MemoryReplay is a per-process ReplayGuard with a bounded entry count.
type MemoryReplay struct {
	mu   sync.Mutex
	seen map[string]time.Time // key → forget after
	now  func() time.Time
	max  int
}

// NewMemoryReplay builds a MemoryReplay holding at most 100 000 nonces.
func NewMemoryReplay() *MemoryReplay {
	return &MemoryReplay{seen: map[string]time.Time{}, now: time.Now, max: 100_000}
}

// FirstUse implements ReplayGuard.
func (m *MemoryReplay) FirstUse(_ context.Context, key string, ttl time.Duration) bool {
	now := m.now()
	m.mu.Lock()
	defer m.mu.Unlock()
	if until, ok := m.seen[key]; ok && now.Before(until) {
		return false
	}
	if len(m.seen) >= m.max {
		for k, until := range m.seen {
			if !now.Before(until) {
				delete(m.seen, k)
			}
		}
		if len(m.seen) >= m.max {
			// Every entry is live: a flood of signed requests. Forgetting
			// some only reopens their replay window; never block.
			n := 0
			for k := range m.seen {
				delete(m.seen, k)
				if n++; n >= m.max/10 {
					break
				}
			}
		}
	}
	m.seen[key] = now.Add(clampTTL(ttl))
	return true
}

// RedisReplay shares the nonce set across decide instances:
// fp:wba:nonce:<sha256(keyid|nonce), 128 bits hex> SET NX with the signature's remaining
// validity as TTL.
type RedisReplay struct{ rdb *redis.Client }

// NewRedisReplay builds a RedisReplay over an existing (hot-path) client.
func NewRedisReplay(rdb *redis.Client) *RedisReplay { return &RedisReplay{rdb: rdb} }

// FirstUse implements ReplayGuard.
func (r *RedisReplay) FirstUse(ctx context.Context, key string, ttl time.Duration) bool {
	ok, err := r.rdb.SetNX(ctx, "fp:wba:nonce:"+key, 1, clampTTL(ttl)).Result()
	if err != nil {
		ratelog.Warn("wba:replay", "wba: replay cache unavailable, accepting nonce", "err", err)
		return true
	}
	return ok
}
