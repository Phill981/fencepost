package fencepost

import (
	"encoding/json"
	"time"
)

// Verdict is one of the five decisions Fencepost can return.
type Verdict string

const (
	VerdictAllow  Verdict = "allow"
	VerdictLimit  Verdict = "limit"
	VerdictCache  Verdict = "cache"
	VerdictTarpit Verdict = "tarpit"
	VerdictBlock  Verdict = "block"
)

func (v Verdict) valid() bool {
	switch v {
	case VerdictAllow, VerdictLimit, VerdictCache, VerdictTarpit, VerdictBlock:
		return true
	}
	return false
}

// Mode values. ModeMonitor and ModeEnforce are only the default for
// decisions that carry no mode of their own; a mode returned by the decision
// API always wins. ModeOff is the local kill switch.
const (
	ModeMonitor = "monitor"
	ModeEnforce = "enforce"
	ModeOff     = "off"
)

// OnError values.
const (
	OnErrorAllow        = "allow"
	OnErrorAllowFlagged = "allow-flagged"
)

// Source says where a decision came from.
type Source string

const (
	SourceFastPath Source = "fastpath"
	SourceCache    Source = "cache"
	SourceAPI      Source = "api"
	SourceError    Source = "error"
	SourceNoop     Source = "noop"
	SourceBypass   Source = "bypass"
	// SourceOff: Mode "off", the SDK did nothing.
	SourceOff Source = "off"
)

// PlanKind says what the caller should do with the response.
type PlanKind string

const (
	// PlanPass forwards the request, attaching Plan.Headers to the response
	// and waiting Plan.Delay first (tarpit).
	PlanPass PlanKind = "pass"
	// PlanRespond terminates the request with Plan.Status/Headers/Body.
	PlanRespond PlanKind = "respond"
)

// Plan is the enforcement plan for one request.
type Plan struct {
	Kind    PlanKind
	Headers map[string]string
	Status  int
	Body    string
	// Delay is the tarpit delay. Middleware and Apply wait it out; a caller
	// using Decide directly decides itself whether to honour it.
	Delay time.Duration
}

// Decision is the outcome for one request. Decide never returns an error:
// every internal failure yields an allow decision (fail-open).
type Decision struct {
	Verdict   Verdict
	RequestID string
	Mode      string
	// Enforced is true when Plan reflects enforcement (never in monitor mode).
	Enforced bool
	Source   Source
	Plan     Plan
	Score    int
	Family   string
	Verified bool
	TTL      int
	Reason   string
	// Flagged is set when OnError is "allow-flagged" and the API was unavailable.
	Flagged bool
	// Charged (pay-per-crawl, beta) is nil unless this was a charge decision;
	// true for a charged allow, false for a payment demand or a would-charge.
	Charged *bool
}

// TableFamily is one entry of the operator tables.
type TableFamily struct {
	ID       string   `json:"id"`
	Operator string   `json:"operator,omitempty"`
	Name     string   `json:"name,omitempty"`
	UATokens []string `json:"ua_tokens,omitempty"`
	Purpose  string   `json:"purpose,omitempty"`
	Verify   []string `json:"verify,omitempty"`
	IPRanges []string `json:"ip_ranges,omitempty"`
}

// SearchEngine is one search-engine entry of the tables.
type SearchEngine struct {
	ID           string   `json:"id"`
	UATokens     []string `json:"ua_tokens,omitempty"`
	RDNSSuffixes []string `json:"rdns_suffixes,omitempty"`
}

// Tables is the document served by GET /v1/tables/{version}.
type Tables struct {
	Version       string         `json:"version"`
	Families      []TableFamily  `json:"families,omitempty"`
	SearchEngines []SearchEngine `json:"search_engines,omitempty"`
}

// Policy is the local policy snapshot that may ship with the license.
// Fast-path verdicts come from here; with no entry the API decides.
type Policy struct {
	Families      map[string]Verdict `json:"families,omitempty"`
	Purposes      map[string]Verdict `json:"purposes,omitempty"`
	RawTools      Verdict            `json:"raw_tools,omitempty"`
	DefaultFamily Verdict            `json:"default_family,omitempty"`
	BlockStatus   int                `json:"block_status,omitempty"`
}

// decideResponse is the body of POST /v1/decide.
type decideResponse struct {
	Verdict             Verdict `json:"verdict"`
	Score               int     `json:"score"`
	Family              *string `json:"family"`
	Verified            bool    `json:"verified"`
	TTL                 int     `json:"ttl"`
	Reason              string  `json:"reason"`
	Status              int     `json:"status"`
	Mode                string  `json:"mode"`
	ChallengeRequired   bool    `json:"challenge_required"`
	Challenge           string  `json:"challenge"`
	ChallengeDifficulty int     `json:"challenge_difficulty"`
	// Pay-per-crawl (beta), additive. Raw so a malformed field never fails
	// the whole response; see paycrawl.go.
	Headers json.RawMessage `json:"headers"`
	Body    string          `json:"body"`
	Charged *bool           `json:"charged"`
	Charge  json.RawMessage `json:"charge"`
}

// decideRequest is the body of POST /v1/decide.
type decideRequest struct {
	Site      *string     `json:"site"`
	RID       string      `json:"rid"`
	IP        string      `json:"ip"`
	Method    string      `json:"method"`
	Path      string      `json:"path"`
	UA        string      `json:"ua"`
	Authority string      `json:"authority,omitempty"`
	Hdr       [][2]string `json:"hdr"`
	JA4       *string     `json:"ja4"`
	Tok       *string     `json:"tok"`
}

// verdictInfo is what the cache stores and what enforcement consumes.
type verdictInfo struct {
	Verdict             Verdict
	ChallengeRequired   bool
	Challenge           string
	ChallengeDifficulty int
	Score               int
	Family              string
	Verified            bool
	TTL                 int
	Reason              string
	Status              int
	Mode                string
	// Pay-per-crawl (beta): allowlisted headers, decide's 402 body, and
	// Charged (nil unless a charge decision).
	Headers map[string]string
	Body    string
	Charged *bool
	Charge  bool
}
