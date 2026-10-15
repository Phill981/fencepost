package fencepost

import (
	"encoding/json"
	"regexp"
	"slices"
	"strings"
)

// Pay-per-crawl (beta) on the SDK side.
//
// The decision API answers a charge decision with additive fields: a
// `headers` map to set on the response (crawler-price on a 402,
// crawler-charged on a charged allow, crawler-error for a wrong exact
// price), a plain-text `body` for the 402 and `charged: true` on a charged
// allow. Those fields come from the network, so they are never applied
// blindly:
//
//   - header names must match DecideHeaderNamePattern (crawler-*, the only
//     names the decision API documents); Set-Cookie, Location, Content-Type,
//     anything with CR/LF or other punctuation is dropped;
//   - values must be at most MaxDecideHeaderValue characters of printable
//     ASCII (space and tab allowed, no CR, LF or NUL);
//   - at most MaxDecideHeaders headers are kept;
//   - the body must be at most MaxDecideBodyBytes bytes without NUL,
//     otherwise the SDK's default text is used.
const (
	// DecideHeaderNamePattern is the allowlist for header names taken from a
	// decide response (matched against the lower-cased name).
	DecideHeaderNamePattern = `^crawler-[a-z0-9-]{1,48}$`
	MaxDecideHeaders        = 8
	MaxDecideHeaderValue    = 256
	MaxDecideBodyBytes      = 2048
)

// PriceRequestHeaders are the request headers a paying crawler sends; they
// are forwarded verbatim in hdr.
var PriceRequestHeaders = []string{"crawler-max-price", "crawler-exact-price"}

var decideHeaderNameRE = regexp.MustCompile(DecideHeaderNamePattern)

func safeHeaderValue(v string) bool {
	for i := 0; i < len(v); i++ {
		b := v[i]
		if b != '\t' && (b < 0x20 || b > 0x7e) {
			return false
		}
	}
	return true
}

// safeDecideHeaders reduces the decide `headers` map to the allowlist
// (lower-case names). raw is kept as json.RawMessage so a malformed map never
// fails the whole decide response. Map order is random in Go, so when more
// than MaxDecideHeaders entries are valid the names are taken sorted.
func safeDecideHeaders(raw json.RawMessage) map[string]string {
	if len(raw) == 0 {
		return nil
	}
	var m map[string]any
	if json.Unmarshal(raw, &m) != nil {
		return nil
	}
	names := make([]string, 0, len(m))
	for k := range m {
		names = append(names, k)
	}
	slices.Sort(names)
	var out map[string]string
	for _, name := range names {
		if len(out) >= MaxDecideHeaders {
			break
		}
		v, ok := m[name].(string)
		if !ok {
			continue
		}
		key := strings.ToLower(name)
		if !decideHeaderNameRE.MatchString(key) {
			continue
		}
		v = strings.TrimSpace(v)
		if v == "" || len(v) > MaxDecideHeaderValue || !safeHeaderValue(v) {
			continue
		}
		if out == nil {
			out = map[string]string{}
		}
		out[key] = v
	}
	return out
}

// safeDecideBody returns decide's body, or "" when it is too long or unsafe.
func safeDecideBody(body string) string {
	if body == "" || len(body) > MaxDecideBodyBytes || strings.IndexByte(body, 0) >= 0 {
		return ""
	}
	return body
}

// isChargeResponse: a pay-per-crawl decision, never cached whatever its ttl
// says (decide sends ttl 0 anyway): every request is priced and ledgered.
func isChargeResponse(dr decideResponse, headers map[string]string) bool {
	return (len(dr.Charge) > 0 && string(dr.Charge) != "null") || dr.Charged != nil ||
		dr.Status == 402 || len(headers) > 0
}
