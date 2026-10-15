package model

import (
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

// Pinned schema. Changing a feature (name, order, count or meaning) must
// change FeatureVersion, this hash, the trainer's features.py and the ADR.
// The test fails loudly on any drift so a model can never read a vector
// laid out differently from the one it was trained on.
const schemaHashV1 uint64 = 0xe5a6fd50785bcf13

func TestFeatureSchemaStable(t *testing.T) {
	if FeatureVersion != 1 {
		t.Fatalf("FeatureVersion = %d: update the pinned v1 list below together with the bump", FeatureVersion)
	}
	want := []string{
		"rule_score", "id_none", "id_search_verified", "id_search_unverified",
		"id_family_verified", "id_family_unverified", "id_spoofed", "verified",
		"wba_status", "layer2_ran", "ua_raw_tool", "ip_datacenter", "hdr_no_accept",
		"hdr_no_accept_language", "hdr_no_referer", "hdr_count", "rate_pm", "rate_bucket",
		"late_ran", "bh_honeypot", "bh_honeypot_offender", "bh_no_assets", "bh_metronomic",
		"ja4_present", "ja4_ua_rotation", "ja4_raw_tool_shape", "rep_ip_band", "rep_ja4_band",
		"challenge_enabled", "challenge_token_present", "challenge_passed",
	}
	if len(want) != NumFeatures {
		t.Fatalf("NumFeatures = %d, pinned list has %d", NumFeatures, len(want))
	}
	seen := map[string]bool{}
	for i, n := range want {
		if Names[i] != n {
			t.Errorf("feature %d = %q, pinned %q", i, Names[i], n)
		}
		if seen[n] {
			t.Errorf("duplicate feature %q", n)
		}
		seen[n] = true
	}
	if got := SchemaHash(); got != schemaHashV1 {
		t.Errorf("SchemaHash = %#x, pinned %#x (bump FeatureVersion if the schema changed)", got, schemaHashV1)
	}
}

func TestBuildHumanBrowser(t *testing.T) {
	res := score.Result{Score: 5, Family: "unknown", Group: "unknown", Band: "human",
		Evidence: []string{"hdr:no_referer"}}
	v := Build(&Obs{
		Match: tables.MatchNone, Result: res, RatePM: 3, LateRan: true, JA4: true,
		Hdr: [][2]string{{"Accept", "text/html"}, {"accept-language", "en"}},
	})
	checks := map[int]float64{
		FRuleScore: 5, FIDNone: 1, FIDSpoofed: 0, FLayer2Ran: 1, FUARawTool: 0, FIPDatacenter: 0,
		FHdrNoAccept: 0, FHdrNoAcceptLanguage: 0, FHdrNoReferer: 1, FHdrCount: 2,
		FRatePM: 3, FRateBucket: 0, FLateRan: 1, FBhHoneypot: 0, FJA4Present: 1,
		FJA4UARotation: 0, FRepIPBand: 0, FRepJA4Band: 0, FChallengePassed: 0, FWBAStatus: 0,
	}
	for i, want := range checks {
		if v[i] != want {
			t.Errorf("%s = %v, want %v", Names[i], v[i], want)
		}
	}
}

func TestBuildIdentifiedSkipsLaterLayers(t *testing.T) {
	res := score.Result{Score: 100, Family: "openai:gptbot", Group: "unverified_automation", Band: "confirmed",
		Evidence: []string{"ua:claims:openai:gptbot", "ip:outside_published_ranges"}}
	v := Build(&Obs{Match: tables.MatchSpoofed, Result: res, RatePM: 200, JA4: true})
	checks := map[int]float64{
		FIDSpoofed: 1, FIDNone: 0, FLayer2Ran: 0, FUARawTool: -1, FIPDatacenter: -1,
		FRateBucket: 2, FRatePM: 200, FLateRan: 0, FBhHoneypot: -1, FBhMetronomic: -1,
		FJA4UARotation: -1, FRepIPBand: -1, FRepJA4Band: -1, FHdrNoAccept: 1,
	}
	for i, want := range checks {
		if v[i] != want {
			t.Errorf("%s = %v, want %v", Names[i], v[i], want)
		}
	}
}

func TestBuildEvidenceMapping(t *testing.T) {
	res := score.Result{Score: 77, Family: "unknown", Evidence: []string{
		"ua:raw_tool", "ip:datacenter", "behaviour:honeypot", "behaviour:honeypot_offender",
		"behaviour:no_assets", "behaviour:metronomic", "ja4:ua_rotation", "ja4:raw_tool_shape",
		"rep:ip:high", "rep:ja4:medium", "challenge:passed", "wba:invalid",
	}}
	v := Build(&Obs{Match: tables.MatchNone, Result: res, LateRan: true, JA4: true,
		ChallengeOn: true, TokPresent: true, RatePM: 50000})
	for _, i := range []int{FUARawTool, FIPDatacenter, FBhHoneypot, FBhHoneypotOffender, FBhNoAssets,
		FBhMetronomic, FJA4UARotation, FJA4RawToolShape, FRepJA4Band, FChallengeEnabled,
		FChallengeTokenPresent, FChallengePassed} {
		if v[i] != 1 {
			t.Errorf("%s = %v, want 1", Names[i], v[i])
		}
	}
	if v[FRepIPBand] != 2 || v[FWBAStatus] != 2 || v[FRatePM] != maxRatePM || v[FRateBucket] != 2 {
		t.Errorf("rep_ip=%v wba=%v rate_pm=%v bucket=%v", v[FRepIPBand], v[FWBAStatus], v[FRatePM], v[FRateBucket])
	}
}

func TestBuildWBAVerifiedSkipsLayer2(t *testing.T) {
	res := score.Result{Score: 90, Verified: true, Family: "openai:chatgpt-agent", Evidence: []string{"wba:verified"}}
	v := Build(&Obs{Match: tables.MatchNone, Result: res})
	if v[FWBAStatus] != 1 || v[FVerified] != 1 || v[FLayer2Ran] != 0 || v[FUARawTool] != -1 {
		t.Errorf("wba=%v verified=%v l2=%v raw=%v", v[FWBAStatus], v[FVerified], v[FLayer2Ran], v[FUARawTool])
	}
}

func TestBuildDoesNotAllocate(t *testing.T) {
	o := &Obs{Match: tables.MatchNone, Result: score.Result{Score: 30, Evidence: []string{"ua:raw_tool", "rep:ip:high"}},
		Hdr: [][2]string{{"accept", "*/*"}}, LateRan: true}
	if n := testing.AllocsPerRun(100, func() { _ = Build(o) }); n != 0 {
		t.Errorf("Build allocates %v times per call", n)
	}
}
