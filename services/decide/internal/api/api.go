// Package api wires the HTTP surface of the decision service: the hot-path
// POST /v1/decide plus /v1/license, /v1/tables/{version}, /v1/events and
// /healthz. The decide handler is fail-open: any internal error or panic
// yields {"verdict":"allow","reason":"error:..."} with HTTP 200.
package api

import (
	"compress/gzip"
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"net/netip"
	"strings"
	"time"

	"github.com/go-chi/chi/v5"
	"github.com/go-chi/chi/v5/middleware"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/trace"

	"github.com/fencepost-dev/fencepost/services/decide/internal/behaviour"
	"github.com/fencepost-dev/fencepost/services/decide/internal/challenge"
	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/heartbeat"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/model"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
	"github.com/fencepost-dev/fencepost/services/decide/internal/reputation"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
	"github.com/fencepost-dev/fencepost/services/decide/internal/telemetry"
	"github.com/fencepost-dev/fencepost/services/decide/internal/wba"
)

// Server holds the handler dependencies.
type Server struct {
	JWTSecret []byte
	Tables    *tables.Store
	Policies  *policy.Provider
	Keys      *license.KeyValidator
	// Revocations refuses license JWTs whose key was revoked or whose site
	// was suspended since issue (claim kh, re-checked in the background).
	// Optional: nil (dev mode) never revokes.
	Revocations *license.Revocations
	Limiter     ratelimit.Counter
	Sink        *events.Sink
	Meter       *events.Meter
	// Ledger receives pay-per-crawl ledger rows (crawl_ledger table).
	// Optional: nil records nothing, decisions are unaffected.
	Ledger *events.Sink

	// Later-layer detectors. All optional: a nil detector contributes no
	// signals, which keeps the hot path working when Redis is absent or a
	// layer is switched off.
	Behaviour  behaviour.Tracker
	JA4        ja4.Tracker
	Reputation *reputation.Client
	// Reputations, when set, holds one reputation store per data region and
	// replaces Reputation; see region.go (a site only reads its own region).
	Reputations map[string]*reputation.Client

	// WBA verifies Web Bot Auth signatures (layer 1). Optional: nil skips it.
	WBA *wba.Service

	// StoreTimeout bounds the Redis-backed work of one decision (rate counter
	// plus the concurrent late layers, see late.go). A detector that has not
	// answered by then contributes no signal. 0 means DefaultStoreTimeout.
	StoreTimeout time.Duration

	// Heartbeats records each authenticated SDK call per site for the
	// dashboard's connected / stale status. Optional: nil records nothing.
	Heartbeats *heartbeat.Reporter

	// LicenseLimiter bounds GET /v1/license per client IP for keys that are
	// not already cached as valid (see handleLicense). nil → the default
	// (DefaultLicensePerIP), set by Router.
	LicenseLimiter *ratelimit.Buckets
	// EventsLimiter bounds POST /v1/events rows per site. nil → the default
	// (eventsPerSiteRate), set by Router.
	EventsLimiter *ratelimit.Buckets

	// Shadow logs feature vectors and scores them with the shadow model
	// (internal/model). Optional: nil (the default) does nothing. It only
	// ever writes the features table — never the response or the verdict.
	Shadow *model.Shadow
}

// Router builds the chi router. Tracing (internal/telemetry) must be set up
// before this is called: the span middleware is only installed when it is on,
// so a service without OTEL_EXPORTER_OTLP_ENDPOINT runs the exact same
// handler chain as one built without tracing support.
func (s *Server) Router() http.Handler {
	if s.LicenseLimiter == nil {
		s.LicenseLimiter = ratelimit.NewBuckets(licensePerIPRate, licensePerIPBurst, licenseLimiterKeys)
	}
	if s.EventsLimiter == nil {
		s.EventsLimiter = ratelimit.NewBuckets(eventsPerSiteRate, eventsSiteBurst, 100_000)
	}
	r := chi.NewRouter()
	r.Use(middleware.RealIP)
	r.Use(requestLogger)

	r.Get("/healthz", func(w http.ResponseWriter, _ *http.Request) {
		// Readable cross-origin so a status page can poll it from a browser.
		// Only this route: it carries no data and no credentials.
		w.Header().Set("Access-Control-Allow-Origin", "*")
		w.Header().Set("Content-Type", "application/json")
		w.Write([]byte(`{"ok":true}`))
	})
	r.Method(http.MethodGet, "/v1/license", traced("license.verify", http.HandlerFunc(s.handleLicense)))
	// decide.evaluate is the root span of a decision; it wraps the license
	// check so the JWT verification shows up as its license.verify child.
	r.Method(http.MethodPost, "/v1/decide",
		traced("decide.evaluate", s.licenseAuth(http.HandlerFunc(s.handleDecide))))

	r.Group(func(r chi.Router) {
		r.Use(s.licenseAuth)
		r.Get("/v1/tables/{version}", s.handleTables)
		r.Post("/v1/events", s.handleEvents)
		// SDK keep-alive: licenseAuth already recorded the heartbeat.
		r.Post("/v1/heartbeat", func(w http.ResponseWriter, _ *http.Request) {
			w.WriteHeader(http.StatusNoContent)
		})
	})
	return r
}

// traced wraps h in a server span only when tracing is on.
func traced(name string, h http.Handler) http.Handler {
	if !telemetry.Enabled() {
		return h
	}
	return telemetry.Middleware(name, h)
}

func requestLogger(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/healthz" {
			next.ServeHTTP(w, r)
			return
		}
		start := time.Now()
		ww := middleware.NewWrapResponseWriter(w, r.ProtoMajor)
		next.ServeHTTP(ww, r)
		slog.Debug("http", "method", r.Method, "path", r.URL.Path,
			"status", ww.Status(), "dur_us", time.Since(start).Microseconds())
	})
}

type ctxKey int

const claimsKey ctxKey = 0

func bearer(r *http.Request) string {
	h := r.Header.Get("Authorization")
	const p = "Bearer "
	if len(h) > len(p) && strings.EqualFold(h[:len(p)], p) {
		return strings.TrimSpace(h[len(p):])
	}
	return ""
}

// licenseAuth validates the license JWT and stores claims in the context.
func (s *Server) licenseAuth(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var span trace.Span
		if telemetry.Enabled() { // only a sampled decide.evaluate has a parent to hang this on
			span = telemetry.StartChild(r.Context(), "license.verify")
		}
		tok := bearer(r)
		if tok == "" {
			if span != nil {
				span.SetAttributes(attribute.String("license.method", "jwt"), attribute.String("outcome", "missing"))
				span.End()
			}
			writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "missing bearer token"})
			return
		}
		claims, err := license.Validate(s.JWTSecret, tok)
		if span != nil {
			outcome := "ok"
			if err != nil {
				outcome = "invalid"
				span.SetStatus(codes.Error, "invalid license token")
			} else {
				span.SetAttributes(attribute.String("site", claims.Site))
			}
			span.SetAttributes(attribute.String("license.method", "jwt"), attribute.String("outcome", outcome))
			span.End() // the check only, not the decision it guards
		}
		if err != nil {
			writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "invalid license token"})
			return
		}
		if s.Revocations.Revoked(claims.KeyHash) {
			writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "license revoked"})
			return
		}
		s.Heartbeats.Seen(claims.Site)
		next.ServeHTTP(w, r.WithContext(context.WithValue(r.Context(), claimsKey, claims)))
	})
}

func claimsFrom(ctx context.Context) *license.Claims {
	c, _ := ctx.Value(claimsKey).(*license.Claims)
	return c
}

// ---- GET /v1/license ----

// Per-client-IP budget of /v1/license calls whose key is not cached as valid
// (unknown, malformed or new keys). Generous because many SDK instances can
// share one egress IP (serverless platforms, NAT); the hard bound on control
// plane load is the KeyValidator's global miss budget. The client IP is
// r.RemoteAddr after chi's RealIP, i.e. a forwarded header when one is sent,
// so this limit is best effort against a client that forges them.
const (
	licensePerIPRate   = 2  // per second
	licensePerIPBurst  = 30 // requests
	licenseLimiterKeys = 50_000
)

func clientIP(r *http.Request) string {
	if ap, err := netip.ParseAddrPort(r.RemoteAddr); err == nil {
		return ap.Addr().String()
	}
	return r.RemoteAddr
}

func (s *Server) handleLicense(w http.ResponseWriter, r *http.Request) {
	key := bearer(r)
	if key == "" {
		writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "missing secret key"})
		return
	}
	if !license.WellFormedKey(key) {
		writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "invalid key"})
		return
	}
	if s.Keys.Remote() && !s.Keys.KnownGood(key) && !s.LicenseLimiter.Allow(clientIP(r), 1) {
		w.Header().Set("Retry-After", "5")
		writeJSON(w, http.StatusTooManyRequests, map[string]string{"error": "too many license requests"})
		return
	}
	ent, err := s.Keys.Validate(r.Context(), key)
	if span := telemetry.Recording(r.Context()); span != nil {
		outcome := "ok"
		switch {
		case err == nil:
			span.SetAttributes(attribute.String("site", ent.SiteID), attribute.String("plan", ent.Plan),
				attribute.String("tables", s.Tables.Current().Version))
		case errors.Is(err, license.ErrInvalidKey):
			outcome = "invalid"
		case errors.Is(err, license.ErrSuspended):
			outcome = "suspended"
		case errors.Is(err, license.ErrRateLimited):
			outcome = "rate_limited"
		default:
			outcome = "upstream_error"
			span.SetStatus(codes.Error, err.Error())
		}
		span.SetAttributes(attribute.String("license.method", "key"), attribute.String("outcome", outcome))
	}
	switch {
	case err == nil:
	case errors.Is(err, license.ErrInvalidKey):
		writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "invalid key"})
		return
	case errors.Is(err, license.ErrSuspended):
		writeJSON(w, http.StatusPaymentRequired, map[string]string{"error": "subscription inactive"})
		return
	case errors.Is(err, license.ErrRateLimited):
		w.Header().Set("Retry-After", "5")
		writeJSON(w, http.StatusTooManyRequests, map[string]string{"error": "too many license requests"})
		return
	default:
		slog.Error("license: entitlement check failed", "err", err)
		writeJSON(w, http.StatusServiceUnavailable, map[string]string{"error": "entitlements unavailable"})
		return
	}
	version := s.Tables.Current().Version
	kh := license.KeyHash(key)
	tok, err := license.IssueEntitlement(s.JWTSecret, ent, kh, version, time.Now())
	if err != nil {
		slog.Error("license: sign failed", "err", err)
		writeJSON(w, http.StatusInternalServerError, map[string]string{"error": "could not issue license"})
		return
	}
	s.Revocations.MarkValid(kh)
	writeJSON(w, http.StatusOK, map[string]string{"jwt": tok, "tables": version})
}

// ---- POST /v1/decide ----

// DecideRequest is the Appendix B request body.
type DecideRequest struct {
	Site   string      `json:"site"`
	RID    string      `json:"rid"`
	IP     string      `json:"ip"`
	Method string      `json:"method"`
	Path   string      `json:"path"`
	UA     string      `json:"ua"`
	Hdr    [][2]string `json:"hdr"`
	JA4    string      `json:"ja4"`
	Tok    *string     `json:"tok"`

	// Authority is the Host the customer's server saw (optional). Web Bot
	// Auth signatures cover "@authority", so without it no signature can
	// verify. Scheme defaults to "https" (used by @scheme/@target-uri).
	Authority string `json:"authority,omitempty"`
	Scheme    string `json:"scheme,omitempty"`

	// H2 is the client's HTTP/2 fingerprint in Akamai format (optional,
	// layer 4d, internal/h2fp): forwarded from a fronting proxy header or
	// captured on node:http2 ("*" marks parts a capture could not see).
	H2 string `json:"h2,omitempty"`
}

// DecideResponse is the Appendix B response body, plus "mode" so the SDK can
// tell monitor verdicts apart from enforced ones.
type DecideResponse struct {
	Verdict  string `json:"verdict"`
	Score    int    `json:"score"`
	Family   string `json:"family"`
	Verified bool   `json:"verified"`
	TTL      int    `json:"ttl"`
	Reason   string `json:"reason"`
	Status   int    `json:"status"`
	Mode     string `json:"mode"`

	// Client challenge (opt-in per site). When ChallengeRequired is set the
	// SDK serves the proof-of-work page on HTML routes; everything else
	// passes through untouched.
	ChallengeRequired   bool   `json:"challenge_required,omitempty"`
	Challenge           string `json:"challenge,omitempty"`
	ChallengeDifficulty int    `json:"challenge_difficulty,omitempty"`

	// Pay-per-crawl (beta, see charge.go). Headers are response headers the
	// SDK should set (crawler-price on a 402, crawler-charged on a charged
	// allow); Body is the 402 explanation. Both are additive: SDKs that do
	// not know them still enforce the verdict + status correctly.
	Headers map[string]string `json:"headers,omitempty"`
	Body    string            `json:"body,omitempty"`
	Charged bool              `json:"charged,omitempty"`
	Charge  *ChargeInfo       `json:"charge,omitempty"`
}

const decideTTLSeconds = 60

// challengeDifficulty mirrors the clamping Issue applies, so the SDK asks the
// browser for exactly the work the server will verify.
func challengeDifficulty(d int) int {
	switch {
	case d <= 0:
		return challenge.DefaultDifficulty
	case d > challenge.MaxDifficulty:
		return challenge.MaxDifficulty
	default:
		return d
	}
}

func verdictStatus(verdict string) int {
	switch verdict {
	case "limit":
		return http.StatusTooManyRequests
	case "block":
		return http.StatusForbidden
	case policy.ActionCharge:
		return http.StatusPaymentRequired
	default: // allow, cache, tarpit
		return http.StatusOK
	}
}

func failOpen(reason string) DecideResponse {
	return DecideResponse{
		Verdict: "allow", Score: 0, Family: "unknown", Verified: false,
		TTL: decideTTLSeconds, Reason: "error:" + reason, Status: http.StatusOK, Mode: "monitor",
	}
}

func (s *Server) handleDecide(w http.ResponseWriter, r *http.Request) {
	// Fail-open on panic anywhere below.
	defer func() {
		if rec := recover(); rec != nil {
			slog.Error("decide: panic, failing open", "panic", rec)
			if span := telemetry.Recording(r.Context()); span != nil {
				span.SetStatus(codes.Error, "panic: failed open")
			}
			writeJSON(w, http.StatusOK, failOpen("panic"))
		}
	}()

	claims := claimsFrom(r.Context())
	if claims == nil {
		writeJSON(w, http.StatusOK, failOpen("no_claims"))
		return
	}

	var req DecideRequest
	body := http.MaxBytesReader(w, r.Body, 64<<10)
	if err := json.NewDecoder(body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "bad request body"})
		return
	}

	resp := s.decide(r.Context(), claims.Site, &req)
	s.Meter.Inc(claims.Site, resp.Verdict)
	if telemetry.Enabled() {
		annotateDecision(r.Context(), claims.Site, &resp)
	}
	writeJSON(w, http.StatusOK, resp)
}

// annotateDecision puts the outcome on the decide.evaluate span (sampled
// requests only). fastpath is always false: the SDK fast path answers
// without calling decide, so every decision decide sees came the slow way.
func annotateDecision(ctx context.Context, site string, resp *DecideResponse) {
	span := telemetry.Recording(ctx)
	if span == nil {
		return
	}
	charge := ""
	if resp.Charge != nil {
		charge = resp.Charge.Outcome
	}
	span.SetAttributes(
		attribute.String("site", site),
		attribute.String("family", resp.Family),
		attribute.String("verdict", resp.Verdict),
		attribute.Int("score", resp.Score),
		attribute.Bool("verified", resp.Verified),
		attribute.Bool("fastpath", false),
		attribute.String("mode", resp.Mode),
		attribute.String("reason", resp.Reason),
		attribute.Int("status", resp.Status),
		attribute.Bool("challenge_required", resp.ChallengeRequired),
		attribute.String("charge.outcome", charge),
	)
}

// decide runs the scoring layers and policy. It never returns an error:
// anything unexpected degrades to allow (fail-open).
func (s *Server) decide(ctx context.Context, site string, req *DecideRequest) DecideResponse {
	ip, _ := netip.ParseAddr(req.IP) // invalid IP → zero Addr → no IP evidence

	pol := s.Policies.Get(site)
	path := routePath(req.Path)

	// Allowlist short-circuits everything.
	if reason, ok := pol.Allowlisted(req.UA, ip); ok {
		return DecideResponse{
			Verdict: "allow", Score: 0, Family: "unknown", Verified: false,
			TTL: decideTTLSeconds, Reason: reason, Status: http.StatusOK, Mode: pol.DefaultMode,
		}
	}

	// Layer 1: declared identity against the bot-family tables.
	match := s.Tables.Current().Lookup(req.UA, ip)

	// One store budget for the whole decision: the rate counter and the late
	// layers share it, so a stalled Redis costs at most StoreTimeout.
	storeCtx, cancel := context.WithTimeout(ctx, s.storeTimeout())
	defer cancel()

	// Layer 3 counter (cheap; also feeds evidence for layers below). It stays
	// sequential: its count decides whether the late layers run at all.
	ratePM := 0
	if ip.IsValid() {
		ratePM = s.Limiter.Hit(storeCtx, site+":"+ip.String())
	}

	res := score.Evaluate(score.Input{
		UA: req.UA, IP: ip, Path: path,
		Headers: headerMap(req.Hdr), RatePM: ratePM, Match: match,
		WBA: s.checkWBA(storeCtx, req, match),
	})

	// Layers 4-5 cost more than the table lookups above, so they only run
	// when the cheap layers left the request unresolved.
	lateRan := res.Inconclusive()
	repWeight := 0 // what shared reputation added; reputation evidence excludes it
	if lateRan {
		sigs := s.lateSignals(storeCtx, site, ip, req, pol)
		for _, sig := range sigs {
			if strings.HasPrefix(sig.Evidence, "rep:") {
				repWeight += sig.Weight
			}
		}
		res = score.Apply(res, sigs)
	}

	// Layer 4c: the opt-in client challenge. A solved token is evidence the
	// client ran a browser's JS, so it lowers the score; an unsolved or
	// invalid one on an enabled route asks for a proof. Verification failures
	// fail open — they are treated as "no token", never as a block.
	challengeOn, difficulty := pol.ChallengeFor(path)
	var askChallenge bool
	if challengeOn {
		if req.Tok != nil && *req.Tok != "" {
			if ok, _ := challenge.Verify(s.JWTSecret, *req.Tok, site, ip, time.Now()); ok {
				res = score.Apply(res, []score.Signal{{
					Weight: score.WChallengePassed, Evidence: "challenge:passed",
				}})
			} else {
				askChallenge = res.Band == "unsure"
			}
		} else {
			askChallenge = res.Band == "unsure"
		}
	}

	dec := pol.Decide(path, res.Group, res.Family)

	resp := DecideResponse{
		Verdict:  dec.Action,
		Score:    res.Score,
		Family:   res.Family,
		Verified: res.Verified,
		TTL:      decideTTLSeconds,
		Reason:   "policy:" + dec.Rule,
		Status:   verdictStatus(dec.Action),
		Mode:     dec.Mode,
	}
	if dec.Mode == "monitor" {
		// Monitor mode: report the verdict but tell the SDK to pass through.
		resp.Status = http.StatusOK
	}
	if dec.Action == policy.ActionCharge {
		s.applyCharge(ctx, &resp, dec, res, headerMap(req.Hdr), site, req)
		askChallenge = false // a priced crawler is identified; never challenge it
	}
	if askChallenge {
		resp.ChallengeRequired = true
		resp.Challenge = challenge.Issue(s.JWTSecret, site, ip, difficulty, time.Now())
		resp.ChallengeDifficulty = challengeDifficulty(difficulty)
	}
	s.recordEvidence(ctx, site, ip, req.JA4, res, resp.Verdict, repWeight)
	// Shadow scoring (internal/model): inputs are copied, nothing comes back.
	s.Shadow.Observe(model.Obs{
		Site: site, RID: req.RID, Match: match.Kind, Result: res, RatePM: ratePM, LateRan: lateRan,
		Hdr: req.Hdr, JA4: req.JA4 != "", ChallengeOn: challengeOn, TokPresent: req.Tok != nil && *req.Tok != "",
		Verdict: resp.Verdict, Mode: resp.Mode,
	})
	return resp
}

// recordEvidence emits decide's own reputation evidence for this decision
// (events/evidence.go has the trust model). Only unverified traffic with a
// valid source address counts, and the score excludes what reputation itself
// added, so a condemned identifier cannot keep itself condemned.
func (s *Server) recordEvidence(ctx context.Context, site string, ip netip.Addr, fp string, res score.Result, verdict string, repWeight int) {
	if s.Sink == nil || res.Verified || !ip.IsValid() {
		return
	}
	region := regionOf(ctx)
	if !s.Sink.WantsEvidence(region) {
		return
	}
	ev := events.Evidence{
		TS:       time.Now().UTC().Format("2006-01-02 15:04:05.000"),
		SiteID:   site,
		IPPrefix: events.PrefixOf(ip),
	}
	if ja4.Valid(fp) {
		ev.JA4 = fp
	}
	if res.Score-repWeight >= score.BadThreshold {
		ev.Bad = 1
		if verdict == "block" || verdict == "limit" {
			ev.Hard = 1
		}
	}
	s.Sink.PushEvidence(region, ev)
}

// checkWBA runs Web Bot Auth verification. It never blocks: a key-cache miss
// schedules a background fetch and the request is scored without WBA.
func (s *Server) checkWBA(ctx context.Context, req *DecideRequest, match tables.Match) score.WBA {
	if s.WBA == nil {
		return score.WBA{}
	}
	uaFamily := match.ID
	if match.Kind == tables.MatchSpoofed {
		uaFamily = match.Claimed
	}
	var domains []string
	if c := claimsFrom(ctx); c != nil {
		domains = c.Domains
	}
	out, fam, ok := s.WBA.Check(ctx, wba.Request{
		Method: req.Method, Scheme: req.Scheme, Authority: req.Authority,
		Path: req.Path, Headers: req.Hdr,
	}, uaFamily, domains)
	if !ok {
		if out.Status == wba.StatusInvalid {
			slog.Debug("wba: invalid signature, ignoring", "origin", out.Origin, "err", out.Err)
		}
		return score.WBA{Evidence: out.Evidence()}
	}
	return score.WBA{Verified: true, Bound: out.Bound, Family: fam.ID, Purpose: fam.Purpose, Evidence: out.Evidence()}
}

// routePath is the normalised request path every path rule matches against
// (policy.NormalizePath: query cut, escapes decoded, "//" and dot segments
// resolved). SDKs send the raw path with its query because Web Bot Auth
// signatures cover it as sent (@path, @query, @target-uri); only matching
// uses the normalised form, so "/pricing?ref=x" and "/%70ricing" both match
// a "/pricing" rule.
func routePath(p string) string {
	return policy.NormalizePath(p)
}

func headerMap(hdr [][2]string) map[string]string {
	m := make(map[string]string, len(hdr))
	for _, kv := range hdr {
		m[strings.ToLower(kv[0])] = kv[1]
	}
	return m
}

// ---- GET /v1/tables/{version} ----

func (s *Server) handleTables(w http.ResponseWriter, r *http.Request) {
	t := s.Tables.Current()
	requested := chi.URLParam(r, "version")
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Content-Encoding", "gzip")
	w.Header().Set("X-Fencepost-Tables", t.Version)
	if requested != t.Version && requested != "current" {
		// Serve the current snapshot anyway; the header tells the SDK which
		// version it actually got.
		w.Header().Set("X-Fencepost-Tables-Requested", requested)
	}
	gz := gzip.NewWriter(w)
	defer gz.Close()
	gz.Write(t.Raw())
}

// ---- POST /v1/events ----

// Abuse bounds of POST /v1/events (per decide instance). Rows are analytics
// of the posting site only (they never feed shared reputation, see
// events/evidence.go), but they cost queue space and ClickHouse inserts.
const (
	// MaxEventsPerBatch: a larger batch is refused (413). The SDKs send at
	// most 50 rows, the lab simulator a few thousand.
	MaxEventsPerBatch = 5000
	eventsPerSiteRate = 5000   // rows per second per site
	eventsSiteBurst   = 20_000 // rows
)

func (s *Server) handleEvents(w http.ResponseWriter, r *http.Request) {
	var raw json.RawMessage
	body := http.MaxBytesReader(w, r.Body, 4<<20)
	if err := json.NewDecoder(body).Decode(&raw); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "bad json"})
		return
	}
	var batch []json.RawMessage
	trimmed := strings.TrimLeft(string(raw), " \t\r\n")
	if strings.HasPrefix(trimmed, "[") {
		if err := json.Unmarshal(raw, &batch); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": "bad event batch"})
			return
		}
	} else {
		// The SDKs post an envelope {"events":[...]}; a bare object is one row.
		var env struct {
			Events []json.RawMessage `json:"events"`
		}
		if err := json.Unmarshal(raw, &env); err == nil && env.Events != nil {
			batch = env.Events
		} else {
			batch = []json.RawMessage{raw}
		}
	}
	if len(batch) > MaxEventsPerBatch {
		writeJSON(w, http.StatusRequestEntityTooLarge, map[string]string{"error": "too many events in one batch"})
		return
	}
	site := ""
	if c := claimsFrom(r.Context()); c != nil {
		site = c.Site
	}
	if !s.EventsLimiter.Allow(site, float64(len(batch))) {
		w.Header().Set("Retry-After", "1")
		writeJSON(w, http.StatusTooManyRequests, map[string]string{"error": "event rate limit exceeded"})
		return
	}
	rows := batch[:0]
	for _, e := range batch {
		if row, ok := events.Normalize(e, site); ok {
			rows = append(rows, row)
		}
	}
	s.Sink.PushRegion(regionOf(r.Context()), rows) // only ever the site's own region
	w.WriteHeader(http.StatusAccepted)
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	if err := json.NewEncoder(w).Encode(v); err != nil {
		slog.Warn("api: write failed", "err", err)
	}
}
