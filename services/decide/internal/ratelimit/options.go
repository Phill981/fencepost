package ratelimit

import (
	"time"

	"github.com/redis/go-redis/v9"
)

// HotPathOptions sets the client timeouts decide needs on the request path,
// where go-redis's defaults (3 s reads, a 4 s pool wait, 3 retries) would
// stall every decision through a paused or partitioned Redis. The per-decision
// deadline (REDIS_HOT_PATH_TIMEOUT) is what bounds a request; it only reaches
// the socket with ContextTimeoutEnabled. The socket timeouts below are the
// ceiling for calls without a deadline (boot ping, metering flush). Values set
// in the URL (?dial_timeout=, read_timeout, write_timeout, pool_timeout,
// max_retries) win. Shared by cmd/decide and cmd/loadtest so the load test
// measures the production client.
func HotPathOptions(o *redis.Options) *redis.Options {
	o.ContextTimeoutEnabled = true
	if o.DialTimeout == 0 {
		o.DialTimeout = time.Second
	}
	if o.ReadTimeout == 0 {
		o.ReadTimeout = 200 * time.Millisecond
	}
	if o.WriteTimeout == 0 {
		o.WriteTimeout = 200 * time.Millisecond
	}
	if o.PoolTimeout == 0 {
		o.PoolTimeout = 100 * time.Millisecond
	}
	if o.MaxRetries == 0 {
		o.MaxRetries = 1
	}
	return o
}
