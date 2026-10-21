// Package fencepost is the Fencepost SDK for Go: net/http middleware that
// extracts request features, consults the Fencepost decision API and
// enforces its verdicts (allow | limit | cache | tarpit | block).
//
// The one absolute rule: nothing here panics or errors on your request path.
// Every internal failure resolves to an allow decision (fail-open).
package fencepost

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log"
	"math/rand/v2"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const (
	// DecideTimeout is the hard budget of one POST /v1/decide.
	DecideTimeout = 25 * time.Millisecond
	// MaxTarpit caps the tarpit delay.
	MaxTarpit = 5 * time.Second

	defaultTarpit       = 2 * time.Second
	defaultAPIURL       = "https://api.fencepost.dev"
	defaultReadyTimeout = 500 * time.Millisecond
	closeWait           = 2 * time.Second

	HeaderRequestID = "X-Fencepost-Request-Id"
	HeaderCacheHint = "X-Fencepost-Cache-Hint"
	HeaderFlagged   = "X-Fencepost-Flagged"
)

// Config configures a Client. Only Key is required; a missing Key makes the
// SDK a warn-once no-op.
type Config struct {
	// Key is the Fencepost secret key (fp_live_… / fp_test_…).
	Key string
	// APIURL defaults to $FENCEPOST_API_URL, else https://api.fencepost.dev.
	APIURL string
	// Site is the site identifier sent with decide/event calls.
	Site string
	// Mode: "monitor" (default, record only) or "enforce" (act on
	// verdicts) is the mode for decisions that carry none of their own
	// (fast-path, fail-open). Whenever the decision API returns a mode — the
	// route rule's mode set in the dashboard — the SDK follows it.
	// "off" is the kill switch: the SDK does nothing at all (no API calls,
	// no events, no headers). Any other value means "monitor".
	Mode string
	// Routes are path patterns ("/blog/:path*", "/docs/*"). Requests that
	// match none bypass the SDK entirely. Empty means every path.
	Routes []string
	// OnError on decide timeout/failure: "allow" (default) or
	// "allow-flagged" (adds X-Fencepost-Flagged: 1).
	OnError string
	// TarpitDelay defaults to 2 s and is capped at 5 s.
	TarpitDelay time.Duration
	// TrustedProxies lists the proxies whose X-Forwarded-For entries are
	// believed: CIDRs, addresses, "loopback", "private", or a platform whose
	// client-IP header is authoritative ("cloudflare", "vercel", "fly",
	// "netlify"; counted only without a socket peer, from the platform's
	// published ranges or through a trusted proxy). X-Forwarded-For is
	// walked from the right; the first address outside these ranges is the
	// client. nil: the socket peer only, no header is read (warned once when
	// X-Forwarded-For is present); an empty non-nil slice trusts nothing.
	// README "Client IP and proxies".
	TrustedProxies []string
	// TrustProxy (legacy, ignored when TrustedProxies is set) is shorthand
	// for TrustedProxies: []string{"loopback", "private"}. It no longer
	// believes the leftmost X-Forwarded-For entry. Prefer TrustedProxies.
	TrustProxy bool
	// MaxCacheEntries bounds the ip+ua verdict LRU (default 10000).
	MaxCacheEntries int
	// ReadyTimeout is how long the first requests wait for the boot license
	// fetch (default 500 ms). Requests never wait after that.
	ReadyTimeout time.Duration
	// FlushInterval for event batches (default 5 s).
	FlushInterval time.Duration
	// LicenseRefresh interval (default 6 h).
	LicenseRefresh time.Duration
	// LicenseRetry is the first retry delay while no license was obtained
	// yet (default 5 s); it doubles per try, at most 5 min apart, ±20 %.
	LicenseRetry time.Duration
	// DisableKeepAlive switches off the idle keep-alive: by default a
	// Client sends POST /v1/heartbeat about every 5 minutes when nothing
	// else reached decide, so an idle site does not show "stale". It is off
	// on its own in AWS Lambda and Cloud Functions (frozen between
	// invocations). README "Keep-alive".
	DisableKeepAlive bool
	// KeepAliveInterval overrides the 5 minute keep-alive interval.
	KeepAliveInterval time.Duration
	// HTTPClient overrides the client used for API calls. Its Timeout is
	// not relied on: every call carries its own deadline.
	HTTPClient *http.Client
	// Logf receives warnings (default log.Printf).
	Logf func(format string, args ...any)
}

// Client is a configured Fencepost SDK instance. Safe for concurrent use.
type Client struct {
	apiURL       string
	site         string
	mode         string
	off          bool
	onError      string
	routes       []string
	tarpit       time.Duration
	ipPolicy     ipPolicy
	readyTimeout time.Duration
	logf         func(format string, args ...any)
	now          func() time.Time
	http         *http.Client

	// readyBy ends the boot wait for good (license fetch start +
	// readyTimeout): a hanging license API costs the first requests their
	// share of one ReadyTimeout, never every request a full one.
	readyBy time.Time

	cache *verdictCache
	lic   *licenseManager
	rep   *reporter
	ka    *keepAlive

	// lastContact is the unix nano time of the last decide call or event
	// batch (the keep-alive only pings when there was none for a while).
	lastContact atomic.Int64

	stop        chan struct{}
	closeOnce   sync.Once
	closed      atomic.Bool
	warnedNoKey atomic.Bool
	warnedXFF   atomic.Bool

	// hook is a test seam called at each pipeline stage.
	hook func(stage string)
}

type options struct {
	now  func() time.Time
	hook func(stage string)
}

// New creates a Client and starts the license refresh in the background.
// It never fails: a bad config degrades to a pass-through no-op.
func New(cfg Config) *Client { return newClient(cfg, options{}) }

func newClient(cfg Config, o options) (c *Client) {
	defer func() {
		if recover() != nil {
			c = &Client{mode: ModeMonitor, logf: func(string, ...any) {}, stop: make(chan struct{})}
			c.closed.Store(true)
		}
	}()
	now := o.now
	if now == nil {
		now = time.Now
	}
	logf := cfg.Logf
	if logf == nil {
		logf = log.Printf
	}
	apiURL := cfg.APIURL
	if apiURL == "" {
		apiURL = os.Getenv("FENCEPOST_API_URL")
	}
	if apiURL == "" {
		apiURL = defaultAPIURL
	}
	apiURL = strings.TrimRight(apiURL, "/")

	tarpit := cfg.TarpitDelay
	if tarpit == 0 {
		tarpit = defaultTarpit
	}
	tarpit = min(max(tarpit, 0), MaxTarpit)

	ready := cfg.ReadyTimeout
	if ready <= 0 {
		ready = defaultReadyTimeout
	}

	hc := cfg.HTTPClient
	if hc == nil {
		tr := http.DefaultTransport.(*http.Transport).Clone()
		tr.MaxIdleConnsPerHost = 64
		hc = &http.Client{Transport: tr}
	}

	c = &Client{
		apiURL:       apiURL,
		site:         cfg.Site,
		mode:         ModeMonitor,
		onError:      OnErrorAllow,
		routes:       append([]string(nil), cfg.Routes...),
		tarpit:       tarpit,
		readyTimeout: ready,
		logf:         logf,
		now:          now,
		http:         hc,
		cache:        newVerdictCache(cfg.MaxCacheEntries, now),
		stop:         make(chan struct{}),
		hook:         o.hook,
	}
	if cfg.TrustedProxies == nil && cfg.TrustProxy {
		c.ipPolicy.trust = compileTrustedProxies([]string{"loopback", "private"})
	}
	if cfg.TrustedProxies != nil {
		c.ipPolicy.trust = compileTrustedProxies(cfg.TrustedProxies)
		if bad := c.ipPolicy.trust.invalid; len(bad) > 0 {
			logf("[fencepost] TrustedProxies ignores %q (not a preset, address or CIDR)", bad)
		}
	}
	switch strings.ToLower(strings.TrimSpace(cfg.Mode)) {
	case ModeEnforce:
		c.mode = ModeEnforce
	case ModeOff:
		// Kill switch: no license goroutine, no reporter, nothing.
		c.off = true
		return c
	}
	if cfg.OnError == OnErrorAllowFlagged {
		c.onError = OnErrorAllowFlagged
	}

	if cfg.Key != "" {
		refresh := cfg.LicenseRefresh
		if refresh <= 0 {
			refresh = licenseRefreshDefault
		}
		c.lic = &licenseManager{
			key: cfg.Key, apiURL: apiURL, client: hc, now: now, logf: logf,
			refresh: refresh, ready: make(chan struct{}),
			retryBase: cfg.LicenseRetry,
		}
		c.readyBy = time.Now().Add(ready)
		go c.lic.run(c.stop)
		c.rep = newReporter(apiURL, hc, c.lic.jwt, cfg.FlushInterval)
		c.rep.lastContact = &c.lastContact
		if !cfg.DisableKeepAlive && keepAliveUnavailable(os.Getenv) == "" {
			interval := cfg.KeepAliveInterval
			if interval <= 0 {
				interval = KeepAliveInterval
			}
			c.ka = &keepAlive{apiURL: apiURL, client: hc, jwt: c.lic.jwt, interval: interval, lastContact: &c.lastContact}
			go c.ka.run(c.stop)
		}
	}
	return c
}

// Close stops background work and flushes pending events (waiting at most
// 2 s). Safe to call more than once; the Client then passes everything.
func (c *Client) Close() {
	if c == nil {
		return
	}
	defer func() { _ = recover() }()
	c.closeOnce.Do(func() {
		c.closed.Store(true)
		close(c.stop)
		if c.rep != nil {
			c.rep.close(closeWait)
		}
	})
}

// Middleware wraps next with Fencepost. Enforced verdicts terminate the
// request; everything else (including every SDK failure) reaches next.
// Panics raised by next itself are not swallowed.
func (c *Client) Middleware(next http.Handler) http.Handler {
	if c != nil && c.off {
		return next // Mode "off": out of the path entirely.
	}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		d := c.Decide(r)
		if c.Apply(w, r, d) {
			return
		}
		next.ServeHTTP(w, r)
	})
}

// Apply carries out a decision: it writes the response and returns true for
// a "respond" plan, or waits out any tarpit delay, sets the plan headers and
// returns false for a "pass" plan (the caller then continues the chain).
// It never panics; on any failure it returns false.
func (c *Client) Apply(w http.ResponseWriter, r *http.Request, d Decision) (handled bool) {
	defer func() {
		if recover() != nil {
			handled = false
		}
	}()
	if d.Plan.Kind == PlanRespond {
		h := w.Header()
		for k, v := range d.Plan.Headers {
			h.Set(k, v)
		}
		status := d.Plan.Status
		if status == 0 {
			status = http.StatusForbidden
		}
		h.Set("Content-Length", strconv.Itoa(len(d.Plan.Body)))
		w.WriteHeader(status)
		if r.Method != http.MethodHead {
			_, _ = io.WriteString(w, d.Plan.Body)
		}
		return true
	}
	if d.Plan.Delay > 0 {
		t := time.NewTimer(min(d.Plan.Delay, MaxTarpit))
		select {
		case <-t.C:
		case <-r.Context().Done():
			t.Stop()
		}
	}
	h := w.Header()
	for k, v := range d.Plan.Headers {
		h.Set(k, v)
	}
	return false
}

// Decide classifies one request without touching the response. It never
// panics and never blocks on reporting; it may wait up to DecideTimeout for
// the API (and, right after New, up to ReadyTimeout for the license).
// A tarpit verdict is returned as Plan.Delay, not slept.
func (c *Client) Decide(r *http.Request) (d Decision) {
	rid := newRequestID(time.Now())
	if c == nil || r == nil {
		return Decision{Verdict: VerdictAllow, RequestID: rid, Mode: ModeMonitor, Source: SourceError, Plan: Plan{Kind: PlanPass}}
	}
	defer func() {
		if recover() != nil {
			d = c.passDecision(rid, SourceError)
		}
	}()
	return c.decide(r, rid)
}

func (c *Client) stage(name string) {
	if c.hook != nil {
		c.hook(name)
	}
}

func (c *Client) decide(r *http.Request, rid string) Decision {
	if c.off {
		return Decision{Verdict: VerdictAllow, RequestID: rid, Mode: ModeOff, Source: SourceOff,
			Plan: Plan{Kind: PlanPass, Headers: map[string]string{}}}
	}
	c.stage("routes")
	if !matchesRoute(requestPath(r), c.routes) {
		return Decision{Verdict: VerdictAllow, RequestID: rid, Mode: c.mode, Source: SourceBypass,
			Plan: Plan{Kind: PlanPass, Headers: map[string]string{}}}
	}

	if c.ipPolicy.trust == nil && len(r.Header.Values("X-Forwarded-For")) > 0 && !c.warnedXFF.Swap(true) {
		c.logf("[fencepost] requests carry X-Forwarded-For but TrustedProxies is not set: " +
			"the client IP is the socket peer only and X-Forwarded-For is ignored. Behind a " +
			"proxy, set TrustedProxies (README \"Client IP and proxies\").")
	}

	if c.lic == nil || c.closed.Load() {
		if c.lic == nil && !c.warnedNoKey.Swap(true) {
			c.logf("[fencepost] no key configured; SDK is a no-op (requests pass through)")
		}
		return c.passDecision(rid, SourceNoop)
	}

	// Wait briefly for the boot license fetch; never block for longer.
	select {
	case <-c.lic.ready:
	default:
		if wait := time.Until(c.readyBy); wait > 0 {
			t := time.NewTimer(wait)
			select {
			case <-c.lic.ready:
			case <-t.C:
			case <-r.Context().Done():
			}
			t.Stop()
		}
	}
	jwt := c.lic.jwt()
	if jwt == "" {
		return c.passDecision(rid, SourceNoop) // 402, expired or not loaded
	}

	c.stage("extract")
	f := extract(r, c.ipPolicy)
	tables, policy := c.lic.snapshot()

	var (
		info    verdictInfo
		source  Source
		flagged bool
	)
	c.stage("fastpath")
	if fp, ok := fastPath(f, tables, policy); ok {
		info, source = fp, SourceFastPath
	} else {
		key := cacheKey(f.IP, f.UA, f.Method, f.Path)
		if cached, ok := c.cache.get(key); ok {
			info, source = cached, SourceCache
		} else {
			c.stage("decide")
			if api, ok := c.callDecide(r.Context(), f, rid, jwt); ok {
				info, source = api, SourceAPI
				// A challenge is per navigation: never cache a challenged verdict.
				// A pay-per-crawl decision is never cached either: every request
				// is priced and ledgered (decide sends ttl 0 anyway).
				if api.TTL > 0 && !api.ChallengeRequired && !api.Charge {
					c.cache.set(key, api, api.TTL)
				}
			} else {
				info = verdictInfo{Verdict: VerdictAllow, Reason: "decide-unavailable"}
				source = SourceError
				flagged = c.onError == OnErrorAllowFlagged
			}
		}
	}

	mode := c.effectiveMode(info.Mode)

	c.stage("enforce")
	if info.ChallengeRequired && info.Challenge != "" && mode == ModeEnforce {
		query := ""
		if r.URL != nil {
			query = r.URL.RawQuery
		}
		if canChallenge(f.Path, query, headerValue(f.Hdr, "accept")) {
			if d, ok := c.challengeDecision(info, f.Path, query, rid, mode); ok {
				c.report(f, d)
				return d
			}
		}
	}

	d := c.buildDecision(info, source, mode, rid, flagged, policy)
	c.report(f, d)
	return d
}

// effectiveMode: the decision API's mode wins. It is the matched route
// rule's mode (or the site default) set in the dashboard, so flipping a route
// to enforce there takes effect with no redeploy. The configured mode is only
// the default for decisions that carry none (fast-path, fail-open).
func (c *Client) effectiveMode(server string) string {
	if server == ModeMonitor || server == ModeEnforce {
		return server
	}
	return c.mode
}

// callDecide is behaviour 3: POST /v1/decide with a hard 25 ms deadline.
func (c *Client) callDecide(parent context.Context, f Features, rid, jwt string) (info verdictInfo, ok bool) {
	defer func() {
		if recover() != nil {
			info, ok = verdictInfo{}, false
		}
	}()
	ctx, cancel := context.WithTimeout(parent, DecideTimeout)
	defer cancel()

	// A signed request sends the exact path its signature covers; the
	// decision API normalises it before matching routes.
	path := f.Path
	if f.RawPath != "" {
		path = f.RawPath
	}
	if f.Query != "" {
		path += "?" + f.Query
	}
	body := decideRequest{
		RID: rid, IP: f.IP, Method: f.Method, Path: path, UA: f.UA,
		Authority: f.Authority, Hdr: f.Hdr,
	}
	if c.site != "" {
		body.Site = &c.site
	}
	if f.Tok != "" {
		tok := f.Tok
		body.Tok = &tok
	}
	raw, err := json.Marshal(body)
	if err != nil {
		return verdictInfo{}, false
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.apiURL+"/v1/decide", bytes.NewReader(raw))
	if err != nil {
		return verdictInfo{}, false
	}
	req.Header.Set("Authorization", "Bearer "+jwt)
	req.Header.Set("Content-Type", "application/json")
	c.lastContact.Store(time.Now().UnixNano())
	res, err := c.http.Do(req)
	if err != nil {
		return verdictInfo{}, false
	}
	defer res.Body.Close()
	if res.StatusCode < 200 || res.StatusCode > 299 {
		_, _ = io.Copy(io.Discard, io.LimitReader(res.Body, 4096))
		return verdictInfo{}, false
	}
	var dr decideResponse
	if json.NewDecoder(io.LimitReader(res.Body, 1<<20)).Decode(&dr) != nil || !dr.Verdict.valid() {
		return verdictInfo{}, false
	}
	info = verdictInfo{
		Verdict: dr.Verdict, ChallengeRequired: dr.ChallengeRequired, Challenge: dr.Challenge,
		ChallengeDifficulty: dr.ChallengeDifficulty, Score: dr.Score, Verified: dr.Verified,
		TTL: dr.TTL, Reason: dr.Reason, Status: dr.Status, Mode: dr.Mode,
	}
	if dr.Family != nil {
		info.Family = *dr.Family
	}
	info.Headers = safeDecideHeaders(dr.Headers)
	info.Body = safeDecideBody(dr.Body)
	if isChargeResponse(dr, info.Headers) {
		info.Charge = true
		charged := dr.Charged != nil && *dr.Charged
		info.Charged = &charged
	}
	return info, true
}

// challengeDecision serves the proof-of-work page; ok=false passes the
// request instead — a challenge is never worth failing a request.
func (c *Client) challengeDecision(info verdictInfo, path, query, rid, mode string) (d Decision, ok bool) {
	defer func() {
		if recover() != nil {
			ok = false
		}
	}()
	returnTo := path
	if query != "" {
		returnTo += "?" + query
	}
	html, err := challengePage(info.Challenge, info.ChallengeDifficulty, returnTo)
	if err != nil {
		return Decision{}, false
	}
	return Decision{
		Verdict: info.Verdict, RequestID: rid, Mode: mode, Enforced: true, Source: SourceAPI,
		Score: info.Score, Family: info.Family, Verified: info.Verified, Reason: "challenge",
		Plan: Plan{
			Kind: PlanRespond, Status: http.StatusOK, Body: html,
			Headers: map[string]string{
				"Content-Type":  "text/html; charset=utf-8",
				"Cache-Control": "no-store",
				HeaderRequestID: rid,
			},
		},
	}, true
}

// buildDecision is behaviour 4: the enforcement plan. Monitor never enforces.
func (c *Client) buildDecision(info verdictInfo, source Source, mode, rid string, flagged bool, policy *Policy) Decision {
	headers := map[string]string{HeaderRequestID: rid}
	if flagged {
		headers[HeaderFlagged] = "1"
	}
	plan := Plan{Kind: PlanPass, Headers: headers}
	enforced := false

	if mode == ModeEnforce {
		// Pay-per-crawl headers (crawler-price on a 402, crawler-charged on a
		// charged allow), allowlisted to crawler-* names. Never in monitor.
		for k, v := range info.Headers {
			headers[k] = v
		}
		switch info.Verdict {
		case VerdictCache:
			// Serving snapshots is the platform's job in v1: pass with a hint.
			hint := "1"
			if info.TTL > 0 {
				hint = strconv.Itoa(info.TTL)
			}
			headers[HeaderCacheHint] = hint
			enforced = true
		case VerdictLimit:
			retry := 60
			if info.TTL > 0 {
				retry = info.TTL
			}
			headers["Retry-After"] = strconv.Itoa(retry)
			headers["Content-Type"] = "text/plain; charset=utf-8"
			plan = Plan{Kind: PlanRespond, Status: http.StatusTooManyRequests, Headers: headers,
				Body: "Too many requests. (fencepost request " + rid + ")\n"}
			enforced = true
		case VerdictTarpit:
			plan.Delay = c.tarpit
			enforced = true
		case VerdictBlock:
			status := http.StatusForbidden
			if info.Status >= 400 && info.Status <= 599 {
				status = info.Status
			} else if policy != nil && policy.BlockStatus >= 400 && policy.BlockStatus <= 599 {
				status = policy.BlockStatus
			}
			headers["Content-Type"] = "text/plain; charset=utf-8"
			body := "Access denied. (fencepost request " + rid + ")\n"
			if info.Body != "" {
				// A pay-per-crawl 402: decide's explanation, then the request id.
				body = info.Body
				if !strings.HasSuffix(body, "\n") {
					body += "\n"
				}
				body += "(fencepost request " + rid + ")\n"
			}
			plan = Plan{Kind: PlanRespond, Status: status, Headers: headers, Body: body}
			enforced = true
		}
	}

	return Decision{
		Verdict: info.Verdict, RequestID: rid, Mode: mode, Enforced: enforced, Source: source,
		Plan: plan, Score: info.Score, Family: info.Family, Verified: info.Verified,
		TTL: info.TTL, Reason: info.Reason, Flagged: flagged, Charged: info.Charged,
	}
}

func (c *Client) passDecision(rid string, source Source) Decision {
	return Decision{
		Verdict: VerdictAllow, RequestID: rid, Mode: c.mode, Source: source,
		Plan: Plan{Kind: PlanPass, Headers: map[string]string{HeaderRequestID: rid}},
	}
}

func (c *Client) report(f Features, d Decision) {
	if c.rep == nil {
		return
	}
	c.rep.record(Event{
		RID: d.RequestID, TS: c.now().UnixMilli(), Site: c.site, IP: f.IP, UA: f.UA,
		Path: f.Path, Method: f.Method, Verdict: d.Verdict, Source: d.Source, Mode: d.Mode,
		Family: d.Family, Score: d.Score, Flagged: d.Flagged,
		Verified: d.Verified, RefererHost: f.RefererHost, Charged: d.Charged,
	})
}

const crockford = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

// newRequestID: ulid-like, 10 chars Crockford base32 time + 16 random.
func newRequestID(now time.Time) string {
	var b [26]byte
	t := uint64(max(now.UnixMilli(), 0))
	for i := 9; i >= 0; i-- {
		b[i] = crockford[t%32]
		t /= 32
	}
	for i := 10; i < 26; i++ {
		b[i] = crockford[rand.IntN(32)]
	}
	return string(b[:])
}
