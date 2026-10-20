package redisx

import (
	"context"
	"errors"
	"log/slog"
	"net"
	"sync/atomic"
	"time"

	"github.com/redis/go-redis/v9"
)

// ErrOpen is returned without touching the network while the breaker is open.
var ErrOpen = errors.New("redis: circuit open, failing fast")

const (
	// DefaultFailures consecutive network failures, with no success for at
	// least MinOutage, open the breaker. Any success resets the count.
	DefaultFailures = 50
	// MinOutage keeps a short hiccup (a GC pause, one slow fsync) from
	// tripping it: every call in flight during a 20 ms stall fails together,
	// but the last success is still recent.
	MinOutage = 100 * time.Millisecond
	// DefaultCooldown is how long an open breaker fails fast before calls are
	// let through again; if Redis is still away it reopens after another
	// DefaultFailures failures.
	DefaultCooldown = time.Second
)

// Breaker is a go-redis hook that stops a dead or frozen Redis from costing
// every decision its full store budget. Without it, each decision waits out
// REDIS_HOT_PATH_TIMEOUT and each timed-out call closes its connection and
// dials a new one, so an outage turns into thousands of dials per second
// against the stalled server. Open, every call (dial, command, pipeline)
// returns ErrOpen immediately; the stores already fail open on any error.
type Breaker struct {
	threshold int64
	cooldown  time.Duration
	now       func() time.Time
	name      string

	failures    atomic.Int64
	lastSuccess atomic.Int64 // unix nanos
	openUntil   atomic.Int64 // unix nanos; 0 = closed
	open        atomic.Bool
	trips       atomic.Int64
}

// NewBreaker builds a breaker; non-positive values mean the defaults. name
// labels the log lines (e.g. "redis", "reputation:eu").
func NewBreaker(name string, failures int, cooldown time.Duration) *Breaker {
	if failures <= 0 {
		failures = DefaultFailures
	}
	if cooldown <= 0 {
		cooldown = DefaultCooldown
	}
	b := &Breaker{threshold: int64(failures), cooldown: cooldown, now: time.Now, name: name}
	b.lastSuccess.Store(b.now().UnixNano())
	return b
}

// Trips is how often the breaker has opened.
func (b *Breaker) Trips() int64 { return b.trips.Load() }

// Open reports whether calls currently fail fast.
func (b *Breaker) Open() bool {
	until := b.openUntil.Load()
	return until != 0 && b.now().UnixNano() < until
}

func (b *Breaker) record(err error) {
	if !isNetworkFailure(err) {
		if errors.Is(err, context.Canceled) || errors.Is(err, ErrOpen) {
			return
		}
		b.failures.Store(0)
		b.lastSuccess.Store(b.now().UnixNano())
		if b.open.CompareAndSwap(true, false) {
			b.openUntil.Store(0)
			slog.Info("redis breaker closed, Redis answers again", "client", b.name)
		}
		return
	}
	if n := b.failures.Add(1); n >= b.threshold &&
		b.now().UnixNano()-b.lastSuccess.Load() >= int64(MinOutage) {
		b.trip()
	}
}

func (b *Breaker) trip() {
	b.openUntil.Store(b.now().Add(b.cooldown).UnixNano())
	b.failures.Store(0)
	b.trips.Add(1)
	if b.open.CompareAndSwap(false, true) {
		slog.Warn("redis breaker open: Redis is not answering, failing fast", "client", b.name,
			"cooldown", b.cooldown.String())
	}
}

// isNetworkFailure: timeouts, refused or reset connections, EOF, pool
// timeouts. A context cancelled by its owner is not Redis's fault and counts
// for nothing; neither does a reply from the server, error replies included.
func isNetworkFailure(err error) bool {
	switch {
	case err == nil, errors.Is(err, redis.Nil), errors.Is(err, context.Canceled), errors.Is(err, ErrOpen),
		isServerReply(err):
		return false
	}
	return true
}

// isServerReply: Redis answered with an error reply (WRONGTYPE, NOSCRIPT…),
// so the server is alive.
func isServerReply(err error) bool {
	var re redis.Error
	return errors.As(err, &re)
}

// DialHook implements redis.Hook.
func (b *Breaker) DialHook(next redis.DialHook) redis.DialHook {
	return func(ctx context.Context, network, addr string) (net.Conn, error) {
		if b.Open() {
			return nil, ErrOpen
		}
		c, err := next(ctx, network, addr)
		if err != nil {
			b.record(err)
		}
		return c, err
	}
}

// ProcessHook implements redis.Hook.
func (b *Breaker) ProcessHook(next redis.ProcessHook) redis.ProcessHook {
	return func(ctx context.Context, cmd redis.Cmder) error {
		if b.Open() {
			cmd.SetErr(ErrOpen)
			return ErrOpen
		}
		err := next(ctx, cmd)
		b.record(err)
		return err
	}
}

// ProcessPipelineHook implements redis.Hook.
func (b *Breaker) ProcessPipelineHook(next redis.ProcessPipelineHook) redis.ProcessPipelineHook {
	return func(ctx context.Context, cmds []redis.Cmder) error {
		if b.Open() {
			for _, c := range cmds {
				c.SetErr(ErrOpen)
			}
			return ErrOpen
		}
		err := next(ctx, cmds)
		b.record(err)
		return err
	}
}
