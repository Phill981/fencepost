package events

import (
	"context"
	"log/slog"
	"sync"
	"time"

	"github.com/redis/go-redis/v9"
)

// Meter keeps per-site decision counters in memory and flushes them to the
// log (and to Redis, when available) every interval.
type Meter struct {
	mu     sync.Mutex
	counts map[string]map[string]int64 // site -> verdict -> n
	rdb    *redis.Client               // optional
}

// NewMeter builds a Meter; rdb may be nil.
func NewMeter(rdb *redis.Client) *Meter {
	return &Meter{counts: map[string]map[string]int64{}, rdb: rdb}
}

// Inc counts one decision for a site.
func (m *Meter) Inc(site, verdict string) {
	m.mu.Lock()
	byVerdict := m.counts[site]
	if byVerdict == nil {
		byVerdict = map[string]int64{}
		m.counts[site] = byVerdict
	}
	byVerdict[verdict]++
	m.mu.Unlock()
}

// Flush logs and (if Redis is present) persists the counters, then resets.
func (m *Meter) Flush(ctx context.Context) {
	m.mu.Lock()
	snapshot := m.counts
	m.counts = map[string]map[string]int64{}
	m.mu.Unlock()

	if len(snapshot) == 0 {
		return
	}
	hour := time.Now().UTC().Format("2006010215")
	for site, byVerdict := range snapshot {
		var total int64
		for _, n := range byVerdict {
			total += n
		}
		slog.Info("metering", "site", site, "decisions", total, "by_verdict", byVerdict)
		if m.rdb != nil {
			key := "fp:meter:" + site + ":" + hour
			if err := m.rdb.IncrBy(ctx, key, total).Err(); err != nil {
				slog.Warn("metering: redis flush failed", "site", site, "err", err)
				continue
			}
			m.rdb.Expire(ctx, key, 48*time.Hour)
		}
	}
}

// Run flushes every interval until ctx is done (with a final flush).
func (m *Meter) Run(ctx context.Context, interval time.Duration) {
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			flushCtx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
			m.Flush(flushCtx)
			cancel()
			return
		case <-ticker.C:
			m.Flush(ctx)
		}
	}
}
