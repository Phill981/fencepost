package events

// Row normalisation for POST /v1/events.
//
// Two producers post events:
//
//   - The lab simulator (and any producer that already speaks the schema)
//     posts rows shaped like the ClickHouse `events` columns
//     (infra/clickhouse/*.sql).
//   - The SDKs (node, python, go) post `{"events":[...]}` with their own
//     compact row: rid, ts (epoch ms or s), ip, ua, path, verdict, ... The raw
//     IP and User-Agent never reach the analytics store (only the /24 or /48
//     prefix and a keyed 64-bit UA hash do).
//
// Both shapes are untrusted input from a tenant and go through the same
// column allowlist: every row is decoded, every column re-derived and
// range-checked, and the row re-encoded with exactly the `events` columns.
// Nothing is forwarded verbatim, so a tenant can neither store a full IP in
// ip_prefix or an unknown column, nor make the shared multi-tenant
// JSONEachRow insert fail for every other tenant in the batch (a duplicate
// key, a mistyped column, a non-object row, or timestamps spread over more
// partitions than one INSERT may touch). Rows that are not JSON objects are
// dropped.
//
// Specifically: site_id is the license's site; ip_prefix is recomputed
// (IPPrefix) from whatever address or prefix was sent; ua_hash is the keyed
// UAHash of a raw "ua" when one is sent (a schema row's numeric ua_hash is an
// opaque per-tenant value, kept); ts outside [now-MaxEventAge, now+5 min] is
// replaced by now; referer_host is a bare host; sample_rate is clamped to
// 1..1000; strings are length-capped and enumerations (verdict, mode,
// method, country) validated.
//
// Shared reputation never reads these rows (see evidence.go): their score,
// verdict and sample_rate are whatever the tenant claims.

import (
	"bytes"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/binary"
	"encoding/json"
	"math"
	"net"
	"net/netip"
	"net/url"
	"strconv"
	"strings"
	"sync/atomic"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
)

// MaxSampleRate bounds the per-row weight a producer may claim.
const MaxSampleRate = 1000

// MaxEventAge bounds how old an event's timestamp may be; older (and
// future) timestamps become "now". ClickHouse partitions events by day and
// refuses an INSERT that touches more than 100 partitions, so one tenant's
// scattered timestamps could otherwise fail the whole shared batch.
const MaxEventAge = 48 * time.Hour

// Row is one ClickHouse `events` row, exactly the columns of
// infra/clickhouse/001_events.sql + 002_referer.sql + 005_charged.sql.
type Row struct {
	TS          string `json:"ts"`
	SiteID      string `json:"site_id"`
	RequestID   string `json:"request_id"`
	Route       string `json:"route"`
	Method      string `json:"method"`
	Status      uint16 `json:"status"`
	Family      string `json:"family"`
	Verified    uint8  `json:"verified"`
	Score       uint8  `json:"score"`
	Verdict     string `json:"verdict"`
	Mode        string `json:"mode"`
	IPPrefix    string `json:"ip_prefix"`
	ASN         uint32 `json:"asn"`
	Country     string `json:"country"`
	JA4         string `json:"ja4"`
	UAHash      uint64 `json:"ua_hash"`
	LatencyUS   uint32 `json:"latency_us"`
	Fastpath    uint8  `json:"fastpath"`
	RefererHost string `json:"referer_host"`
	SampleRate  uint16 `json:"sample_rate"`
	Charged     uint8  `json:"charged"`
}

var now = time.Now // tests

// Normalize maps one posted event to a clean ClickHouse `events` row. site,
// when non-empty, is the authenticated license's site and always wins over
// any site the row claims. ok is false for rows that are not JSON objects
// (they are dropped).
func Normalize(raw json.RawMessage, site string) (json.RawMessage, bool) {
	var in map[string]any
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber() // keep UInt64 values (ua_hash) exact
	if err := dec.Decode(&in); err != nil || in == nil {
		return nil, false
	}
	row := normalizeRow(in, site)
	out, err := json.Marshal(row)
	if err != nil {
		return nil, false
	}
	return out, true
}

func normalizeRow(in map[string]any, site string) Row {
	str := func(k string) string { s, _ := in[k].(string); return s }
	first := func(keys ...string) string {
		for _, k := range keys {
			if s := str(k); s != "" {
				return s
			}
		}
		return ""
	}
	_, sdk := in["rid"]
	if _, schema := in["request_id"]; schema {
		sdk = false
	}

	r := Row{
		TS:          eventTime(in["ts"]),
		SiteID:      site,
		RequestID:   capString(first("request_id", "rid"), 64),
		Method:      method(str("method")),
		Family:      family(str("family")),
		Verified:    flag(in["verified"]),
		Verdict:     verdict(str("verdict")),
		Mode:        mode(str("mode")),
		Country:     country(str("country")),
		RefererHost: RefererHost(str("referer_host")),
		SampleRate:  uint16(clampRate(in["sample_rate"])),
		Charged:     flag(in["charged"]),
		ASN:         uint32(clampUint(in["asn"], math.MaxUint32)),
		LatencyUS:   uint32(clampUint(in["latency_us"], math.MaxUint32)),
	}
	if r.SiteID == "" {
		r.SiteID = capString(first("site_id", "site"), 64)
	}
	if f, ok := toFloat(in["score"]); ok && !math.IsNaN(f) {
		r.Score = uint8(math.Max(0, math.Min(100, math.Round(f))))
	}
	if f, ok := toFloat(in["status"]); ok && f >= 0 && f < 1000 {
		r.Status = uint16(f)
	}
	if fp := str("ja4"); ja4.Valid(fp) {
		r.JA4 = fp
	}
	route := first("route", "path")
	if route == "" {
		route = "/"
	}
	r.Route = capString(policy.NormalizePath(route), 1024)

	if sdk {
		r.IPPrefix = IPPrefix(str("ip"))
		if str("source") == "fastpath" {
			r.Fastpath = 1
		}
	} else {
		r.IPPrefix = IPPrefix(first("ip_prefix", "ip"))
		r.Fastpath = flag(in["fastpath"])
	}
	if ua, ok := in["ua"].(string); ok {
		r.UAHash = UAHash(ua)
	} else if n, ok := in["ua_hash"].(json.Number); ok {
		r.UAHash, _ = strconv.ParseUint(n.String(), 10, 64)
	}
	return r
}

func capString(s string, n int) string {
	s = strings.Map(func(r rune) rune {
		if r < 0x20 || r == 0x7f {
			return -1
		}
		return r
	}, s)
	if len(s) > n {
		s = s[:n]
	}
	return s
}

func method(m string) string {
	m = strings.ToUpper(m)
	if m == "" || len(m) > 16 {
		return ""
	}
	for i := 0; i < len(m); i++ {
		if m[i] < 'A' || m[i] > 'Z' {
			return ""
		}
	}
	return m
}

func family(f string) string {
	f = strings.ToLower(strings.TrimSpace(f))
	if f == "" || len(f) > 128 {
		return "unknown"
	}
	for i := 0; i < len(f); i++ {
		c := f[i]
		if !(c >= 'a' && c <= 'z' || c >= '0' && c <= '9' || strings.IndexByte(":_.-", c) >= 0) {
			return "unknown"
		}
	}
	return f
}

func verdict(v string) string {
	switch v {
	case "allow", "limit", "cache", "tarpit", "block":
		return v
	}
	return "allow"
}

func mode(m string) string {
	if m == "enforce" {
		return m
	}
	return "monitor"
}

func country(c string) string {
	c = strings.ToUpper(c)
	if len(c) == 2 && c[0] >= 'A' && c[0] <= 'Z' && c[1] >= 'A' && c[1] <= 'Z' {
		return c
	}
	return ""
}

// flag maps a JSON flag onto a UInt8 column: true (or a non-zero number) →
// 1, anything else (false, null, a string, absent) → 0.
func flag(v any) uint8 {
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

func clampUint(v any, max float64) float64 {
	f, ok := toFloat(v)
	if !ok || math.IsNaN(f) || f < 0 {
		return 0
	}
	return math.Min(math.Floor(f), max)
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

const chTime = "2006-01-02 15:04:05.000"

// eventTime turns epoch ms (node), epoch seconds (python) or a ClickHouse
// DateTime64 text into the DateTime64(3) text form; anything unparsable or
// outside [now-MaxEventAge, now+5 min] becomes "now".
func eventTime(v any) string {
	cur := now().UTC()
	t := cur
	if f, ok := toFloat(v); ok && f > 0 && !math.IsInf(f, 0) {
		if f < 1e11 { // seconds (covers dates up to the year 5138)
			f *= 1000
		}
		t = time.UnixMilli(int64(f)).UTC()
	} else if s, ok := v.(string); ok {
		for _, layout := range []string{chTime, "2006-01-02 15:04:05", time.RFC3339Nano} {
			if p, err := time.Parse(layout, s); err == nil {
				t = p.UTC()
				break
			}
		}
	}
	if t.Before(cur.Add(-MaxEventAge)) || t.After(cur.Add(5*time.Minute)) {
		t = cur
	}
	return t.Format(chTime)
}

// IPPrefix keeps a /24 (IPv4) or /48 (IPv6) network, never the address. It
// accepts an address or a prefix ("198.51.100.0/24", "2001:db8::/32"); a
// prefix is re-masked, so a narrower one (a /32) cannot smuggle an address
// through. "" for anything else.
func IPPrefix(ip string) string {
	ip = strings.TrimSpace(ip)
	addr, err := netip.ParseAddr(ip)
	if err != nil {
		p, perr := netip.ParsePrefix(ip)
		if perr != nil {
			return ""
		}
		addr = p.Addr()
	}
	return PrefixOf(addr)
}

// PrefixOf is IPPrefix for a parsed address ("" when invalid).
func PrefixOf(addr netip.Addr) string {
	if !addr.IsValid() {
		return ""
	}
	addr = addr.Unmap()
	bits := 48
	if addr.Is4() {
		bits = 24
	}
	p, err := addr.Prefix(bits)
	if err != nil {
		return ""
	}
	return p.String()
}

var uaKey atomic.Pointer[[]byte]

// SetUAHashKey sets the deployment's UA hash key (cmd/decide: UA_HASH_KEY,
// else derived from the JWT secret). It must stay stable for a deployment,
// or distinct-UA counts split at the change.
func SetUAHashKey(key []byte) {
	k := append([]byte(nil), key...)
	uaKey.Store(&k)
}

// defaultUAKey is used until SetUAHashKey runs (tests, tools).
var defaultUAKey = []byte("fencepost/ua-hash/v1")

// UAHash is the first 8 bytes of HMAC-SHA-256(key, ua). Keyed, so the
// analytics store cannot be reversed with a dictionary of common User-Agent
// strings by anyone without the deployment's key; it is a pseudonym, not
// anonymous (whoever holds the key can test a guess). 0 for an empty UA.
func UAHash(ua string) uint64 {
	if ua == "" {
		return 0
	}
	key := defaultUAKey
	if k := uaKey.Load(); k != nil {
		key = *k
	}
	m := hmac.New(sha256.New, key)
	m.Write([]byte(ua))
	return binary.BigEndian.Uint64(m.Sum(nil)[:8])
}
