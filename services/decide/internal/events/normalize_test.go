package events

import (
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

func TestNormalizeSchemaRowPassesThroughVerbatim(t *testing.T) {
	raw := json.RawMessage(`{"ts":"2026-10-15 10:00:00.000","site_id":"site_dev","request_id":"r1",` +
		`"route":"/","verdict":"allow","ua_hash":18446744073709551615,` +
		`"referer_host":"chatgpt.com","sample_rate":10}`)
	out := Normalize(raw, "site_dev")
	if string(out) != string(raw) {
		t.Fatalf("clean schema row must be forwarded byte-for-byte\n got %s\nwant %s", out, raw)
	}
}

func TestNormalizeSchemaRowWithoutNewFieldsStillPasses(t *testing.T) {
	raw := json.RawMessage(`{"ts":"2026-10-15 10:00:00.000","site_id":"site_dev","request_id":"r1"}`)
	if out := Normalize(raw, "site_dev"); string(out) != string(raw) {
		t.Fatalf("old producer row changed: %s", out)
	}
}

func TestNormalizeSanitisesRefererAndRateAndPinsSite(t *testing.T) {
	raw := json.RawMessage(`{"site_id":"someone_else","request_id":"r1","ua_hash":18446744073709551615,` +
		`"referer_host":"https://WWW.Perplexity.ai/search?q=private","sample_rate":1e9}`)
	m := decode(t, Normalize(raw, "site_dev"))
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
	raw := json.RawMessage(`{"rid":"01J1","ts":1760522400123,"site":"x","ip":"198.51.100.77",` +
		`"ua":"Mozilla/5.0","path":"/blog/a?utm=1","method":"get","verdict":"allow","source":"api",` +
		`"mode":"monitor","family":null,"score":12.4,"verified":true,` +
		`"referer_host":"chatgpt.com","sample_rate":10}`)
	m := decode(t, Normalize(raw, "site_dev"))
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
	raw := json.RawMessage(`{"rid":"r","ts":1760522400.5,"ip":"2001:db8:1234:5678::1","verdict":"block"}`)
	m := decode(t, Normalize(raw, "site_dev"))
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

func TestNormalizeLeavesNonObjectsAlone(t *testing.T) {
	for _, raw := range []string{`42`, `"x"`, `null`, `[1]`} {
		if out := Normalize(json.RawMessage(raw), "s"); string(out) != raw {
			t.Errorf("%s changed to %s", raw, out)
		}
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
	s.Push([]json.RawMessage{Normalize(json.RawMessage(
		`{"request_id":"r1","site_id":"s","referer_host":"chatgpt.com","sample_rate":10}`), "s")})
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
		raw := json.RawMessage(`{"rid":"r","ts":1760522400123,"verdict":"allow","charged":` + in + `}`)
		if m := decode(t, Normalize(raw, "site_dev")); m["charged"] != want {
			t.Errorf("charged %s → %v, want %v", in, m["charged"], want)
		}
	}
}

func TestNormalizeSDKRowWithoutChargedDefaultsToZero(t *testing.T) {
	raw := json.RawMessage(`{"rid":"r","ts":1760522400123,"verdict":"allow"}`)
	if m := decode(t, Normalize(raw, "site_dev")); m["charged"] != json.Number("0") {
		t.Errorf("charged = %v, want 0 for an SDK that does not send it", m["charged"])
	}
}

func TestNormalizeSchemaRowCharged(t *testing.T) {
	// Numeric charged already matches the column: forwarded byte-for-byte.
	raw := json.RawMessage(`{"ts":"2026-10-15 10:00:00.000","site_id":"site_dev","request_id":"r1","charged":1}`)
	if out := Normalize(raw, "site_dev"); string(out) != string(raw) {
		t.Fatalf("numeric charged row changed: %s", out)
	}
	// A boolean is coerced to the UInt8 the column holds.
	raw = json.RawMessage(`{"ts":"2026-10-15 10:00:00.000","site_id":"site_dev","request_id":"r1","charged":true}`)
	if m := decode(t, Normalize(raw, "site_dev")); m["charged"] != json.Number("1") {
		t.Errorf("charged = %v, want 1", m["charged"])
	}
	// Absent stays absent (ClickHouse fills DEFAULT 0; old tables skip it).
	raw = json.RawMessage(`{"ts":"2026-10-15 10:00:00.000","site_id":"site_dev","request_id":"r1"}`)
	if m := decode(t, Normalize(raw, "site_dev")); m["charged"] != nil {
		t.Errorf("charged invented on a schema row: %v", m["charged"])
	}
}
