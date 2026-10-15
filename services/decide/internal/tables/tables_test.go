package tables

import (
	"net/netip"
	"os"
	"path/filepath"
	"testing"
)

func mustEmbedded(t *testing.T) *Tables {
	t.Helper()
	tb, err := Parse(embeddedFixture)
	if err != nil {
		t.Fatalf("embedded fixture does not parse: %v", err)
	}
	return tb
}

func TestEmbeddedFixtureLoads(t *testing.T) {
	tb := mustEmbedded(t)
	if tb.Version != "v2026.10.14.1" {
		t.Errorf("version = %q", tb.Version)
	}
	if len(tb.Families) < 10 {
		t.Errorf("families = %d, want >= 10", len(tb.Families))
	}
	if len(tb.SearchEngines) < 4 {
		t.Errorf("search engines = %d, want >= 4", len(tb.SearchEngines))
	}
}

func TestLookupVerifiedFamily(t *testing.T) {
	tb := mustEmbedded(t)
	m := tb.Lookup("Mozilla/5.0 (compatible; GPTBot/1.1; +https://openai.com/gptbot)",
		netip.MustParseAddr("20.171.206.9"))
	if m.Kind != MatchFamilyVerified || m.ID != "openai:gptbot" || m.Purpose != "training" {
		t.Errorf("got %+v, want verified openai:gptbot/training", m)
	}
}

func TestLookupImpersonator(t *testing.T) {
	tb := mustEmbedded(t)
	m := tb.Lookup("Mozilla/5.0 (compatible; GPTBot/1.1)", netip.MustParseAddr("203.0.113.9"))
	if m.Kind != MatchSpoofed || m.Claimed != "openai:gptbot" || m.ID != "spoofed:openai:gptbot" {
		t.Errorf("got %+v, want spoofed openai:gptbot", m)
	}
	// Spoofed search engine too.
	m = tb.Lookup("Mozilla/5.0 (compatible; Googlebot/2.1)", netip.MustParseAddr("95.216.1.1"))
	if m.Kind != MatchSpoofed || m.Claimed != "google:googlebot" {
		t.Errorf("got %+v, want spoofed google:googlebot", m)
	}
}

func TestLookupSearchEngineVerified(t *testing.T) {
	tb := mustEmbedded(t)
	m := tb.Lookup("Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)",
		netip.MustParseAddr("157.55.39.200"))
	if m.Kind != MatchSearchEngine || m.ID != "bing:bingbot" {
		t.Errorf("got %+v, want verified bing:bingbot", m)
	}
}

func TestLongestTokenWins(t *testing.T) {
	tb := mustEmbedded(t)
	// "Applebot-Extended" contains "Applebot"; the family must win over the engine.
	m := tb.Lookup("Mozilla/5.0 (compatible; Applebot-Extended/1.0)", netip.MustParseAddr("17.1.2.3"))
	if m.ID != "apple:applebot-extended" {
		t.Errorf("got %+v, want apple:applebot-extended", m)
	}
	m = tb.Lookup("Mozilla/5.0 (compatible; Applebot/0.1)", netip.MustParseAddr("17.1.2.3"))
	if m.Kind != MatchSearchEngine || m.ID != "apple:applebot" {
		t.Errorf("got %+v, want engine apple:applebot", m)
	}
}

func TestLookupUnverifiableFamilyAndRawTool(t *testing.T) {
	tb := mustEmbedded(t)
	m := tb.Lookup("Mozilla/5.0 (compatible; Bytespider)", netip.MustParseAddr("1.2.3.4"))
	if m.Kind != MatchFamilyUnverified || m.ID != "bytedance:bytespider" {
		t.Errorf("got %+v, want unverified bytedance:bytespider", m)
	}
	m = tb.Lookup("curl/8.7.1", netip.Addr{})
	if m.Kind != MatchFamilyUnverified || m.ID != "generic:rawtool" {
		t.Errorf("got %+v, want generic:rawtool", m)
	}
	m = tb.Lookup("Mozilla/5.0 (Windows NT 10.0) Chrome/128.0", netip.MustParseAddr("8.8.8.8"))
	if m.Kind != MatchNone {
		t.Errorf("browser UA matched %+v, want none", m)
	}
}

func TestSearchEngineWithoutRangesIsUnverifiableNotSpoofed(t *testing.T) {
	// Mirrors the packages/bots schema where ip_ranges start empty and are
	// hydrated later by the table publisher.
	tb, err := Parse([]byte(`{"version":"vX","families":[],"search_engines":[{"id":"google:googlebot","ua_tokens":["Googlebot"],"verify":["rdns"],"rdns_suffixes":[".googlebot.com"],"ip_ranges":[]}]}`))
	if err != nil {
		t.Fatal(err)
	}
	m := tb.Lookup("Mozilla/5.0 (compatible; Googlebot/2.1)", netip.MustParseAddr("203.0.113.9"))
	if m.Kind != MatchSearchEngineUnverified || m.ID != "google:googlebot" {
		t.Errorf("got %+v, want unverified engine google:googlebot", m)
	}
}

func TestLoadPrefersBotsFileAndReloads(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "bots.json")
	v1 := []byte(`{"version":"vTEST.1","families":[{"id":"x:y","operator":"X","name":"Y","ua_tokens":["XBot"],"purpose":"training","ip_ranges":["10.0.0.0/8"]}],"search_engines":[]}`)
	if err := os.WriteFile(path, v1, 0o644); err != nil {
		t.Fatal(err)
	}
	s, err := Load(path, "")
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if s.Current().Version != "vTEST.1" {
		t.Errorf("version = %q, want vTEST.1", s.Current().Version)
	}

	v2 := []byte(`{"version":"vTEST.2","families":[],"search_engines":[]}`)
	if err := os.WriteFile(path, v2, 0o644); err != nil {
		t.Fatal(err)
	}
	s.Reload()
	if s.Current().Version != "vTEST.2" {
		t.Errorf("after reload version = %q, want vTEST.2", s.Current().Version)
	}

	// A broken file must not replace the good snapshot.
	if err := os.WriteFile(path, []byte("{broken"), 0o644); err != nil {
		t.Fatal(err)
	}
	s.Reload()
	if s.Current().Version != "vTEST.2" {
		t.Errorf("broken reload replaced snapshot: version = %q", s.Current().Version)
	}
}

func TestLoadFallsBackToEmbedded(t *testing.T) {
	s, err := Load("", filepath.Join(t.TempDir(), "missing.json"))
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if s.Current().Version != "v2026.10.14.1" {
		t.Errorf("version = %q, want embedded fixture", s.Current().Version)
	}
	if len(s.Current().Raw()) == 0 {
		t.Error("raw JSON empty")
	}
}

func TestSearchEngineWinsTieWithFamily(t *testing.T) {
	// Bingbot is listed both as an AI family (purpose search) and as a search
	// engine, with the same UA token. It must resolve as the search engine so
	// the default policy allows it instead of applying the AI-search action.
	tbl, err := Parse([]byte(`{
		"version": "v-test",
		"families": [{"id": "microsoft:bingbot", "operator": "Microsoft", "name": "Bingbot",
			"ua_tokens": ["bingbot"], "purpose": "search", "verify": ["ip"],
			"ip_ranges": ["198.51.100.0/24"]}],
		"search_engines": [{"id": "microsoft:bingbot", "ua_tokens": ["bingbot"],
			"verify": ["ip"], "ip_ranges": ["198.51.100.0/24"]}]
	}`))
	if err != nil {
		t.Fatal(err)
	}
	ua := "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)"

	m := tbl.Lookup(ua, netip.MustParseAddr("198.51.100.7"))
	if m.Kind != MatchSearchEngine {
		t.Fatalf("verified Bingbot resolved as %v, want MatchSearchEngine", m.Kind)
	}

	// Outside the ranges it is still an impersonator, not a pass.
	if m := tbl.Lookup(ua, netip.MustParseAddr("203.0.113.9")); m.Kind != MatchSpoofed {
		t.Errorf("out-of-range Bingbot resolved as %v, want MatchSpoofed", m.Kind)
	}
}
