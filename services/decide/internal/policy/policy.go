// Package policy evaluates per-site policies: default action matrix, route
// overrides (trailing /* wildcard), allowlists and monitor/enforce modes.
// Policies are synced from the control plane and cached 60 s; the hot path
// only ever reads from the in-memory cache (misses refresh asynchronously
// and serve the embedded default meanwhile — fail-open, never blocking).
package policy

import (
	"context"
	"encoding/json"
	"fmt"
	"log/slog"
	"net/http"
	"net/netip"
	"net/url"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// Policy is the per-site policy document (control-plane schema).
type Policy struct {
	Site           string            `json:"site"`
	Version        int               `json:"version"`
	DefaultMode    string            `json:"default_mode"` // monitor | enforce
	DefaultActions map[string]string `json:"default_actions"`
	// FamilyActions are per-family overrides keyed by the decided family id
	// (e.g. "openai:gptbot"). They beat route rules and defaults; only the
	// allowlist ranks higher. "spoofed:*" families never match an override.
	FamilyActions map[string]string `json:"family_actions,omitempty"`
	// Honeypots are paths no legitimate visitor requests; hitting one is
	// strong automation evidence. Optional — the control plane does not send
	// the key yet, and nil means the embedded default list.
	Honeypots []string `json:"honeypots,omitempty"`
	// Challenge is the opt-in client proof-of-work. Absent (the default)
	// means no visitor is ever challenged.
	Challenge *ChallengeConfig `json:"challenge,omitempty"`
	Routes    []Route          `json:"routes"`
	Allowlist []AllowEntry     `json:"allowlist"`
	// Charge configures pay-per-crawl (beta): prices for the "charge" action
	// and what unverified traffic gets instead. Absent = no pricing; a
	// "charge" action without a resolvable price falls back (see charge.go).
	Charge *ChargeConfig `json:"charge,omitempty"`
	// CaseSensitivePaths switches path rules (routes, charge and challenge
	// routes, honeypots) to case-sensitive matching. Absent/false — the
	// default — matches case-insensitively, so "/BLOG/x" cannot dodge a
	// "/blog/*" rule on a server whose router ignores case. Paths are always
	// normalised first (NormalizePath).
	CaseSensitivePaths bool `json:"case_sensitive_paths,omitempty"`
}

// ChallengeConfig configures the client challenge for a site.
type ChallengeConfig struct {
	Enabled    bool     `json:"enabled"`
	Difficulty int      `json:"difficulty,omitempty"` // leading zero bits; 0 = default
	Routes     []string `json:"routes,omitempty"`     // empty = every route
}

// ChallengeFor reports whether path (normalised, see NormalizePath) should
// be challenged, and how hard.
func (p *Policy) ChallengeFor(path string) (bool, int) {
	if p == nil || p.Challenge == nil || !p.Challenge.Enabled {
		return false, 0
	}
	if len(p.Challenge.Routes) == 0 {
		return true, p.Challenge.Difficulty
	}
	for _, pattern := range p.Challenge.Routes {
		if p.MatchPath(pattern, path) {
			return true, p.Challenge.Difficulty
		}
	}
	return false, 0
}

// Route is a per-route override. Pattern supports a trailing /* wildcard.
type Route struct {
	Pattern string            `json:"pattern"`
	Mode    string            `json:"mode"` // "" inherits default_mode
	Actions map[string]string `json:"actions"`
	// Prices are per-group pay-per-crawl prices (USD per request) for groups
	// this route charges. They beat the site-level charge prices.
	Prices map[string]float64 `json:"prices,omitempty"`
}

// AllowEntry always allows matching requests. kind: ua | ip (value may be a
// CIDR) | asn | agent_key (asn/agent_key unused in v1 scoring input).
type AllowEntry struct {
	Kind  string `json:"kind"`
	Value string `json:"value"`
}

// Decision is the policy outcome for one request.
type Decision struct {
	Action string // allow | limit | cache | tarpit | block | charge
	Mode   string // monitor | enforce
	Rule   string // which rule fired, e.g. "route:/blog/*:ai_training"

	// Pay-per-crawl, set only when Action is "charge": the resolved price in
	// micro-USD (always > 0 — an unpriced charge is resolved to Fallback
	// before it leaves Decide) and the non-charge action for requests that
	// cannot be billed (unverified identity).
	PriceMicros int64
	Fallback    string
}

// builtinDefaults is the fallback action matrix when a policy omits a group.
var builtinDefaults = map[string]string{
	"search_engine":         "allow",
	"ai_training":           "block",
	"ai_search":             "limit",
	"ai_agent":              "allow",
	"unverified_automation": "limit",
	"unknown":               "allow",
}

// Default returns the embedded default policy for a site (used when the
// control plane is unreachable or CONTROL_URL is unset). It mirrors the
// build-plan example: monitor by default, /blog/* enforced against training.
func Default(site string) *Policy {
	return &Policy{
		Site:        site,
		Version:     0,
		DefaultMode: "monitor",
		DefaultActions: map[string]string{
			"search_engine":         "allow",
			"ai_training":           "block",
			"ai_search":             "limit",
			"ai_agent":              "allow",
			"unverified_automation": "limit",
			"unknown":               "allow",
		},
		Routes: []Route{
			{Pattern: "/blog/*", Mode: "enforce", Actions: map[string]string{"ai_training": "block"}},
		},
	}
}

// MatchPattern reports whether path matches pattern, case-sensitively. A
// trailing "/*" matches the prefix and anything below it; otherwise the
// match is exact up to one trailing slash ("/pricing" covers "/pricing/").
// Request paths go through Policy.MatchPath instead, which
// applies the site's case rule.
func MatchPattern(pattern, path string) bool {
	if prefix, ok := strings.CutSuffix(pattern, "/*"); ok {
		return path == prefix || strings.HasPrefix(path, prefix+"/")
	}
	return path == pattern || trimSlash(path) == trimSlash(pattern)
}

// Allowlisted reports whether the request matches an allowlist entry.
func (p *Policy) Allowlisted(ua string, ip netip.Addr) (string, bool) {
	for _, e := range p.Allowlist {
		switch e.Kind {
		case "ua":
			if e.Value != "" && strings.Contains(strings.ToLower(ua), strings.ToLower(e.Value)) {
				return "allowlist:ua", true
			}
		case "ip":
			if !ip.IsValid() {
				continue
			}
			if pfx, err := netip.ParsePrefix(e.Value); err == nil {
				if pfx.Contains(ip) {
					return "allowlist:ip", true
				}
			} else if a, err := netip.ParseAddr(e.Value); err == nil && a == ip {
				return "allowlist:ip", true
			}
		}
	}
	return "", false
}

// familyOverride returns the per-family override action for a decided family
// id, if one applies. Matching is case-insensitive on the exact family id;
// "spoofed:*" families never match (an impersonator must not inherit the real
// bot's override), and empty/unknown families carry no override.
func (p *Policy) familyOverride(family string) (string, bool) {
	if len(p.FamilyActions) == 0 {
		return "", false
	}
	key := strings.ToLower(strings.TrimSpace(family))
	if key == "" || key == "unknown" || strings.HasPrefix(key, "spoofed:") {
		return "", false
	}
	for fam, action := range p.FamilyActions {
		if strings.ToLower(fam) == key && action != "" {
			return action, true
		}
	}
	return "", false
}

// Decide resolves the action and mode for a path (normalised, see
// NormalizePath), family group and decided
// family id. Precedence: allowlist (checked by the caller before Decide) >
// family_actions override > route-rule group action > default group action.
// The first matching route wins: its mode (if set) applies, and its action
// for the group (if set) overrides the site default.
func (p *Policy) Decide(path, group, family string) Decision {
	d := Decision{
		Action: p.DefaultActions[group],
		Mode:   p.DefaultMode,
		Rule:   "default:" + group,
	}
	if d.Action == "" {
		d.Action = builtinDefaults[group]
	}
	if d.Action == "" {
		d.Action = "allow"
	}
	if d.Mode == "" {
		d.Mode = "monitor"
	}
	var matched *Route
	for i := range p.Routes {
		r := &p.Routes[i]
		if !p.MatchPath(r.Pattern, path) {
			continue
		}
		matched = r
		if r.Mode != "" {
			d.Mode = r.Mode
		}
		if a, ok := r.Actions[group]; ok && a != "" {
			d.Action = a
			d.Rule = "route:" + r.Pattern + ":" + group
		}
		break
	}
	if action, ok := p.familyOverride(family); ok {
		d.Action = action
		d.Rule = "family_override:" + strings.ToLower(strings.TrimSpace(family))
	}
	if d.Action == ActionCharge {
		p.resolveCharge(&d, group, matched)
	}
	return d
}

// Provider serves per-site policies with a 60 s in-memory cache. Cache
// misses return the embedded default (or the last known policy) immediately
// and refresh in the background, so /v1/decide never waits on the network.
type Provider struct {
	controlURL    string
	internalToken string
	ttl           time.Duration
	client        *http.Client

	mu         sync.Mutex
	cache      map[string]*cacheEntry
	refreshing map[string]bool

	// published holds the policies of the last table-publisher bundle
	// (internal/tablesync). A site listed there is served from it and never
	// fetched; any other site keeps the per-site control-plane path.
	published atomic.Pointer[map[string]*Policy]
}

type cacheEntry struct {
	p       *Policy
	expires time.Time
}

// NewProvider builds a Provider. Empty controlURL means embedded defaults only.
func NewProvider(controlURL, internalToken string) *Provider {
	return &Provider{
		controlURL:    strings.TrimRight(controlURL, "/"),
		internalToken: internalToken,
		ttl:           60 * time.Second,
		client:        &http.Client{Timeout: 5 * time.Second},
		cache:         map[string]*cacheEntry{},
		refreshing:    map[string]bool{},
	}
}

// Seed installs a policy for a site directly, bypassing the control plane.
// It exists for tests and for pinning a policy in a single-tenant PoP.
func (pr *Provider) Seed(site string, p *Policy, ttl time.Duration) {
	pr.mu.Lock()
	defer pr.mu.Unlock()
	if ttl <= 0 {
		ttl = pr.ttl
	}
	pr.cache[site] = &cacheEntry{p: p, expires: time.Now().Add(ttl)}
}

// SetPublished replaces the published policy set (one bundle's sites).
func (pr *Provider) SetPublished(policies map[string]*Policy) {
	pr.published.Store(&policies)
}

// PublishedSites is the number of sites in the published set.
func (pr *Provider) PublishedSites() int {
	if m := pr.published.Load(); m != nil {
		return len(*m)
	}
	return 0
}

// Get returns the policy for a site without ever blocking the hot path.
func (pr *Provider) Get(site string) *Policy {
	if m := pr.published.Load(); m != nil {
		if p := (*m)[site]; p != nil {
			return p
		}
	}
	pr.mu.Lock()
	e := pr.cache[site]
	var stale *Policy
	if e != nil {
		if time.Now().Before(e.expires) {
			pr.mu.Unlock()
			return e.p
		}
		stale = e.p
	}
	needsRefresh := pr.controlURL != "" && !pr.refreshing[site]
	if needsRefresh {
		pr.refreshing[site] = true
	}
	pr.mu.Unlock()

	if needsRefresh {
		go pr.refresh(site)
	}
	if stale != nil {
		return stale // serve stale while revalidating
	}
	if pr.controlURL == "" {
		// No control plane: cache the default so we build it once.
		def := Default(site)
		pr.put(site, def, 24*time.Hour)
		return def
	}
	return Default(site)
}

func (pr *Provider) put(site string, p *Policy, ttl time.Duration) {
	pr.mu.Lock()
	pr.cache[site] = &cacheEntry{p: p, expires: time.Now().Add(ttl)}
	pr.mu.Unlock()
}

func (pr *Provider) refresh(site string) {
	defer func() {
		pr.mu.Lock()
		delete(pr.refreshing, site)
		pr.mu.Unlock()
	}()
	p, err := pr.fetch(context.Background(), site)
	if err != nil {
		slog.Warn("policy: refresh failed, keeping cached/default", "site", site, "err", err)
		// Back off: keep serving what we have for another TTL.
		pr.mu.Lock()
		if e := pr.cache[site]; e != nil {
			e.expires = time.Now().Add(pr.ttl)
		} else {
			pr.cache[site] = &cacheEntry{p: Default(site), expires: time.Now().Add(pr.ttl)}
		}
		pr.mu.Unlock()
		return
	}
	pr.put(site, p, pr.ttl)
	slog.Info("policy: refreshed", "site", site, "version", p.Version)
}

func (pr *Provider) fetch(ctx context.Context, site string) (*Policy, error) {
	u := pr.controlURL + "/internal/v1/policies/" + url.PathEscape(site)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, u, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("X-Internal-Token", pr.internalToken)
	resp, err := pr.client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("policy: control plane returned %d", resp.StatusCode)
	}
	var p Policy
	if err := json.NewDecoder(resp.Body).Decode(&p); err != nil {
		return nil, err
	}
	if p.Site == "" {
		p.Site = site
	}
	return &p, nil
}
