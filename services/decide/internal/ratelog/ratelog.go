// Package ratelog bounds hot-path warnings: at most one line per key per
// interval, with the number of suppressed lines since the last one. A Redis
// outage fails every decision open, and one warning per request per detector
// would bury the log (and cost more than the decision itself).
package ratelog

import (
	"log/slog"
	"sync"
	"time"
)

// Every is the default interval between two warnings with the same key.
const Every = 10 * time.Second

// Limiter rate-limits warnings per key. The zero value is not usable; use New.
type Limiter struct {
	every time.Duration
	now   func() time.Time

	mu   sync.Mutex
	keys map[string]*state
}

type state struct {
	last       time.Time
	suppressed int64 // since the last emitted line
	total      int64
}

// New builds a Limiter that emits at most one line per key per every.
func New(every time.Duration) *Limiter {
	return &Limiter{every: every, now: time.Now, keys: map[string]*state{}}
}

var std = New(Every)

// Warn logs msg at warn level through the package-wide limiter.
func Warn(key, msg string, args ...any) { std.Warn(key, msg, args...) }

// Warn logs msg with args unless key already logged within the interval; a
// suppressed call only bumps the counter. The emitted line carries
// "suppressed" (dropped since the previous line) and "total" (all calls).
func (l *Limiter) Warn(key, msg string, args ...any) {
	if suppressed, total, ok := l.allow(key); ok {
		slog.Warn(msg, append(args, "suppressed", suppressed, "total", total)...)
	}
}

func (l *Limiter) allow(key string) (suppressed, total int64, ok bool) {
	now := l.now()
	l.mu.Lock()
	defer l.mu.Unlock()
	st := l.keys[key]
	if st == nil {
		st = &state{}
		l.keys[key] = st
	}
	st.total++
	if !st.last.IsZero() && now.Sub(st.last) < l.every {
		st.suppressed++
		return 0, 0, false
	}
	suppressed = st.suppressed
	st.last, st.suppressed = now, 0
	return suppressed, st.total, true
}

// Suppressed is how many calls for key were dropped since its last line.
func (l *Limiter) Suppressed(key string) int64 {
	l.mu.Lock()
	defer l.mu.Unlock()
	if st := l.keys[key]; st != nil {
		return st.suppressed
	}
	return 0
}
