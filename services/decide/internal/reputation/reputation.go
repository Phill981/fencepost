// Package reputation implements layer 5: read-only lookups of shared
// reputation keys that the (separate) scorer service writes to Redis.
//
// Contract (writer: scorer service; this package only reads):
//
//	fp:rep:ip:<prefix>  prefix = source /24 (IPv4) or /48 (IPv6), e.g.
//	                    fp:rep:ip:203.0.113.0/24, fp:rep:ip:2001:db8::/48
//	fp:rep:ja4:<ja4>    per TLS fingerprint
//	fp:rep:asn:<asn>    per ASN — NOT queried by this service: decide has no
//	                    ASN database (the datacenter layer is a bare CIDR seed
//	                    list without ASN numbers), so inventing one here would
//	                    be guesswork. The key stays reserved for deployments
//	                    that run the scorer with a real ASN table; the ip
//	                    prefix key covers the same ground coarsely.
//
// Values are integers 0-100 (higher = worse), TTL-managed by the scorer.
// REDIS_URL unset or key missing → skip silently. Lookups are cached
// in-process for 60 s (hits and misses) to keep Redis traffic low, and the
// layer is engaged only while the score is still in the unsure band after the
// earlier layers (cost ordering: it runs last).
package reputation

import (
	"context"
	"errors"
	"net/netip"
	"strconv"
	"sync"
	"time"

	"github.com/redis/go-redis/v9"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelog"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

const (
	// HighThreshold and MediumThreshold band the 0-100 reputation value.
	HighThreshold   = 70 // rep >= 70 → +score.WRepHigh
	MediumThreshold = 40 // 40 <= rep < 70 → +score.WRepMedium

	cacheTTL = 60 * time.Second
)

// KV is the minimal read-only key-value view this layer needs. found=false
// with a nil error means the key does not exist (a silent skip, not a fault).
type KV interface {
	Get(ctx context.Context, key string) (val string, found bool, err error)
}

// redisKV adapts a go-redis client to KV.
type redisKV struct{ rdb *redis.Client }

// NewRedisKV wraps an existing Redis client as a KV.
func NewRedisKV(rdb *redis.Client) KV { return redisKV{rdb: rdb} }

func (r redisKV) Get(ctx context.Context, key string) (string, bool, error) {
	v, err := r.rdb.Get(ctx, key).Result()
	if errors.Is(err, redis.Nil) {
		return "", false, nil
	}
	if err != nil {
		return "", false, err
	}
	return v, true, nil
}

type cached struct {
	rep     int
	found   bool
	expires time.Time
}

// Client looks up reputation values with a short in-process cache. A nil
// *Client (or nil KV) is valid and always neutral — REDIS_URL unset means
// the layer simply does not exist.
type Client struct {
	kv  KV
	now func() time.Time

	mu      sync.Mutex
	cache   map[string]cached
	lookups int
}

// New builds a Client; kv may be nil (layer disabled).
func New(kv KV) *Client {
	return &Client{kv: kv, now: time.Now, cache: map[string]cached{}}
}

// IPKey returns the shared-reputation key for a source IP: the /24 (IPv4) or
// /48 (IPv6) containing prefix. "" for an invalid address.
func IPKey(ip netip.Addr) string {
	if !ip.IsValid() {
		return ""
	}
	if ip.Is4() || ip.Is4In6() {
		p, err := ip.Unmap().Prefix(24)
		if err != nil {
			return ""
		}
		return "fp:rep:ip:" + p.Masked().String()
	}
	p, err := ip.Prefix(48)
	if err != nil {
		return ""
	}
	return "fp:rep:ip:" + p.Masked().String()
}

// Signals runs the reputation lookups for a request and maps them to score
// signals. Each dimension (ip prefix, ja4) contributes independently. Any
// error or missing key skips silently (fail open).
func (c *Client) Signals(ctx context.Context, ip netip.Addr, ja4 string) []score.Signal {
	return append(c.IPSignals(ctx, ip), c.JA4Signals(ctx, ja4)...)
}

// IPSignals is the ip-prefix half of Signals (one lookup), so a caller can
// run both halves concurrently.
func (c *Client) IPSignals(ctx context.Context, ip netip.Addr) []score.Signal {
	if c == nil || c.kv == nil {
		return nil
	}
	if key := IPKey(ip); key != "" {
		if s, ok := c.signal(ctx, key, "ip"); ok {
			return []score.Signal{s}
		}
	}
	return nil
}

// JA4Signals is the ja4 half of Signals (one lookup).
func (c *Client) JA4Signals(ctx context.Context, ja4 string) []score.Signal {
	if c == nil || c.kv == nil || ja4 == "" {
		return nil
	}
	if s, ok := c.signal(ctx, "fp:rep:ja4:"+ja4, "ja4"); ok {
		return []score.Signal{s}
	}
	return nil
}

func (c *Client) signal(ctx context.Context, key, kind string) (score.Signal, bool) {
	rep, ok := c.lookup(ctx, key)
	switch {
	case !ok:
		return score.Signal{}, false
	case rep >= HighThreshold:
		return score.Signal{Weight: score.WRepHigh, Evidence: "rep:" + kind + ":high"}, true
	case rep >= MediumThreshold:
		return score.Signal{Weight: score.WRepMedium, Evidence: "rep:" + kind + ":medium"}, true
	default:
		return score.Signal{}, false
	}
}

// lookup returns the reputation for a key, consulting the 60 s cache first.
// Misses and malformed values are cached as "not found" too, so a storm of
// unknown IPs costs at most one Redis GET per key per minute.
func (c *Client) lookup(ctx context.Context, key string) (int, bool) {
	now := c.now()
	c.mu.Lock()
	if e, ok := c.cache[key]; ok && now.Before(e.expires) {
		c.mu.Unlock()
		return e.rep, e.found
	}
	c.mu.Unlock()

	rep, found := 0, false
	val, ok, err := c.kv.Get(ctx, key)
	if err != nil {
		ratelog.Warn("reputation", "reputation: lookup failed, failing open", "err", err)
	} else if ok {
		if n, perr := strconv.Atoi(val); perr == nil && n >= 0 && n <= 100 {
			rep, found = n, true
		}
	}
	// err != nil → fail open as "not found"; the negative cache also rate
	// limits retries against a struggling Redis.

	c.mu.Lock()
	c.cache[key] = cached{rep: rep, found: found, expires: now.Add(cacheTTL)}
	c.lookups++
	if c.lookups%4096 == 0 {
		for k, e := range c.cache {
			if !now.Before(e.expires) {
				delete(c.cache, k)
			}
		}
	}
	c.mu.Unlock()
	return rep, found
}
