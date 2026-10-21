// Package score implements the layered automation score (build plan §5).
// Layers run in cost order: declared identity (bot-family tables), network
// heuristics (datacenter ASN seed list, header shape, raw tool UAs), then
// behaviour (per-IP rate). score = clamp(0,100, Σ weight·evidence).
package score

import (
	"net/netip"
	"strings"

	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

// Weights for each evidence source. Hand-tuned seed values (build plan:
// "rules first, model later").
const (
	WVerifiedBot   = 90 // UA matched a family and IP is inside published ranges
	WUnverifiedBot = 75 // UA matched a family that publishes no ranges
	WSpoofed       = 96 // UA claims a family/engine, IP outside published ranges
	WSearchEngine  = 10 // verified search engine: identified, allowed by policy
	WRawTool       = 50 // python-requests, curl, Go-http-client, Scrapy, ...
	WDatacenter    = 25 // source IP in a known datacenter/cloud range (seed list)
	WNoAcceptLang  = 10 // no Accept-Language header
	WNoAccept      = 8  // no Accept header
	WNoReferer     = 5  // no Referer header
	WRateHigh      = 20 // >= RateHighPerMin requests/min from one IP
	WRateMedium    = 10 // >= RateMediumPerMin requests/min from one IP

	// Layer 4a: behavioural heuristics (internal/behaviour). Engaged only
	// when the cheaper layers were inconclusive (see Result.Inconclusive).
	WHoneypot        = 40 // request path matched a honeypot pattern
	WHoneypotRepeat  = 20 // source IP hit a honeypot within the last hour
	WAssetStarvation = 15 // >= 10 requests, near-zero asset fetches (scrapers skip js/css/img)
	WMetronomic      = 15 // inter-request gaps too regular (CV < 0.15, mean < 10s, >= 8 gaps)

	// Layer 4b: JA4 TLS-fingerprint heuristics (internal/ja4).
	WJA4Rotation = 25 // one ja4 seen with > 5 distinct UA strings in 10 min
	WJA4RawTool  = 20 // ja4 matches a known raw-tool TLS shape (seed list)

	// Layer 4d: HTTP/2 client fingerprint (internal/h2fp), Akamai format,
	// from a fronting proxy header or the Node SDK's node:http2 capture.
	// Same engagement rule as 4a/4b (inconclusive requests only). The
	// positive weights together stay below the 60 band edge
	// (WH2LibraryFP + WH2Rotation = 50), so h2 alone can never make a
	// request likely_automation: it is evidence, never a block on its own.
	//
	// A browser UA on an exact library fingerprint (Go, curl, httpx, node)
	// is a contradiction a real browser cannot produce — stronger than the
	// coarse JA4 prefix seed (+20) because all four parts match, weaker than
	// a raw-tool UA (+50) because the value comes second-hand (a proxy
	// header, or a TLS-intercepting middlebox re-originating HTTP/2).
	WH2LibraryFP = 35
	// The same on a partial capture (settings projection + pseudo order
	// only): fewer parts compared, so less certain.
	WH2LibraryFPPartial = 25
	// A browser UA on another browser's fingerprint (UA says Chrome, the
	// connection is Firefox's): suspicious but explainable by UA overrides
	// and privacy extensions, hence well below the library case.
	WH2BrowserMismatch = 20
	// One h2 fingerprint with > 5 distinct UA strings from one site:ip in
	// 10 min (the JA4 counter, scoped per IP because every Chrome shares one
	// h2 fingerprint — lower entropy than JA4, hence lower than WJA4Rotation).
	WH2Rotation = 15
	// The fingerprint matches the browser the UA claims: weak evidence of a
	// real browser (curl-impersonate reproduces it, and a forged proxy
	// header could carry it), so small and the only negative h2 signal.
	WH2BrowserFP = -5

	// Layer 5: shared reputation (internal/reputation, read-only Redis keys
	// written by the scorer service). Engaged only while still in the unsure
	// band after layers 1-4.
	WRepHigh   = 20 // reputation >= 70
	WRepMedium = 10 // reputation 40-69

	// Layer 4c: a solved client challenge is evidence of a real browser.
	// Negative: it subtracts from the automation score (Apply floors at 0).
	WChallengePassed = -30
)

const (
	RateHighPerMin   = 120
	RateMediumPerMin = 30
)

// datacenterSeed is a deliberately small embedded seed list of well-known
// cloud/datacenter CIDRs (AWS, GCP, Azure, Hetzner, DigitalOcean examples).
// It is NOT exhaustive — production replaces it with a full ASN table
// shipped via the bot-tables publisher.
var datacenterSeed = mustPrefixes(
	// AWS
	"3.208.0.0/12", "13.32.0.0/15", "52.0.0.0/11", "54.144.0.0/12", "18.204.0.0/14",
	// GCP
	"34.64.0.0/10", "35.184.0.0/13",
	// Azure
	"20.160.0.0/12", "40.64.0.0/10",
	// Hetzner
	"95.216.0.0/16", "135.181.0.0/16", "65.108.0.0/15", "88.198.0.0/16",
	// DigitalOcean
	"143.110.128.0/17", "164.90.0.0/16", "167.99.0.0/16", "138.68.0.0/16",
)

// rawToolTokens is the layer-2 fallback for raw HTTP tool UAs. The embedded
// bot tables also carry these as family "generic:rawtool"; this list catches
// them when a customer-supplied bots file omits that family.
var rawToolTokens = []string{
	"python-requests", "go-http-client", "curl/", "scrapy", "wget/",
	"httpx/", "okhttp", "libwww-perl", "python-urllib",
}

func mustPrefixes(cidrs ...string) []netip.Prefix {
	out := make([]netip.Prefix, 0, len(cidrs))
	for _, c := range cidrs {
		out = append(out, netip.MustParsePrefix(c))
	}
	return out
}

// Input is everything the scorer looks at for one request.
type Input struct {
	UA      string
	IP      netip.Addr
	Path    string
	Headers map[string]string // lower-cased names
	RatePM  int               // observed requests/min for this IP (layer 3)
	Match   tables.Match      // layer-1 result from the bot-family tables
	WBA     WBA               // layer-1 Web Bot Auth outcome (internal/wba)
}

// WBA is the Web Bot Auth outcome for one request. A verified signature is
// the strongest identity signal: it names the family regardless of the
// source IP. Anything else only adds a zero-weight evidence string — an
// invalid signature is never treated as impersonation by itself.
type WBA struct {
	Verified bool
	// Bound: the verified signature is bound to this request (nonce,
	// request target covered, @authority a registered domain; see
	// internal/wba). Adds the "wba:bound" evidence; only bound signatures
	// can be charged for.
	Bound    bool
	Family   string // family the verified origin vouches for
	Purpose  string
	Evidence string // "wba:verified", "wba:invalid", "wba:pending", ... or ""
}

// Result is the scored classification before policy is applied.
type Result struct {
	Score    int
	Family   string // "operator:botname", "spoofed:<claimed>", or "unknown"
	Verified bool
	Group    string // policy group: search_engine | ai_training | ai_search | ai_agent | unverified_automation | unknown
	Band     string // human | unsure | likely_automation | confirmed
	Evidence []string
}

// Signal is one extra evidence contribution from a later layer (behaviour,
// JA4, reputation). Weight adds to the score; Evidence lands in the signal
// trail exactly like the layer 1-3 evidence strings.
type Signal struct {
	Weight   int
	Evidence string
}

// BadThreshold is the score from which a request counts as bad evidence for
// shared reputation (the likely_automation band edge; services/scorer
// reputation.py BAD_SCORE_THRESHOLD).
const BadThreshold = 60

// Inconclusive reports whether the cheaper layers (1-3) failed to reach a
// conclusion: no declared identity and a score still below the
// likely_automation band. Only then do the costlier layers (behaviour, JA4,
// reputation) engage — this keeps the cost ordering of the pipeline.
func (r Result) Inconclusive() bool {
	return r.Family == "unknown" && r.Score < 60
}

// Apply folds later-layer signals into a result: weights are summed and
// re-clamped, evidence is appended and the band recomputed. Identity never
// changes — the extra layers carry no declared identity — but an unknown
// family's group is promoted to unverified_automation when the total crosses
// the 60 band edge (mirroring Evaluate).
func Apply(r Result, signals []Signal) Result {
	if len(signals) == 0 {
		return r
	}
	sum := r.Score
	for _, sig := range signals {
		if sig.Weight == 0 {
			continue
		}
		sum += sig.Weight
		r.Evidence = append(r.Evidence, sig.Evidence)
	}
	r.Score = clamp(sum)
	r.Band = band(r.Score)
	if r.Family == "unknown" {
		if r.Score > 60 {
			r.Group = "unverified_automation"
		} else {
			r.Group = "unknown"
		}
	}
	return r
}

// GroupForPurpose maps a bot-family purpose to a policy family group.
func GroupForPurpose(purpose string) string {
	switch purpose {
	case "training":
		return "ai_training"
	case "search":
		return "ai_search"
	case "agent":
		return "ai_agent"
	default:
		return "unverified_automation"
	}
}

// Evaluate runs the layers and produces the classification.
func Evaluate(in Input) Result {
	if in.WBA.Verified && in.WBA.Family != "" {
		// A valid signature overrides the IP-range check: a signed agent from
		// an unexpected IP is still the operator it claims to be.
		s := clamp(WVerifiedBot)
		ev := []string{"wba:verified"}
		if in.WBA.Bound {
			ev = append(ev, "wba:bound")
		}
		switch {
		case in.Match.Kind == tables.MatchNone:
		case in.Match.ID == in.WBA.Family:
			ev = append(ev, "ua:family:"+in.Match.ID)
		case in.Match.Claimed == in.WBA.Family:
			ev = append(ev, "ua:family:"+in.Match.Claimed, "ip:outside_published_ranges")
		default:
			claimed := in.Match.Claimed
			if claimed == "" {
				claimed = in.Match.ID
			}
			ev = append(ev, "ua:claims:"+claimed)
		}
		return Result{
			Score: s, Family: in.WBA.Family, Verified: true,
			Group: GroupForPurpose(in.WBA.Purpose), Band: band(s), Evidence: ev,
		}
	}
	r := evaluate(in)
	if in.WBA.Evidence != "" && !in.WBA.Verified {
		r.Evidence = append(r.Evidence, in.WBA.Evidence)
	}
	return r
}

func evaluate(in Input) Result {
	switch in.Match.Kind {
	case tables.MatchSearchEngine:
		// Verified search engine: identified by declared identity, so the
		// family is set even though the score sits in the human band.
		return Result{
			Score: WSearchEngine, Family: in.Match.ID, Verified: true,
			Group: "search_engine", Band: band(WSearchEngine),
			Evidence: []string{"ua:search_engine", "ip:verified"},
		}
	case tables.MatchSearchEngineUnverified:
		// Declared search engine, no ranges loaded to verify against: taken
		// at face value (policy still decides; search_engine defaults allow).
		s := clamp(WUnverifiedBot)
		return Result{
			Score: s, Family: in.Match.ID, Verified: false,
			Group: "search_engine", Band: band(s),
			Evidence: []string{"ua:search_engine", "ip:unverifiable"},
		}
	case tables.MatchSpoofed:
		s := clamp(WSpoofed + rateBonus(in.RatePM))
		return Result{
			Score: s, Family: in.Match.ID, Verified: false,
			Group: "unverified_automation", Band: band(s),
			Evidence: []string{"ua:claims:" + in.Match.Claimed, "ip:outside_published_ranges"},
		}
	case tables.MatchFamilyVerified:
		s := clamp(WVerifiedBot)
		return Result{
			Score: s, Family: in.Match.ID, Verified: true,
			Group: GroupForPurpose(in.Match.Purpose), Band: band(s),
			Evidence: []string{"ua:family:" + in.Match.ID, "ip:verified"},
		}
	case tables.MatchFamilyUnverified:
		s := clamp(WUnverifiedBot + rateBonus(in.RatePM))
		return Result{
			Score: s, Family: in.Match.ID, Verified: false,
			Group: GroupForPurpose(in.Match.Purpose), Band: band(s),
			Evidence: []string{"ua:family:" + in.Match.ID, "ip:unverifiable"},
		}
	}

	// Layer 2 + 3: no declared identity.
	var (
		sum      int
		evidence []string
	)
	lua := strings.ToLower(in.UA)
	for _, tok := range rawToolTokens {
		if strings.Contains(lua, tok) {
			sum += WRawTool
			evidence = append(evidence, "ua:raw_tool")
			break
		}
	}
	if ipInPrefixes(in.IP, datacenterSeed) {
		sum += WDatacenter
		evidence = append(evidence, "ip:datacenter")
	}
	if _, ok := in.Headers["accept-language"]; !ok {
		sum += WNoAcceptLang
		evidence = append(evidence, "hdr:no_accept_language")
	}
	if _, ok := in.Headers["accept"]; !ok {
		sum += WNoAccept
		evidence = append(evidence, "hdr:no_accept")
	}
	if _, ok := in.Headers["referer"]; !ok {
		sum += WNoReferer
		evidence = append(evidence, "hdr:no_referer")
	}
	if b := rateBonus(in.RatePM); b > 0 {
		sum += b
		evidence = append(evidence, "rate:elevated")
	}

	s := clamp(sum)
	res := Result{Score: s, Family: "unknown", Band: band(s), Evidence: evidence}
	// family = argmax evidence if score > 60 else "unknown"; with no operator
	// evidence the family stays "unknown" but the group reflects automation.
	if s > 60 {
		res.Group = "unverified_automation"
	} else {
		res.Group = "unknown"
	}
	return res
}

func rateBonus(ratePM int) int {
	switch {
	case ratePM >= RateHighPerMin:
		return WRateHigh
	case ratePM >= RateMediumPerMin:
		return WRateMedium
	default:
		return 0
	}
}

func clamp(v int) int {
	if v < 0 {
		return 0
	}
	if v > 100 {
		return 100
	}
	return v
}

func band(s int) string {
	switch {
	case s < 20:
		return "human"
	case s < 60:
		return "unsure"
	case s < 85:
		return "likely_automation"
	default:
		return "confirmed"
	}
}

func ipInPrefixes(ip netip.Addr, prefixes []netip.Prefix) bool {
	if !ip.IsValid() {
		return false
	}
	for _, p := range prefixes {
		if p.Contains(ip) {
			return true
		}
	}
	return false
}
