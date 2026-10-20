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
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"strings"
	"sync"
	"time"

	"github.com/golang-jwt/jwt/v5"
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
}

var (
	// ErrInvalidKey: the key is malformed or unknown → 401.
	ErrInvalidKey = errors.New("license: invalid key")
	// ErrSuspended: the key exists but is not entitled (404/402 upstream) → 402.
	ErrSuspended = errors.New("license: key suspended")
	// ErrUpstream: control plane unavailable → 503.
	ErrUpstream = errors.New("license: entitlements unavailable")
)

// KeyValidator validates secret keys, caching entitlements for 60 s.
// With no CONTROL_URL it accepts the dev keys fp_test_dev / fp_live_dev.
type KeyValidator struct {
	controlURL    string
	internalToken string
	ttl           time.Duration
	client        *http.Client

	mu    sync.Mutex
	cache map[string]keyEntry
}

type keyEntry struct {
	ent     *Entitlement
	err     error
	expires time.Time
}

// NewKeyValidator builds a KeyValidator. Empty controlURL enables dev keys.
func NewKeyValidator(controlURL, internalToken string) *KeyValidator {
	return &KeyValidator{
		controlURL:    strings.TrimRight(controlURL, "/"),
		internalToken: internalToken,
		ttl:           60 * time.Second,
		client:        &http.Client{Timeout: 5 * time.Second},
		cache:         map[string]keyEntry{},
	}
}

// Validate resolves a secret key to an entitlement.
func (v *KeyValidator) Validate(ctx context.Context, key string) (*Entitlement, error) {
	if !strings.HasPrefix(key, "fp_live_") && !strings.HasPrefix(key, "fp_test_") {
		return nil, ErrInvalidKey
	}

	if v.controlURL == "" {
		// Dev mode: fixed keys only.
		if key == "fp_test_dev" || key == "fp_live_dev" {
			return &Entitlement{SiteID: "site_dev", Plan: "growth", Status: "active", Region: DefaultRegion}, nil
		}
		return nil, ErrInvalidKey
	}

	v.mu.Lock()
	if e, ok := v.cache[key]; ok && time.Now().Before(e.expires) {
		v.mu.Unlock()
		return e.ent, e.err
	}
	v.mu.Unlock()

	ent, err := v.fetch(ctx, key)
	// Cache both positive and negative (suspended/invalid) answers, but not
	// transient upstream failures.
	if !errors.Is(err, ErrUpstream) {
		v.mu.Lock()
		v.cache[key] = keyEntry{ent: ent, err: err, expires: time.Now().Add(v.ttl)}
		v.mu.Unlock()
	}
	return ent, err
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
