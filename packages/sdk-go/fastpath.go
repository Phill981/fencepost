package fencepost

import (
	"net/netip"
	"regexp"
	"slices"
	"strings"
)

// rawToolRE matches automation tools that identify themselves honestly.
var rawToolRE = regexp.MustCompile(`(?i)\b(python-requests|python-urllib|curl|libcurl|wget|go-http-client|scrapy|aiohttp|httpie)\b`)

type compiledFamily struct {
	id       string
	purpose  string
	tokens   []string // lowercased
	byIP     bool
	prefixes []netip.Prefix
}

// compiledTables is the tables document with CIDRs parsed once.
type compiledTables struct {
	version  string
	families []compiledFamily
	engines  [][]string // lowercased ua tokens per search engine
}

func lowerTokens(in []string) []string {
	out := make([]string, 0, len(in))
	for _, t := range in {
		if t != "" {
			out = append(out, strings.ToLower(t))
		}
	}
	return out
}

func compileTables(t *Tables) *compiledTables {
	if t == nil {
		return nil
	}
	ct := &compiledTables{version: t.Version}
	for _, f := range t.Families {
		ct.families = append(ct.families, compiledFamily{
			id:       f.ID,
			purpose:  f.Purpose,
			tokens:   lowerTokens(f.UATokens),
			byIP:     len(f.Verify) == 0 || slices.Contains(f.Verify, "ip"),
			prefixes: compilePrefixes(f.IPRanges),
		})
	}
	for _, e := range t.SearchEngines {
		ct.engines = append(ct.engines, lowerTokens(e.UATokens))
	}
	return ct
}

func containsAny(s string, tokens []string) bool {
	for _, t := range tokens {
		if strings.Contains(s, t) {
			return true
		}
	}
	return false
}

func familyVerdict(p *Policy, id, purpose string) Verdict {
	if p == nil {
		return ""
	}
	if v, ok := p.Families[id]; ok && v.valid() {
		return v
	}
	if purpose != "" {
		if v, ok := p.Purposes[purpose]; ok && v.valid() {
			return v
		}
	}
	if p.DefaultFamily.valid() {
		return p.DefaultFamily
	}
	return ""
}

// fastPath is behaviour 2: a confident local verdict, or ok=false to defer
// to the decide API. Confident means a UA token match with the source IP
// inside the family's published ranges, or a raw-tool UA — and a policy
// entry for it. A token match from outside the ranges is an impersonator
// candidate and always defers. A UA naming a search engine always defers:
// some operators are both an AI family and a search engine (Bingbot,
// Applebot) and the API resolves that tie in the search engine's favour.
func fastPath(f Features, t *compiledTables, p *Policy) (info verdictInfo, ok bool) {
	defer func() {
		if recover() != nil {
			info, ok = verdictInfo{}, false
		}
	}()
	if f.UA == "" {
		return verdictInfo{}, false
	}
	if rawToolRE.MatchString(f.UA) {
		if p != nil && p.RawTools.valid() {
			// Self-identified, but no operator vouches for it: not verified.
			return verdictInfo{Verdict: p.RawTools, Family: "raw-tool", Verified: false, Reason: "fastpath:raw-tool"}, true
		}
		return verdictInfo{}, false
	}
	if t == nil {
		return verdictInfo{}, false
	}
	ua := strings.ToLower(f.UA)
	for _, engine := range t.engines {
		if containsAny(ua, engine) {
			return verdictInfo{}, false
		}
	}
	for _, fam := range t.families {
		if len(fam.tokens) == 0 || !containsAny(ua, fam.tokens) {
			continue
		}
		if fam.byIP && addrInPrefixes(f.IP, fam.prefixes) {
			if v := familyVerdict(p, fam.id, fam.purpose); v != "" {
				return verdictInfo{Verdict: v, Family: fam.id, Verified: true, Reason: "fastpath:" + fam.id}, true
			}
		}
		// Token matched but not verified locally: impersonator candidate,
		// no ranges, or no policy entry. The API decides.
		return verdictInfo{}, false
	}
	return verdictInfo{}, false
}
