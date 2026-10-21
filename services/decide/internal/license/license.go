// Package license issues and validates the 24 h HS256 license JWTs handed
// out by GET /v1/license, and validates secret keys (fp_live_/fp_test_)
// against the control plane's entitlements endpoint (cached 60 s).
//
// The license also carries the site's data region ("eu" or "us"): the
// control plane is the source of truth (Site.data_region, returned by the
// entitlements endpoint), decide signs it into the JWT, and every event batch
// is routed to the analytics store of that region (internal/events). Tokens
// minted before regions existed have no claim and mean DefaultRegion, which
// is where all data was stored before region routing.
package license

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"strings"
	"sync"
	"time"

	"github.com/golang-jwt/jwt/v5"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
)

// Claims carried by the license JWT.
type Claims struct {
	Site   string `json:"site"`
	Plan   string `json:"plan"`
	Quota  int64  `json:"quota"`
	Tables string `json:"tables"`
	// Region is the site's data region; empty (pre-region tokens) means
	// DefaultRegion. Read it through DataRegion, never directly.
	Region string `json:"region,omitempty"`
	// KeyHash is the SHA-256 hex of the secret key the token was issued for
	// (KeyHash). It lets decide re-check the key in the background and
	// refuse the token once the key is revoked or the site suspended
	// (Revocations). Empty on tokens minted before the claim existed.
	KeyHash string `json:"kh,omitempty"`
	// Domains are the site's registered domains (control plane
	// Site.domains, normalised). Web Bot Auth signatures must cover an
	// @authority on one of them (internal/wba); empty = none registered.
	Domains []string `json:"domains,omitempty"`
	jwt.RegisteredClaims
}

// DefaultRegion is the data region of every site that does not opt into
// another one, and the meaning of a missing region claim.
const DefaultRegion = "eu"

// Regions are the data regions the platform knows. A region outside this
// list is still routed by name (and, having no sink, dropped).
var Regions = []string{"eu", "us"}

// NormalizeRegion canonicalises a region name: trimmed, lower-case, and
// DefaultRegion when empty.
func NormalizeRegion(r string) string {
	r = strings.ToLower(strings.TrimSpace(r))
	if r == "" {
		return DefaultRegion
	}
	return r
}

// DataRegion is the normalised region of the licensed site.
func (c *Claims) DataRegion() string {
	if c == nil {
		return DefaultRegion
	}
	return NormalizeRegion(c.Region)
}

// TTL of issued license tokens.
const TTL = 24 * time.Hour

// PlanQuota maps a plan to its included requests (decisions) per month.
// Mirrors apps/control services/plans.py PLANS; informational in the license
// claims (the control plane bills overage, nothing here cuts traffic off).
func PlanQuota(plan string) int64 {
	switch plan {
	case "free":
		return 50_000
	case "starter":
		return 500_000
	case "growth":
		return 5_000_000
	case "agency", "scale": // "scale" is the pre-2026-10 name of agency
		return 15_000_000
	default:
		return 1_000_000
	}
}

// Issue signs a license JWT for a site in DefaultRegion.
func Issue(secret []byte, site, plan, tablesVersion string, now time.Time) (string, error) {
	return IssueRegion(secret, site, plan, DefaultRegion, tablesVersion, now)
}

// IssueRegion signs a license JWT for a site stored in the given data region.
func IssueRegion(secret []byte, site, plan, region, tablesVersion string, now time.Time) (string, error) {
	c := Claims{
		Site:   site,
		Plan:   plan,
		Quota:  PlanQuota(plan),
		Tables: tablesVersion,
		Region: NormalizeRegion(region),
		RegisteredClaims: jwt.RegisteredClaims{
			Issuer:    "fencepost-decide",
			Subject:   site,
			IssuedAt:  jwt.NewNumericDate(now),
			ExpiresAt: jwt.NewNumericDate(now.Add(TTL)),
		},
	}
	return jwt.NewWithClaims(jwt.SigningMethodHS256, c).SignedString(secret)
}

// IssueEntitlement signs a license JWT for an entitlement: its site, plan,
// region and registered domains, plus the hash of the key it was issued for.
func IssueEntitlement(secret []byte, ent *Entitlement, keyHash, tablesVersion string, now time.Time) (string, error) {
	c := Claims{
		Site:    ent.SiteID,
		Plan:    ent.Plan,
		Quota:   PlanQuota(ent.Plan),
		Tables:  tablesVersion,
		Region:  NormalizeRegion(ent.Region),
		KeyHash: keyHash,
		Domains: NormalizeDomains(ent.Domains),
		RegisteredClaims: jwt.RegisteredClaims{
			Issuer:    "fencepost-decide",
			Subject:   ent.SiteID,
			IssuedAt:  jwt.NewNumericDate(now),
			ExpiresAt: jwt.NewNumericDate(now.Add(TTL)),
		},
	}
	return jwt.NewWithClaims(jwt.SigningMethodHS256, c).SignedString(secret)
}

// MaxDomains bounds the registered domains carried in a license.
const MaxDomains = 50

// NormalizeDomains reduces registered domains to bare lower-case hosts
// (scheme, port, path and a trailing dot removed; a leading "*." kept as a
// wildcard marker), dropping anything that is not a plausible host name.
func NormalizeDomains(in []string) []string {
	var out []string
	seen := map[string]bool{}
	for _, d := range in {
		d = strings.ToLower(strings.TrimSpace(d))
		if i := strings.Index(d, "://"); i >= 0 {
			d = d[i+3:]
		}
		if i := strings.IndexAny(d, "/?#"); i >= 0 {
			d = d[:i]
		}
		if i := strings.LastIndexByte(d, ':'); i >= 0 && !strings.Contains(d, "]") {
			d = d[:i]
		}
		d = strings.TrimSuffix(d, ".")
		host := strings.TrimPrefix(d, "*.")
		if host == "" || len(host) > 253 || !strings.Contains(host, ".") && host != "localhost" {
			continue
		}
		ok := true
		for i := 0; i < len(host); i++ {
			c := host[i]
			if !(c >= 'a' && c <= 'z' || c >= '0' && c <= '9' || c == '-' || c == '.') {
				ok = false
				break
			}
		}
		if !ok || seen[d] {
			continue
		}
		seen[d] = true
		out = append(out, d)
		if len(out) == MaxDomains {
			break
		}
	}
	return out
}

// Validate parses and verifies a license JWT (HS256 only).
func Validate(secret []byte, token string) (*Claims, error) {
	var c Claims
	_, err := jwt.ParseWithClaims(token, &c, func(t *jwt.Token) (any, error) {
		if t.Method != jwt.SigningMethodHS256 {
			return nil, fmt.Errorf("unexpected signing method %v", t.Method.Alg())
		}
		return secret, nil
	}, jwt.WithValidMethods([]string{"HS256"}), jwt.WithExpirationRequired())
	if err != nil {
		return nil, err
	}
	if c.Site == "" {
		return nil, errors.New("license: token missing site claim")
	}
	return &c, nil
}

// Entitlement is the control plane's answer for a secret key.
type Entitlement struct {
	SiteID string `json:"site_id"`
	Plan   string `json:"plan"`
	Status string `json:"status"`
	// Region is the site's data region (Site.data_region). A control plane
	// that predates regions omits it, which means DefaultRegion.
	Region string `json:"region"`
	// Domains are the site's registered domains (Site.domains).
	Domains []string `json:"domains,omitempty"`
}

var (
	// ErrInvalidKey: the key is malformed or unknown → 401.
	ErrInvalidKey = errors.New("license: invalid key")
	// ErrSuspended: the key exists but is not entitled (404/402 upstream) → 402.
	ErrSuspended = errors.New("license: key suspended")
	// ErrUpstream: control plane unavailable → 503.
	ErrUpstream = errors.New("license: entitlements unavailable")
)

// MaxKeyLen bounds a secret key. Real keys are "fp_live_"/"fp_test_" plus 32
// characters (apps/control services/security.py); anything longer, or with
// other characters, is rejected before it costs a cache slot or a control
// plane call.
const MaxKeyLen = 64

// WellFormedKey reports whether key has the shape of a secret key:
// fp_live_ or fp_test_, then 1+ characters of [A-Za-z0-9_], at most
// MaxKeyLen bytes in total.
func WellFormedKey(key string) bool {
	if len(key) > MaxKeyLen {
		return false
	}
	rest, ok := strings.CutPrefix(key, "fp_live_")
	if !ok {
		if rest, ok = strings.CutPrefix(key, "fp_test_"); !ok {
			return false
		}
	}
	if rest == "" {
		return false
	}
	for i := 0; i < len(rest); i++ {
		c := rest[i]
		if !(c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' || c == '_') {
			return false
		}
	}
	return true
}

// KeyHash is the SHA-256 hex of a secret key: the control plane stores keys
// under this hash (ApiKey.hash), the entitlement cache is keyed by it and the
// license JWT carries it (claim "kh") so a revoked key's tokens can be found.
func KeyHash(key string) string {
	sum := sha256.Sum256([]byte(key))
	return hex.EncodeToString(sum[:])
}

// ErrRateLimited: too many entitlement lookups that missed the cache → 429.
var ErrRateLimited = errors.New("license: too many key lookups")

// Cache bounds and the control-plane budget of KeyValidator.
const (
	DefaultCacheSize = 10_000
	// Cache misses (unknown keys) may reach the control plane at most this
	// often per decide instance; beyond it Validate answers ErrRateLimited.
	// Cached keys (every SDK refresh of a real key) never count.
	upstreamPerSec = 20
	upstreamBurst  = 50
)

// KeyValidator validates secret keys, caching entitlements for 60 s.
// With no CONTROL_URL it accepts the dev keys fp_test_dev / fp_live_dev.
//
// Abuse bounds (GET /v1/license is unauthenticated): malformed keys never
// leave the process; the cache is a fixed-size LRU keyed by the key's
// SHA-256 (DefaultCacheSize entries, expired entries replaced first);
// concurrent lookups of one key share one control-plane call; and cache
// misses have a global per-instance budget.
type KeyValidator struct {
	controlURL    string
	internalToken string
	ttl           time.Duration
	client        *http.Client
	now           func() time.Time

	mu       sync.Mutex
	cache    *lru
	inflight map[[32]byte]*flight
	upstream *ratelimit.Buckets
}

type keyEntry struct {
	ent     *Entitlement
	err     error
	expires time.Time
}

type flight struct {
	done chan struct{}
	ent  *Entitlement
	err  error
}

// NewKeyValidator builds a KeyValidator. Empty controlURL enables dev keys.
func NewKeyValidator(controlURL, internalToken string) *KeyValidator {
	return &KeyValidator{
		controlURL:    strings.TrimRight(controlURL, "/"),
		internalToken: internalToken,
		ttl:           60 * time.Second,
		client:        &http.Client{Timeout: 5 * time.Second},
		now:           time.Now,
		cache:         newLRU(DefaultCacheSize),
		inflight:      map[[32]byte]*flight{},
		upstream:      ratelimit.NewBuckets(upstreamPerSec, upstreamBurst, 1),
	}
}

// KnownGood reports whether key has a live positive cache entry (so serving
// it costs no control-plane call). Used to exempt real SDK refreshes from the
// per-IP limit on /v1/license.
func (v *KeyValidator) KnownGood(key string) bool {
	if v == nil || v.controlURL == "" || !WellFormedKey(key) {
		return false
	}
	h := sha256.Sum256([]byte(key))
	v.mu.Lock()
	defer v.mu.Unlock()
	e, ok := v.cache.get(h)
	return ok && e.err == nil && v.now().Before(e.expires)
}

// Remote reports whether keys are checked against a control plane (false in
// dev mode, where only the fixed dev keys exist and nothing is cached).
func (v *KeyValidator) Remote() bool { return v != nil && v.controlURL != "" }

// CacheLen is the number of cached entitlements (tests, metrics).
func (v *KeyValidator) CacheLen() int {
	v.mu.Lock()
	defer v.mu.Unlock()
	return v.cache.len()
}

// Validate resolves a secret key to an entitlement.
func (v *KeyValidator) Validate(ctx context.Context, key string) (*Entitlement, error) {
	if !WellFormedKey(key) {
		return nil, ErrInvalidKey
	}

	if v.controlURL == "" {
		// Dev mode: fixed keys only.
		if key == "fp_test_dev" || key == "fp_live_dev" {
			return &Entitlement{SiteID: "site_dev", Plan: "growth", Status: "active", Region: DefaultRegion}, nil
		}
		return nil, ErrInvalidKey
	}

	h := sha256.Sum256([]byte(key))
	v.mu.Lock()
	if e, ok := v.cache.get(h); ok && v.now().Before(e.expires) {
		v.mu.Unlock()
		return e.ent, e.err
	}
	if f := v.inflight[h]; f != nil {
		v.mu.Unlock()
		select {
		case <-f.done:
			return f.ent, f.err
		case <-ctx.Done():
			return nil, fmt.Errorf("%w: %v", ErrUpstream, ctx.Err())
		}
	}
	if !v.upstream.Allow("", 1) {
		v.mu.Unlock()
		return nil, ErrRateLimited
	}
	f := &flight{done: make(chan struct{})}
	v.inflight[h] = f
	v.mu.Unlock()

	// The shared call must not die with the first caller's request.
	fctx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 5*time.Second)
	f.ent, f.err = v.fetch(fctx, key)
	cancel()

	v.mu.Lock()
	delete(v.inflight, h)
	// Cache both positive and negative (suspended/invalid) answers, but not
	// transient upstream failures.
	if !errors.Is(f.err, ErrUpstream) {
		v.cache.put(h, keyEntry{ent: f.ent, err: f.err, expires: v.now().Add(v.ttl)}, v.now())
	}
	v.mu.Unlock()
	close(f.done)
	return f.ent, f.err
}

func (v *KeyValidator) fetch(ctx context.Context, key string) (*Entitlement, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, v.controlURL+"/internal/v1/entitlements", nil)
	if err != nil {
		return nil, fmt.Errorf("%w: %v", ErrUpstream, err)
	}
	req.Header.Set("X-Internal-Token", v.internalToken)
	// A header, not a query parameter: URLs end up in access and proxy logs.
	req.Header.Set("X-Fencepost-Key", key)
	resp, err := v.client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("%w: %v", ErrUpstream, err)
	}
	defer resp.Body.Close()
	switch resp.StatusCode {
	case http.StatusOK:
		var ent Entitlement
		if err := json.NewDecoder(resp.Body).Decode(&ent); err != nil {
			return nil, fmt.Errorf("%w: bad body: %v", ErrUpstream, err)
		}
		if ent.Status != "active" {
			return nil, ErrSuspended
		}
		ent.Region = NormalizeRegion(ent.Region)
		return &ent, nil
	case http.StatusNotFound, http.StatusPaymentRequired:
		return nil, ErrSuspended
	case http.StatusUnauthorized, http.StatusForbidden:
		return nil, fmt.Errorf("%w: internal token rejected", ErrUpstream)
	default:
		return nil, fmt.Errorf("%w: status %d", ErrUpstream, resp.StatusCode)
	}
}
