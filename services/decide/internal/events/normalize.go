package events

// Row normalisation for POST /v1/events.
//
// Two producers post events:
//
//   - The lab simulator (and any producer that already speaks the schema)
//     posts rows shaped exactly like the ClickHouse `events` columns
//     (infra/clickhouse/*.sql). Those pass through byte-for-byte, except that
//     site_id is pinned to the license and referer_host / sample_rate are
//     sanitised (see below).
//   - The SDKs (node, python, go) post `{"events":[...]}` with their own
//     compact row: rid, ts (epoch ms or s), ip, ua, path, verdict, ... Those
//     are mapped onto the column shape here, so the raw IP and User-Agent
//     never reach the analytics store (only the /24 or /48 prefix and a
//     64-bit UA hash do).
//
// Privacy guard on both shapes: referer_host is reduced to a bare lowercased
// host (no scheme, port, path or query, leading "www." stripped) even if a
// producer sends a full URL; sample_rate is clamped to 1..1000. A boolean
// `charged` (pay-per-crawl, infra/clickhouse/005_charged.sql) becomes the
// UInt8 the column holds; rows without it get the column DEFAULT 0.

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/json"
	"math"
	"net"
	"net/url"
	"strings"
	"time"
)

// MaxSampleRate bounds the per-row weight a producer may claim.
const MaxSampleRate = 1000

// Normalize maps one posted event to a ClickHouse `events` row. site, when
// non-empty, is the authenticated license's site and always wins over any
// site the row claims. Rows that are not JSON objects are returned unchanged
// (ClickHouse rejects or skips them as before).
func Normalize(raw json.RawMessage, site string) json.RawMessage {
	var row map[string]any
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber() // keep UInt64 values (ua_hash) exact through a re-encode
	if err := dec.Decode(&row); err != nil || row == nil {
		return raw
	}
	_, hasRID := row["rid"]
	_, hasRequestID := row["request_id"]
	if hasRID && !hasRequestID {
		row = fromSDK(row)
	} else if !sanitizeInPlace(row, site) {
		return raw // already schema-shaped and clean: forward verbatim
	}
	if site != "" {
		row["site_id"] = site
	}
	out, err := json.Marshal(row)
	if err != nil {
		return raw
	}
	return out
}

// sanitizeInPlace cleans referer_host / sample_rate and reports whether it
// changed anything (including a site_id that differs from site).
func sanitizeInPlace(row map[string]any, site string) bool {
	changed := false
	if site != "" {
		if s, _ := row["site_id"].(string); s != site {
			changed = true
		}
	}
	if v, ok := row["referer_host"]; ok {
		s, _ := v.(string)
		clean := RefererHost(s)
		if clean != s || v == nil {
			row["referer_host"] = clean
			changed = true
		}
	}
	if v, ok := row["charged"]; ok {
		if _, isNum := v.(json.Number); !isNum {
			row["charged"] = truthyFlag(v)
			changed = true
		}
	}
	if v, ok := row["sample_rate"]; ok {
		rate := clampRate(v)
		if f, isNum := toFloat(v); !isNum || f != float64(rate) {
			row["sample_rate"] = rate
			changed = true
		}
	}
	return changed
}

// truthyFlag maps a JSON flag onto a UInt8 column: true (or a non-zero
// number) → 1, anything else (false, null, a string, absent) → 0.
func truthyFlag(v any) uint8 {
	switch b := v.(type) {
	case bool:
		if b {
			return 1
		}
	case json.Number, float64:
		if f, _ := toFloat(b); f != 0 && !math.IsNaN(f) {
			return 1
		}
	}
	return 0
}

// toFloat reads a JSON number decoded with UseNumber (or a plain float64).
func toFloat(v any) (float64, bool) {
	switch n := v.(type) {
	case json.Number:
		f, err := n.Float64()
		return f, err == nil
	case float64:
		return n, true
	}
	return 0, false
}

func clampRate(v any) int {
	f, ok := toFloat(v)
	if !ok || math.IsNaN(f) || f < 1 {
		return 1
	}
	if f > MaxSampleRate {
		return MaxSampleRate
	}
	return int(f)
}

// RefererHost reduces a referer value (a bare host or, defensively, a full
// URL) to a lowercased host without port or leading "www.". Anything that
// does not look like a host yields "".
func RefererHost(v string) string {
	v = strings.TrimSpace(v)
	if v == "" || len(v) > 4096 {
		return ""
	}
	host := v
	if strings.Contains(v, "://") {
		u, err := url.Parse(v)
		if err != nil || (u.Scheme != "http" && u.Scheme != "https") {
			return ""
		}
		host = u.Hostname()
	} else {
		if i := strings.IndexAny(host, "/?#"); i >= 0 {
			host = host[:i]
		}
		if h, _, err := net.SplitHostPort(host); err == nil {
			host = h
		}
	}
	host = strings.TrimSuffix(strings.ToLower(host), ".")
	host = strings.TrimPrefix(host, "www.")
	if host == "" || len(host) > 253 {
		return ""
	}
	for _, c := range host {
		if !(c >= 'a' && c <= 'z' || c >= '0' && c <= '9' || c == '.' || c == '-' || c == ':') {
			return ""
		}
	}
	return host
}

// fromSDK maps an SDK event row onto the `events` columns.
func fromSDK(in map[string]any) map[string]any {
	str := func(k string) string { s, _ := in[k].(string); return s }
	num := func(k string) (float64, bool) { return toFloat(in[k]) }
	truthy := func(k string) uint8 {
		if b, _ := in[k].(bool); b {
			return 1
		}
		return 0
	}

	route := str("path")
	if i := strings.IndexAny(route, "?#"); i >= 0 {
		route = route[:i]
	}
	if route == "" {
		route = "/"
	}
	family := str("family")
	if family == "" {
		family = "unknown"
	}
	var score uint8
	if f, ok := num("score"); ok && !math.IsNaN(f) {
		score = uint8(math.Max(0, math.Min(100, math.Round(f))))
	}
	fastpath := uint8(0)
	if str("source") == "fastpath" {
		fastpath = 1
	}
	out := map[string]any{
		"ts":           sdkTimestamp(in["ts"]),
		"site_id":      str("site"),
		"request_id":   str("rid"),
		"route":        route,
		"method":       strings.ToUpper(str("method")),
		"family":       family,
		"verified":     truthy("verified"),
		"score":        score,
		"verdict":      str("verdict"),
		"mode":         str("mode"),
		"ip_prefix":    IPPrefix(str("ip")),
		"ua_hash":      UAHash(str("ua")),
		"fastpath":     fastpath,
		"referer_host": RefererHost(str("referer_host")),
		"sample_rate":  clampRate(in["sample_rate"]),
		"charged":      truthyFlag(in["charged"]),
	}
	if f, ok := num("status"); ok && f >= 0 && f < 1000 {
		out["status"] = int(f)
	}
	if out["verdict"] == "" {
		out["verdict"] = "allow"
	}
	return out
}

// sdkTimestamp turns epoch ms (node) or epoch seconds (python) into the
// ClickHouse DateTime64(3) text form; anything else becomes "now".
func sdkTimestamp(v any) string {
	t := time.Now().UTC()
	if f, ok := toFloat(v); ok && f > 0 && !math.IsInf(f, 0) {
		if f < 1e11 { // seconds (covers dates up to the year 5138)
			f *= 1000
		}
		t = time.UnixMilli(int64(f)).UTC()
	}
	return t.Format("2006-01-02 15:04:05.000")
}

// IPPrefix keeps a /24 (IPv4) or /48 (IPv6) network, never the address.
func IPPrefix(ip string) string {
	addr := net.ParseIP(strings.TrimSpace(ip))
	if addr == nil {
		return ""
	}
	if v4 := addr.To4(); v4 != nil {
		return (&net.IPNet{IP: v4.Mask(net.CIDRMask(24, 32)), Mask: net.CIDRMask(24, 32)}).String()
	}
	return (&net.IPNet{IP: addr.Mask(net.CIDRMask(48, 128)), Mask: net.CIDRMask(48, 128)}).String()
}

// UAHash is the first 8 bytes of SHA-256(ua), the same hash the simulator
// writes, so rows from either producer group together.
func UAHash(ua string) uint64 {
	if ua == "" {
		return 0
	}
	sum := sha256.Sum256([]byte(ua))
	return binary.BigEndian.Uint64(sum[:8])
}
