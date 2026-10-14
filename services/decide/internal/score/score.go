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
