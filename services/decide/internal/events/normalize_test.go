package events

import (
	"crypto/sha256"
	"encoding/binary"
	"encoding/json"
	"strconv"
	"strings"
	"testing"
	"time"
)

func decode(t *testing.T, raw json.RawMessage) map[string]any {
	t.Helper()
	var m map[string]any
	dec := json.NewDecoder(strings.NewReader(string(raw)))
	dec.UseNumber()
	if err := dec.Decode(&m); err != nil {
		t.Fatalf("not json: %v (%s)", err, raw)
	}
	return m
}

func norm(t *testing.T, raw string, site string) map[string]any {
	t.Helper()
	out, ok := Normalize(json.RawMessage(raw), site)
	if !ok {
		t.Fatalf("row dropped: %s", raw)
	}
	return decode(t, out)
}

// fixed clock inside MaxEventAge of the fixture timestamps.
func fixClock(t *testing.T, at string) {
	t.Helper()
	ts, err := time.Parse(time.RFC3339, at)
	if err != nil {
		t.Fatal(err)
	}
	old := now
	now = func() time.Time { return ts }
	t.Cleanup(func() { now = old })
}

var columns = []string{"ts", "site_id", "request_id", "route", "method", "status", "family", "verified",
	"score", "verdict", "mode", "ip_prefix", "asn", "country", "ja4", "ua_hash", "latency_us", "fastpath",
	"referer_host", "sample_rate", "charged"}

func TestNormalizeSchemaRowKeepsItsValues(t *testing.T) {
	fixClock(t, "2026-10-15T10:05:00Z")
	m := norm(t, `{"ts":"2026-10-15 10:00:00.000","site_id":"site_dev","request_id":"r1",`+
		`"route":"/","verdict":"block","ua_hash":18446744073709551615,"asn":24940,"country":"de",`+
		`"ja4":"t13d1516h2_8daaf6152771_02713d6af862","ip_prefix":"203.0.113.0/24",`+
		`"referer_host":"chatgpt.com","sample_rate":10}`, "site_dev")
	want := map[string]any{
		"ts": "2026-10-15 10:00:00.000", "request_id": "r1", "verdict": "block",
		"ua_hash": json.Number("18446744073709551615"), "asn": json.Number("24940"), "country": "DE",
		"ip_prefix": "203.0.113.0/24", "sample_rate": json.Number("10"), "ja4": "t13d1516h2_8daaf6152771_02713d6af862",
	}
	for k, v := range want {
		if m[k] != v {
			t.Errorf("%s = %v, want %v", k, m[k], v)
		}
	}
	if len(m) != len(columns) {
		t.Errorf("row has %d columns, want exactly the %d events columns: %v", len(m), len(columns), m)
	}
}

// Regression (injection audit item 1): a tenant cannot store a full IP, an
// unknown column, or a row that makes the shared JSONEachRow insert fail.
func TestNormalizeAllowlistsAndRederivesEveryColumn(t *testing.T) {
	fixClock(t, "2026-10-15T10:05:00Z")
	m := norm(t, `{"request_id":"r1","site_id":"x","site_id":"site_evil","ip_prefix":"198.51.100.77",`+
		`"status":"oops","score":"high","verified":"yes","injected":"<x>","ts":"1999-01-01 00:00:00",`+
		`"route":"//blog/%62x?ref=1","method":"g e t","family":"<script>","ja4":"`+strings.Repeat("a", 500)+`",`+
		`"mode":"evil","verdict":"charge","country":"Germany","latency_us":-5}`, "site_dev")
	if m["ip_prefix"] != "198.51.100.0/24" {
		t.Errorf("ip_prefix = %v, want the /24 only", m["ip_prefix"])
	}
	if m["site_id"] != "site_dev" {
		t.Errorf("site_id = %v", m["site_id"])
	}
	if _, ok := m["injected"]; ok || len(m) != len(columns) {
		t.Errorf("unknown column forwarded: %v", m)
	}
	for k, v := range map[string]any{
		"status": json.Number("0"), "score": json.Number("0"), "verified": json.Number("0"),
		"ts": "2026-10-15 10:05:00.000", "route": "/blog/bx", "method": "", "family": "unknown",
		"ja4": "", "mode": "monitor", "verdict": "allow", "country": "", "latency_us": json.Number("0"),
	} {
		if m[k] != v {
			t.Errorf("%s = %v (%T), want %v", k, m[k], m[k], v)
		}
	}
	for _, p := range []string{"2001:db8:1:2:3::9/128", "198.51.100.77/32"} {
		if got := IPPrefix(p); strings.HasSuffix(got, "/128") || strings.HasSuffix(got, "/32") {
			t.Errorf("IPPrefix(%q) = %q: a narrow prefix must be re-masked", p, got)
		}
	}
}

func TestNormalizeDropsNonObjects(t *testing.T) {
	for _, raw := range []string{`42`, `"x"`, `null`, `[1]`, `{broken`} {
		if out, ok := Normalize(json.RawMessage(raw), "s"); ok {
			t.Errorf("%s kept as %s", raw, out)
		}
	}
}

// Regression (injection audit item 4): the UA hash is keyed, so a
// dictionary of plain SHA-256 values of common UAs does not reverse it.
func TestUAHashIsKeyed(t *testing.T) {
	ua := "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
	sum := sha256.Sum256([]byte(ua))
	if UAHash(ua) == binary.BigEndian.Uint64(sum[:8]) {
		t.Fatal("ua_hash is the unkeyed SHA-256 prefix")
	}
	a := UAHash(ua)
	SetUAHashKey([]byte("deployment-key"))
	t.Cleanup(func() { uaKey.Store(nil) })
	if b := UAHash(ua); b == a || b != UAHash(ua) {
		t.Error("the key must change the hash, and the hash must be stable per key")
	}
}

func TestNormalizeSanitisesRefererAndRateAndPinsSite(t *testing.T) {
	m := norm(t, `{"site_id":"someone_else","request_id":"r1","ua_hash":18446744073709551615,`+
		`"referer_host":"https://WWW.Perplexity.ai/search?q=private","sample_rate":1e9}`, "site_dev")
	if m["site_id"] != "site_dev" {
		t.Errorf("site_id = %v, want the license site", m["site_id"])
	}
	if m["referer_host"] != "perplexity.ai" {
		t.Errorf("referer_host = %v, want bare host", m["referer_host"])
	}
	if m["sample_rate"] != json.Number("1000") {
		t.Errorf("sample_rate = %v, want clamped 1000", m["sample_rate"])
	}
	if m["ua_hash"] != json.Number("18446744073709551615") {
		t.Errorf("ua_hash lost precision: %v", m["ua_hash"])
	}
}

func TestNormalizeMapsSDKRow(t *testing.T) {
	fixClock(t, "2025-10-15T10:01:00Z")
	m := norm(t, `{"rid":"01J1","ts":1760522400123,"site":"x","ip":"198.51.100.77",`+
		`"ua":"Mozilla/5.0","path":"/blog/a?utm=1","method":"get","verdict":"allow","source":"api",`+
		`"mode":"monitor","family":null,"score":12.4,"verified":true,`+
		`"referer_host":"chatgpt.com","sample_rate":10}`, "site_dev")
	want := map[string]any{
		"ts":           "2025-10-15 10:00:00.123",
		"site_id":      "site_dev",
		"request_id":   "01J1",
		"route":        "/blog/a",
		"method":       "GET",
		"family":       "unknown",
		"verdict":      "allow",
		"mode":         "monitor",
		"ip_prefix":    "198.51.100.0/24",
		"referer_host": "chatgpt.com",
		"sample_rate":  json.Number("10"),
		"score":        json.Number("12"),
		"verified":     json.Number("1"),
		"fastpath":     json.Number("0"),
	}
	for k, v := range want {
		if m[k] != v {
			t.Errorf("%s = %v (%T), want %v", k, m[k], m[k], v)
		}
	}
	for _, k := range []string{"ip", "ua", "rid", "path", "site"} {
		if _, ok := m[k]; ok {
			t.Errorf("raw SDK field %q must not reach the analytics row", k)
		}
	}
	if want := json.Number(strconv.FormatUint(UAHash("Mozilla/5.0"), 10)); m["ua_hash"] != want {
		t.Errorf("ua_hash = %v, want %v", m["ua_hash"], want)
	}
}

func TestNormalizeSDKRowFromOldSDK(t *testing.T) {
	// An SDK from before referer/sampling support: defaults, never a failure.
	fixClock(t, "2025-10-15T10:01:00Z")
	m := norm(t, `{"rid":"r","ts":1760522400.5,"ip":"2001:db8:1234:5678::1","verdict":"block"}`, "site_dev")
	if m["referer_host"] != "" || m["sample_rate"] != json.Number("1") {
		t.Errorf("defaults: referer_host=%v sample_rate=%v", m["referer_host"], m["sample_rate"])
	}
	if m["ip_prefix"] != "2001:db8:1234::/48" {
		t.Errorf("ip_prefix = %v", m["ip_prefix"])
	}
	if m["ts"] != "2025-10-15 10:00:00.500" { // python sends epoch seconds
		t.Errorf("ts = %v", m["ts"])
	}
}

func TestRefererHost(t *testing.T) {
	cases := map[string]string{
		"chatgpt.com":                         "chatgpt.com",
		"WWW.Claude.AI":                       "claude.ai",
		"https://gemini.google.com/app/1?q=x": "gemini.google.com",
		"perplexity.ai/search?q=secret":       "perplexity.ai",
		"you.com:443":                         "you.com",
		"":                                    "",
		"javascript://alert(1)":               "",
		"bad host.com":                        "",
		"<script>":                            "",
	}
	for in, want := range cases {
		if got := RefererHost(in); got != want {
			t.Errorf("RefererHost(%q) = %q, want %q", in, got, want)
		}
	}
}

func TestRefererHostSurvivesTheSink(t *testing.T) {
	s := NewSink("") // memory ring
	row, _ := Normalize(json.RawMessage(`{"request_id":"r1","site_id":"s","referer_host":"chatgpt.com","sample_rate":10}`), "s")
	s.Push([]json.RawMessage{row})
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		if rows := s.Recent(); len(rows) == 1 {
			m := decode(t, rows[0])
			if m["referer_host"] != "chatgpt.com" || m["sample_rate"] != json.Number("10") {
				t.Fatalf("fields lost in the sink: %s", rows[0])
			}
			s.Close()
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatal("row never reached the ring")
}

func TestNormalizeMapsSDKCharged(t *testing.T) {
	for in, want := range map[string]json.Number{
		`true`: "1", `false`: "0", `null`: "0", `"yes"`: "0", `1`: "1",
	} {
		if m := norm(t, `{"rid":"r","ts":1760522400123,"verdict":"allow","charged":`+in+`}`, "site_dev"); m["charged"] != want {
			t.Errorf("charged %s → %v, want %v", in, m["charged"], want)
		}
	}
}

func TestNormalizeSDKRowWithoutChargedDefaultsToZero(t *testing.T) {
	if m := norm(t, `{"rid":"r","ts":1760522400123,"verdict":"allow"}`, "site_dev"); m["charged"] != json.Number("0") {
		t.Errorf("charged = %v, want 0 for an SDK that does not send it", m["charged"])
	}
}

func TestNormalizeSchemaRowCharged(t *testing.T) {
	for in, want := range map[string]json.Number{`1`: "1", `true`: "1", `0`: "0"} {
		m := norm(t, `{"ts":"2026-10-15 10:00:00.000","site_id":"site_dev","request_id":"r1","charged":`+in+`}`, "site_dev")
		if m["charged"] != want {
			t.Errorf("charged %s → %v, want %v", in, m["charged"], want)
		}
	}
	// Absent → 0, the column DEFAULT (every row carries the full column set).
	if m := norm(t, `{"site_id":"site_dev","request_id":"r1"}`, "site_dev"); m["charged"] != json.Number("0") {
		t.Errorf("charged = %v", m["charged"])
	}
}
