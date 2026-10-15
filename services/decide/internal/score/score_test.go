package score

import (
	"net/netip"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

func browserHeaders() map[string]string {
	return map[string]string{
		"accept":          "text/html,application/xhtml+xml",
		"accept-language": "en-US,en;q=0.9",
		"referer":         "https://example.com/",
	}
}

func TestHumanBrowserScoresLow(t *testing.T) {
	res := Evaluate(Input{
		UA:      "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/128.0 Safari/537.36",
		IP:      netip.MustParseAddr("84.112.33.7"), // residential-looking, not in seed list
		Headers: browserHeaders(),
		Match:   tables.Match{Kind: tables.MatchNone},
	})
	if res.Score >= 20 {
		t.Errorf("browser score = %d, want < 20", res.Score)
	}
	if res.Band != "human" {
		t.Errorf("band = %q, want human", res.Band)
	}
	if res.Family != "unknown" || res.Group != "unknown" {
		t.Errorf("family/group = %q/%q, want unknown/unknown", res.Family, res.Group)
	}
}

func TestRawToolFromDatacenterIsLikelyAutomation(t *testing.T) {
	res := Evaluate(Input{
		UA:      "python-requests/2.32.0",
		IP:      netip.MustParseAddr("52.10.20.30"), // AWS seed range
		Headers: map[string]string{},
		Match:   tables.Match{Kind: tables.MatchNone},
	})
	// raw tool 50 + datacenter 25 + no accept-language 10 + no accept 8 + no referer 5 = 98
	if res.Score < 85 {
		t.Errorf("raw tool score = %d, want >= 85", res.Score)
	}
	if res.Group != "unverified_automation" {
		t.Errorf("group = %q, want unverified_automation", res.Group)
	}
	if res.Band != "confirmed" {
		t.Errorf("band = %q, want confirmed", res.Band)
	}
}

func TestHeaderAbsenceAloneStaysUnsure(t *testing.T) {
	res := Evaluate(Input{
		UA:      "Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101 Firefox/130.0",
		IP:      netip.MustParseAddr("84.112.33.7"),
		Headers: map[string]string{}, // all three heuristic headers missing
		Match:   tables.Match{Kind: tables.MatchNone},
	})
	if res.Score != WNoAcceptLang+WNoAccept+WNoReferer {
		t.Errorf("score = %d, want %d", res.Score, WNoAcceptLang+WNoAccept+WNoReferer)
	}
	if res.Band != "unsure" {
		t.Errorf("band = %q, want unsure", res.Band)
	}
	if res.Family != "unknown" {
		t.Errorf("family = %q, want unknown (score <= 60)", res.Family)
	}
}

func TestVerifiedBotFamily(t *testing.T) {
	res := Evaluate(Input{
		UA: "Mozilla/5.0 (compatible; GPTBot/1.2; +https://openai.com/gptbot)",
		IP: netip.MustParseAddr("20.171.206.4"),
		Match: tables.Match{
			Kind: tables.MatchFamilyVerified, ID: "openai:gptbot", Purpose: "training",
		},
	})
	if !res.Verified {
		t.Error("verified = false, want true")
	}
	if res.Score != WVerifiedBot {
		t.Errorf("score = %d, want %d", res.Score, WVerifiedBot)
	}
	if res.Family != "openai:gptbot" {
		t.Errorf("family = %q, want openai:gptbot", res.Family)
	}
	if res.Group != "ai_training" {
		t.Errorf("group = %q, want ai_training", res.Group)
	}
}

func TestImpersonatorScoresAtLeast95(t *testing.T) {
	res := Evaluate(Input{
		UA: "Mozilla/5.0 (compatible; GPTBot/1.2)",
		IP: netip.MustParseAddr("95.216.10.10"), // Hetzner, not an OpenAI range
		Match: tables.Match{
			Kind: tables.MatchSpoofed, ID: "spoofed:openai:gptbot",
			Claimed: "openai:gptbot", Purpose: "training",
		},
	})
	if res.Score < 95 {
		t.Errorf("impersonator score = %d, want >= 95", res.Score)
	}
	if res.Family != "spoofed:openai:gptbot" {
		t.Errorf("family = %q, want spoofed:openai:gptbot", res.Family)
	}
	if res.Verified {
		t.Error("verified = true, want false")
	}
	if res.Group != "unverified_automation" {
		t.Errorf("group = %q, want unverified_automation", res.Group)
	}
}

func TestVerifiedSearchEngine(t *testing.T) {
	res := Evaluate(Input{
		UA:    "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
		IP:    netip.MustParseAddr("66.249.66.1"),
		Match: tables.Match{Kind: tables.MatchSearchEngine, ID: "google:googlebot"},
	})
	if !res.Verified {
		t.Error("verified = false, want true")
	}
	if res.Group != "search_engine" {
		t.Errorf("group = %q, want search_engine", res.Group)
	}
	if res.Family != "google:googlebot" {
		t.Errorf("family = %q, want google:googlebot", res.Family)
	}
	if res.Score >= 20 {
		t.Errorf("score = %d, want < 20 for an allowed verified engine", res.Score)
	}
}

func TestUnverifiableSearchEngineAllowedGroupNotSpoofed(t *testing.T) {
	res := Evaluate(Input{
		UA:    "Mozilla/5.0 (compatible; Googlebot/2.1)",
		IP:    netip.MustParseAddr("203.0.113.9"),
		Match: tables.Match{Kind: tables.MatchSearchEngineUnverified, ID: "google:googlebot"},
	})
	if res.Group != "search_engine" {
		t.Errorf("group = %q, want search_engine", res.Group)
	}
	if res.Verified {
		t.Error("verified = true, want false")
	}
	if res.Score >= 95 {
		t.Errorf("score = %d; unverifiable engine must not score like an impersonator", res.Score)
	}
}

func TestUnverifiableFamilyTakenAtFaceValue(t *testing.T) {
	res := Evaluate(Input{
		UA: "Mozilla/5.0 (compatible; Bytespider; spider-feedback@bytedance.com)",
		Match: tables.Match{
			Kind: tables.MatchFamilyUnverified, ID: "bytedance:bytespider", Purpose: "training",
		},
	})
	if res.Score != WUnverifiedBot {
		t.Errorf("score = %d, want %d", res.Score, WUnverifiedBot)
	}
	if res.Verified {
		t.Error("verified = true, want false")
	}
	if res.Group != "ai_training" {
		t.Errorf("group = %q, want ai_training", res.Group)
	}
}

func TestRateEvidenceAndClamp(t *testing.T) {
	base := Input{
		UA:      "python-requests/2.32.0",
		IP:      netip.MustParseAddr("52.10.20.30"),
		Headers: map[string]string{},
		Match:   tables.Match{Kind: tables.MatchNone},
	}
	slow := Evaluate(base)
	base.RatePM = RateHighPerMin + 1
	fast := Evaluate(base)
	if fast.Score < slow.Score {
		t.Errorf("high rate lowered score: %d -> %d", slow.Score, fast.Score)
	}
	if fast.Score > 100 || fast.Score < 0 {
		t.Errorf("score %d outside [0,100]", fast.Score)
	}
}

func TestGroupForPurpose(t *testing.T) {
	cases := map[string]string{
		"training": "ai_training",
		"search":   "ai_search",
		"agent":    "ai_agent",
		"unknown":  "unverified_automation",
		"":         "unverified_automation",
	}
	for purpose, want := range cases {
		if got := GroupForPurpose(purpose); got != want {
			t.Errorf("GroupForPurpose(%q) = %q, want %q", purpose, got, want)
		}
	}
}

func TestWBAVerifiedOverridesIPRangeCheck(t *testing.T) {
	res := Evaluate(Input{
		UA: "Mozilla/5.0 (compatible; ChatGPT-User/1.0)",
		IP: netip.MustParseAddr("95.216.10.10"),
		Match: tables.Match{
			Kind: tables.MatchSpoofed, ID: "spoofed:openai:chatgpt-user",
			Claimed: "openai:chatgpt-user", Purpose: "agent",
		},
		WBA: WBA{Verified: true, Family: "openai:chatgpt-user", Purpose: "agent", Evidence: "wba:verified"},
	})
	if !res.Verified || res.Family != "openai:chatgpt-user" || res.Group != "ai_agent" {
		t.Errorf("got %+v, want verified chatgpt-user/ai_agent", res)
	}
	if len(res.Evidence) == 0 || res.Evidence[0] != "wba:verified" {
		t.Errorf("evidence = %v, want wba:verified first", res.Evidence)
	}
}

func TestWBAInvalidIsOnlyEvidence(t *testing.T) {
	in := Input{
		UA: "Mozilla/5.0 (Macintosh) Chrome/128.0", IP: netip.MustParseAddr("84.112.33.7"),
		Headers: browserHeaders(),
	}
	base := Evaluate(in)
	in.WBA = WBA{Evidence: "wba:invalid"}
	res := Evaluate(in)
	if res.Score != base.Score || res.Family != "unknown" || res.Verified {
		t.Errorf("invalid WBA changed the classification: %+v vs %+v", res, base)
	}
	if res.Evidence[len(res.Evidence)-1] != "wba:invalid" {
		t.Errorf("evidence = %v, want trailing wba:invalid", res.Evidence)
	}
}
