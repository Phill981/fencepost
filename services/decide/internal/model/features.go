// Package model is the "model later" half of the build plan's "rules first,
// model later": a versioned feature vector built from the evidence the rule
// layers already produce, a dependency-free evaluator for a gradient-boosted
// tree ensemble stored as JSON, and SHADOW scoring.
//
// Shadow means exactly that: the model's score is written next to the rule
// score in the features table (infra/clickhouse/006_features.sql) for offline
// comparison and nothing else. It never reaches DecideResponse, policy, the
// verdict, the status code or the events/ledger rows. Until the gates in
// docs/adr/0003-ml-scoring.md are met, that is the only thing it may do.
//
// A model trained on lab or simulated traffic (sim/, services/trainer
// --synthetic) is a pipeline test artefact, not a detector: the "bots" in
// that data are the simulator's own hand-written profiles, so the model can
// only rediscover them.
package model

import (
	"hash/fnv"
	"strings"

	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

// FeatureVersion is bumped whenever a feature is added, removed, reordered or
// changes meaning. A model file names the version (and the exact names) it
// was trained on; Load rejects any mismatch, so an old model never silently
// reads a new vector. Rows in the features table carry the version too.
const FeatureVersion = 1

// Feature indices (v1). Every value is a small integer stored as a float:
// exact in float32 (the ClickHouse column type) and float64 (the evaluator),
// so thresholds learned offline compare identically online.
//
// Tri-state features use -1 for "the layer did not run for this request"
// (decide skips layers once the cheaper ones reached a conclusion), 0 for
// "ran, no hit" and 1 for "ran, hit". No raw IP, UA, path or JA4 string is
// ever part of the vector.
const (
	FRuleScore             = iota // final rule score 0-100 (what the verdict used)
	FIDNone                       // layer 1: no declared identity
	FIDSearchVerified             // layer 1: search engine, IP verified
	FIDSearchUnverified           // layer 1: search engine, no ranges to verify against
	FIDFamilyVerified             // layer 1: bot family, IP inside published ranges
	FIDFamilyUnverified           // layer 1: bot family that publishes no ranges
	FIDSpoofed                    // layer 1: UA claims a family, IP outside its ranges
	FVerified                     // result: identity verified (ranges or WBA)
	FWBAStatus                    // Web Bot Auth: 0 none,1 verified,2 invalid,3 pending,4 untrusted,5 keys unavailable
	FLayer2Ran                    // layer 2 (network/header heuristics) scored this request
	FUARawTool                    // tri: UA is a raw HTTP tool (curl, requests, Scrapy...)
	FIPDatacenter                 // tri: source IP in the datacenter seed CIDRs
	FHdrNoAccept                  // no Accept header (computed for every request)
	FHdrNoAcceptLanguage          // no Accept-Language header
	FHdrNoReferer                 // no Referer header
	FHdrCount                     // number of forwarded headers, capped at 64
	FRatePM                       // requests/min from this IP on this site, capped at 10000
	FRateBucket                   // 0 low, 1 >= RateMediumPerMin, 2 >= RateHighPerMin
	FLateRan                      // layers 4-5 (behaviour, JA4, reputation) ran
	FBhHoneypot                   // tri: request path matched a honeypot
	FBhHoneypotOffender           // tri: IP hit a honeypot in the last hour
	FBhNoAssets                   // tri: >= 10 requests, near-zero asset fetches
	FBhMetronomic                 // tri: inter-request gaps too regular
	FJA4Present                   // the SDK forwarded a JA4 fingerprint
	FJA4UARotation                // tri: one JA4 seen with > 5 UAs in 10 min
	FJA4RawToolShape              // tri: JA4 matches a raw-tool TLS shape
	FRepIPBand                    // -1 not looked up, 0 none/low, 1 medium, 2 high
	FRepJA4Band                   // same, for the JA4 reputation key
	FChallengeEnabled             // the route has the client challenge on
	FChallengeTokenPresent        // the request carried a challenge token
	FChallengePassed              // the token verified (score was lowered by 30)

	NumFeatures
)

// Names is the canonical, ordered feature list for FeatureVersion. The
// trainer (services/trainer/src/fencepost_trainer/features.py) keeps a copy;
// a test pins both against SchemaHash.
var Names = [NumFeatures]string{
	"rule_score",
	"id_none",
	"id_search_verified",
	"id_search_unverified",
	"id_family_verified",
	"id_family_unverified",
	"id_spoofed",
	"verified",
	"wba_status",
	"layer2_ran",
	"ua_raw_tool",
	"ip_datacenter",
	"hdr_no_accept",
	"hdr_no_accept_language",
	"hdr_no_referer",
	"hdr_count",
	"rate_pm",
	"rate_bucket",
	"late_ran",
	"bh_honeypot",
	"bh_honeypot_offender",
	"bh_no_assets",
	"bh_metronomic",
	"ja4_present",
	"ja4_ua_rotation",
	"ja4_raw_tool_shape",
	"rep_ip_band",
	"rep_ja4_band",
	"challenge_enabled",
	"challenge_token_present",
	"challenge_passed",
}

// SchemaHash identifies (version, ordered names). Stable across builds.
func SchemaHash() uint64 {
	h := fnv.New64a()
	h.Write([]byte{byte(FeatureVersion)})
	for _, n := range Names {
		h.Write([]byte(n))
		h.Write([]byte{0})
	}
	return h.Sum64()
}

// Vector is one request's features, indexed by the F* constants.
type Vector [NumFeatures]float64

// Obs is what the decide hook hands over after the rule score is final.
// Everything is copied by value or read-only: building a vector can never
// change the decision it describes.
type Obs struct {
	Site, RID   string
	Match       tables.MatchKind
	Result      score.Result // after every layer, incl. the challenge adjustment
	RatePM      int
	LateRan     bool        // res.Inconclusive() was true, layers 4-5 ran
	Hdr         [][2]string // only header NAMES are inspected
	JA4         bool        // a JA4 fingerprint was forwarded
	ChallengeOn bool
	TokPresent  bool
	Verdict     string
	Mode        string
}

const (
	maxHdrCount = 64
	maxRatePM   = 10000
)

func b2f(b bool) float64 {
	if b {
		return 1
	}
	return 0
}

// tri is -1 when the layer did not run, else 0/1.
func tri(ran, hit bool) float64 {
	if !ran {
		return -1
	}
	return b2f(hit)
}

// Build derives the feature vector. It allocates nothing: evidence strings
// and header names are scanned in place.
func Build(o *Obs) Vector {
	var v Vector
	r := &o.Result
	v[FRuleScore] = float64(r.Score)

	var ev struct {
		wbaVerified, rawTool, dc, honeypot, hpOffender, noAssets, metronomic,
		ja4Rot, ja4Raw, chPassed bool
		wba           float64
		repIP, repJA4 float64
	}
	for _, e := range r.Evidence {
		switch e {
		case "wba:verified":
			ev.wba, ev.wbaVerified = 1, true
		case "wba:invalid":
			ev.wba = 2
		case "wba:pending":
			ev.wba = 3
		case "wba:untrusted_origin":
			ev.wba = 4
		case "wba:keys_unavailable":
			ev.wba = 5
		case "ua:raw_tool":
			ev.rawTool = true
		case "ip:datacenter":
			ev.dc = true
		case "behaviour:honeypot":
			ev.honeypot = true
		case "behaviour:honeypot_offender":
			ev.hpOffender = true
		case "behaviour:no_assets":
			ev.noAssets = true
		case "behaviour:metronomic":
			ev.metronomic = true
		case "ja4:ua_rotation":
			ev.ja4Rot = true
		case "ja4:raw_tool_shape":
			ev.ja4Raw = true
		case "rep:ip:high":
			ev.repIP = 2
		case "rep:ip:medium":
			ev.repIP = 1
		case "rep:ja4:high":
			ev.repJA4 = 2
		case "rep:ja4:medium":
			ev.repJA4 = 1
		case "challenge:passed":
			ev.chPassed = true
		}
	}

	// Layer 1. A verified Web Bot Auth signature short-circuits the table
	// identity in score.Evaluate, so the table kind is reported as-is and the
	// signature shows up in wba_status / verified.
	v[FIDNone] = b2f(o.Match == tables.MatchNone)
	v[FIDSearchVerified] = b2f(o.Match == tables.MatchSearchEngine)
	v[FIDSearchUnverified] = b2f(o.Match == tables.MatchSearchEngineUnverified)
	v[FIDFamilyVerified] = b2f(o.Match == tables.MatchFamilyVerified)
	v[FIDFamilyUnverified] = b2f(o.Match == tables.MatchFamilyUnverified)
	v[FIDSpoofed] = b2f(o.Match == tables.MatchSpoofed)
	v[FVerified] = b2f(r.Verified)
	v[FWBAStatus] = ev.wba

	// Layer 2 runs only without a declared identity (and without a verified
	// signature, which returns before it).
	l2 := o.Match == tables.MatchNone && !ev.wbaVerified
	v[FLayer2Ran] = b2f(l2)
	v[FUARawTool] = tri(l2, ev.rawTool)
	v[FIPDatacenter] = tri(l2, ev.dc)

	var accept, acceptLang, referer bool
	for _, kv := range o.Hdr {
		switch {
		case strings.EqualFold(kv[0], "accept"):
			accept = true
		case strings.EqualFold(kv[0], "accept-language"):
			acceptLang = true
		case strings.EqualFold(kv[0], "referer"):
			referer = true
		}
	}
	v[FHdrNoAccept] = b2f(!accept)
	v[FHdrNoAcceptLanguage] = b2f(!acceptLang)
	v[FHdrNoReferer] = b2f(!referer)
	v[FHdrCount] = float64(min(len(o.Hdr), maxHdrCount))

	// Layer 3.
	v[FRatePM] = float64(min(max(o.RatePM, 0), maxRatePM))
	switch {
	case o.RatePM >= score.RateHighPerMin:
		v[FRateBucket] = 2
	case o.RatePM >= score.RateMediumPerMin:
		v[FRateBucket] = 1
	}

	// Layers 4-5. Whether a detector is configured at all is not visible
	// here; a missing detector reads as "ran, no hit".
	late := o.LateRan
	v[FLateRan] = b2f(late)
	v[FBhHoneypot] = tri(late, ev.honeypot)
	v[FBhHoneypotOffender] = tri(late, ev.hpOffender)
	v[FBhNoAssets] = tri(late, ev.noAssets)
	v[FBhMetronomic] = tri(late, ev.metronomic)
	v[FJA4Present] = b2f(o.JA4)
	v[FJA4UARotation] = tri(late && o.JA4, ev.ja4Rot)
	v[FJA4RawToolShape] = tri(late && o.JA4, ev.ja4Raw)
	v[FRepIPBand] = -1
	if late {
		v[FRepIPBand] = ev.repIP
	}
	v[FRepJA4Band] = -1
	if late && o.JA4 {
		v[FRepJA4Band] = ev.repJA4
	}

	// Layer 4c.
	v[FChallengeEnabled] = b2f(o.ChallengeOn)
	v[FChallengeTokenPresent] = b2f(o.TokPresent)
	v[FChallengePassed] = b2f(ev.chPassed)
	return v
}
