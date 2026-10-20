// Package tables holds the versioned bot-family tables used by layer 1
// (declared identity) of the scoring pipeline. Tables are immutable once
// loaded; the Store swaps them atomically on reload (SIGHUP or mtime poll).
package tables

import (
	"context"
	_ "embed"
	"encoding/json"
	"fmt"
	"log/slog"
	"net/netip"
	"os"
	"strings"
	"sync/atomic"
	"time"

	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/trace"

	"github.com/fencepost-dev/fencepost/services/decide/internal/telemetry"
)

//go:embed fixture_bots.json
var embeddedFixture []byte

// Family is one bot-family entry (AI crawler operator product).
type Family struct {
	ID       string   `json:"id"`
	Operator string   `json:"operator"`
	Name     string   `json:"name"`
	UATokens []string `json:"ua_tokens"`
	Purpose  string   `json:"purpose"` // training | search | agent | unknown
	Verify   []string `json:"verify"`
	IPRanges []string `json:"ip_ranges"`
	DocURL   string   `json:"doc_url"`
	// WBAOrigins optionally names the Web Bot Auth key-directory origins
	// (Signature-Agent values) for a family whose Verify lists "wba". When
	// empty, internal/wba falls back to its built-in per-operator defaults.
	WBAOrigins []string `json:"wba_origins,omitempty"`

	prefixes []netip.Prefix
}

// HasVerify reports whether the family lists the given verification method
// (e.g. "ip", "wba").
func (f *Family) HasVerify(method string) bool {
	for _, v := range f.Verify {
		if strings.EqualFold(v, method) {
			return true
		}
	}
	return false
}

// SearchEngine is a verified search engine entry (always-allow by default).
type SearchEngine struct {
	ID           string   `json:"id"`
	UATokens     []string `json:"ua_tokens"`
	Verify       []string `json:"verify"`
	RDNSSuffixes []string `json:"rdns_suffixes"`
	IPRanges     []string `json:"ip_ranges"`

	prefixes []netip.Prefix
}

// Tables is one immutable, versioned snapshot of the bot-family data.
type Tables struct {
	Version       string          `json:"version"`
	Families      []*Family       `json:"families"`
	SearchEngines []*SearchEngine `json:"search_engines"`

	raw []byte // canonical JSON served by GET /v1/tables/{version}
}

// Raw returns the JSON document this snapshot was loaded from.
func (t *Tables) Raw() []byte { return t.raw }

// MatchKind classifies a layer-1 lookup result.
type MatchKind int

const (
	MatchNone MatchKind = iota
	// MatchSearchEngine: UA matched a search engine and the IP verified.
	MatchSearchEngine
	// MatchSearchEngineUnverified: UA matched a search engine whose table
	// entry carries no IP ranges (e.g. ranges hydrated later by the table
	// publisher), so the claim is taken at face value.
	MatchSearchEngineUnverified
	// MatchFamilyVerified: UA matched a bot family and the IP is inside its
	// published ranges.
	MatchFamilyVerified
	// MatchFamilyUnverified: UA matched a bot family that publishes no IP
	// ranges, so the claim is taken at face value (unverifiable).
	MatchFamilyUnverified
	// MatchSpoofed: UA claims a family or engine with published ranges, but
	// the IP is outside them — an impersonator.
	MatchSpoofed
)

// Match is the result of a layer-1 declared-identity lookup.
type Match struct {
	Kind    MatchKind
	ID      string // family or engine id, e.g. "openai:gptbot"
	Purpose string // family purpose ("" for search engines)
	Claimed string // for MatchSpoofed: the id the UA claimed
}

// Lookup matches the UA (case-insensitive substring per token) against
// families and search engines. The longest matching token wins so that
// e.g. "Applebot-Extended" beats "Applebot".
func (t *Tables) Lookup(ua string, ip netip.Addr) Match {
	lua := strings.ToLower(ua)

	var (
		bestLen    int
		bestFam    *Family
		bestEngine *SearchEngine
	)
	for _, f := range t.Families {
		for _, tok := range f.UATokens {
			if len(tok) > bestLen && strings.Contains(lua, strings.ToLower(tok)) {
				bestLen, bestFam, bestEngine = len(tok), f, nil
			}
		}
	}
	// Search engines win ties: an operator listed both as an AI family and as
	// a search engine (Bingbot, Applebot) is a search engine first, and a
	// verified search engine must never fall under an AI-crawler action.
	for _, e := range t.SearchEngines {
		for _, tok := range e.UATokens {
			if len(tok) >= bestLen && strings.Contains(lua, strings.ToLower(tok)) {
				bestLen, bestFam, bestEngine = len(tok), nil, e
			}
		}
	}

	switch {
	case bestEngine != nil:
		if len(bestEngine.prefixes) == 0 {
			// No ranges loaded: unverifiable is not the same as spoofed.
			return Match{Kind: MatchSearchEngineUnverified, ID: bestEngine.ID}
		}
		if ipInPrefixes(ip, bestEngine.prefixes) {
			return Match{Kind: MatchSearchEngine, ID: bestEngine.ID}
		}
		return Match{Kind: MatchSpoofed, ID: "spoofed:" + bestEngine.ID, Claimed: bestEngine.ID}
	case bestFam != nil:
		if len(bestFam.prefixes) == 0 {
			return Match{Kind: MatchFamilyUnverified, ID: bestFam.ID, Purpose: bestFam.Purpose}
		}
		if ipInPrefixes(ip, bestFam.prefixes) {
			return Match{Kind: MatchFamilyVerified, ID: bestFam.ID, Purpose: bestFam.Purpose}
		}
		return Match{Kind: MatchSpoofed, ID: "spoofed:" + bestFam.ID, Claimed: bestFam.ID, Purpose: bestFam.Purpose}
	default:
		return Match{Kind: MatchNone}
	}
}

func ipInPrefixes(ip netip.Addr, prefixes []netip.Prefix) bool {
	if !ip.IsValid() {
		return false
	}
	for _, p := range prefixes {
		if p.Contains(ip) {
			return true
		}
	}
	return false
}

// Parse builds a Tables snapshot from JSON and pre-parses all CIDR ranges.
func Parse(data []byte) (*Tables, error) {
	var t Tables
	if err := json.Unmarshal(data, &t); err != nil {
		return nil, fmt.Errorf("tables: parse: %w", err)
	}
	if t.Version == "" {
		return nil, fmt.Errorf("tables: missing version")
	}
	for _, f := range t.Families {
		f.prefixes = parsePrefixes(f.IPRanges)
	}
	for _, e := range t.SearchEngines {
		e.prefixes = parsePrefixes(e.IPRanges)
	}
	t.raw = data
	return &t, nil
}

func parsePrefixes(cidrs []string) []netip.Prefix {
	out := make([]netip.Prefix, 0, len(cidrs))
	for _, c := range cidrs {
		p, err := netip.ParsePrefix(strings.TrimSpace(c))
		if err != nil {
			slog.Warn("tables: skipping bad cidr", "cidr", c, "err", err)
			continue
		}
		out = append(out, p)
	}
	return out
}

// Store holds the current snapshot and reloads it on SIGHUP or when the
// backing file's mtime changes (polled every pollInterval).
type Store struct {
	cur          atomic.Pointer[Tables]
	path         string // "" when running from the embedded fixture
	mtime        time.Time
	pollInterval time.Duration
	// published is set once a published bundle (internal/tablesync) has been
	// swapped in: from then on the file is only the boot fallback and file
	// changes or SIGHUP no longer replace the snapshot.
	published atomic.Bool
}

// Load builds a Store. Sources, in order: explicit path (env BOTS_FILE),
// fallbackPath (../../packages/bots/bots.json) if it exists, else the
// embedded fixture.
func Load(explicitPath, fallbackPath string) (*Store, error) {
	s := &Store{pollInterval: 60 * time.Second}

	try := func(p string) bool {
		if p == "" {
			return false
		}
		data, err := os.ReadFile(p)
		if err != nil {
			return false
		}
		t, err := Parse(data)
		if err != nil {
			slog.Warn("tables: file unusable, falling through", "path", p, "err", err)
			return false
		}
		if fi, err := os.Stat(p); err == nil {
			s.mtime = fi.ModTime()
		}
		s.path = p
		s.cur.Store(t)
		return true
	}

	if explicitPath != "" {
		if !try(explicitPath) {
			return nil, fmt.Errorf("tables: BOTS_FILE %q could not be loaded", explicitPath)
		}
	} else if !try(fallbackPath) {
		t, err := Parse(embeddedFixture)
		if err != nil {
			return nil, fmt.Errorf("tables: embedded fixture: %w", err)
		}
		s.cur.Store(t)
	}
	slog.Info("tables loaded", "version", s.Current().Version, "source", s.sourceName(),
		"families", len(s.Current().Families), "search_engines", len(s.Current().SearchEngines))
	return s, nil
}

func (s *Store) sourceName() string {
	if s.path == "" {
		return "embedded"
	}
	return s.path
}

// Current returns the live snapshot (never nil after Load).
func (s *Store) Current() *Tables { return s.cur.Load() }

// Reload re-reads the backing file, if any.
func (s *Store) Reload() { s.reload("manual") }

// Swap installs a snapshot from the table publisher (internal/tablesync) and
// pins it: the backing file no longer replaces it.
func (s *Store) Swap(t *Tables) {
	s.published.Store(true)
	s.cur.Store(t)
}

// Published reports whether the snapshot came from the table publisher.
func (s *Store) Published() bool { return s.published.Load() }

// reload is Reload with the trigger (sighup | mtime | manual) recorded on the
// tables.reload span when tracing is on.
func (s *Store) reload(trigger string) {
	if s.path == "" {
		return
	}
	if s.published.Load() {
		slog.Info("tables: published tables active, file reload skipped", "trigger", trigger, "path", s.path)
		return
	}
	var span trace.Span
	if t := telemetry.Tracer(); t != nil {
		_, span = t.Start(context.Background(), "tables.reload")
		defer span.End()
		span.SetAttributes(attribute.String("trigger", trigger), attribute.String("path", s.path),
			attribute.String("previous_version", s.Current().Version))
	}
	outcome := func(o string, err error) {
		if span == nil {
			return
		}
		span.SetAttributes(attribute.String("outcome", o))
		if err != nil {
			span.SetStatus(codes.Error, err.Error())
		}
	}
	data, err := os.ReadFile(s.path)
	if err != nil {
		slog.Warn("tables: reload read failed", "path", s.path, "err", err)
		outcome("read_failed", err)
		return
	}
	t, err := Parse(data)
	if err != nil {
		slog.Warn("tables: reload parse failed, keeping current", "path", s.path, "err", err)
		outcome("parse_failed", err)
		return
	}
	s.cur.Store(t)
	slog.Info("tables reloaded", "version", t.Version, "path", s.path)
	if span != nil {
		span.SetAttributes(attribute.String("version", t.Version),
			attribute.Int("families", len(t.Families)), attribute.Int("search_engines", len(t.SearchEngines)))
	}
	outcome("ok", nil)
}

// Watch polls the file mtime and reloads on change, and reloads on each
// signal delivered to hup (wire SIGHUP there). Blocks until ctx is done.
func (s *Store) Watch(ctx context.Context, hup <-chan os.Signal) {
	ticker := time.NewTicker(s.pollInterval)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-hup:
			slog.Info("tables: SIGHUP, reloading")
			s.reload("sighup")
		case <-ticker.C:
			if s.path == "" {
				continue
			}
			fi, err := os.Stat(s.path)
			if err != nil {
				continue
			}
			if fi.ModTime().After(s.mtime) {
				s.mtime = fi.ModTime()
				s.reload("mtime")
			}
		}
	}
}
