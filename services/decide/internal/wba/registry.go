package wba

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"log/slog"
	"net"
	"strings"
	"sync"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

// DefaultOperatorOrigins maps a table operator (lower-cased) to the
// Signature-Agent origins it is known to sign with. It is used only for
// families that list "wba" but carry no "wba_origins" of their own; the bot
// tables (packages/bots/bots.json) are the primary source and win.
//
// Only origins verified against the operator's own documentation AND a live
// key directory belong here. Last checked 2026-10-15:
//
//   - OpenAI → https://chatgpt.com. OpenAI's help article "ChatGPT agent
//     allowlisting" (https://help.openai.com/en/articles/11845367, now titled
//     "Cloud browser allowlisting" in some locales) says each ChatGPT agent
//     request carries Signature and Signature-Input (RFC 9421) plus
//     Signature-Agent "https://chatgpt.com", with keys published at
//     https://chatgpt.com/.well-known/http-message-signatures-directory.
//     That URL returned 200, application/http-message-signatures-directory+json,
//     {"keys":[one OKP/Ed25519 JWK, kid = its RFC 7638 thumbprint]},
//     "signature_agent":"https://chatgpt.com", "purpose":"ai".
//     Note: OpenAI's crawler page (developers.openai.com/api/docs/bots)
//     documents only published IP ranges for GPTBot, OAI-SearchBot and
//     ChatGPT-User; signing is documented for the agent product only.
//
// Checked and NOT included (no directory at the obvious origins, all 404 on
// 2026-10-15): Anthropic (anthropic.com, www.anthropic.com, claude.ai,
// claude.com, api.anthropic.com), Perplexity (perplexity.ai,
// www.perplexity.ai), Mistral (mistral.ai), Google (google.com,
// gemini.google.com). Browserbase (https://www.browserbase.com) and Anchor
// Browser (https://api.anchorbrowser.io) do serve Ed25519 directories, but
// they are browser platforms with no family in the tables; enable them per
// deployment with WBA_EXTRA_ORIGINS.
var DefaultOperatorOrigins = map[string][]string{
	"openai": {"https://chatgpt.com"},
}

// Candidate is a bot family an origin may vouch for.
type Candidate struct {
	ID      string
	Purpose string
}

type regSnap struct {
	tables *tables.Tables
	byOrig map[string][]Candidate
}

// Registry is the origin allowlist: the origins of every family whose table
// entry lists "wba", plus explicit extras (WBA_EXTRA_ORIGINS). It rebuilds
// lazily whenever the tables snapshot changes.
type Registry struct {
	current func() *tables.Tables
	extra   map[string][]Candidate

	mu   sync.Mutex
	snap *regSnap
}

// NewRegistry builds a registry over a tables source. extra is the raw
// WBA_EXTRA_ORIGINS value: comma-separated entries "origin" or
// "origin=family_id". A bare origin that maps to no table family verifies
// as family "wba:<host>" with purpose "agent".
func NewRegistry(current func() *tables.Tables, extra string) *Registry {
	r := &Registry{current: current, extra: map[string][]Candidate{}}
	for _, ent := range strings.Split(extra, ",") {
		ent = strings.TrimSpace(ent)
		if ent == "" {
			continue
		}
		o, fam, _ := strings.Cut(ent, "=")
		origin, err := NormalizeOrigin(o)
		if err != nil {
			slog.Warn("wba: ignoring WBA_EXTRA_ORIGINS entry", "entry", ent, "err", err)
			continue
		}
		r.extra[origin] = append(r.extra[origin], Candidate{ID: strings.TrimSpace(fam)})
	}
	return r
}

func (r *Registry) load() *regSnap {
	var t *tables.Tables
	if r.current != nil {
		t = r.current()
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.snap != nil && r.snap.tables == t {
		return r.snap
	}
	byOrig := map[string][]Candidate{}
	purposeOf := map[string]string{}
	if t != nil {
		for _, f := range t.Families {
			purposeOf[f.ID] = f.Purpose
			if !f.HasVerify("wba") {
				continue
			}
			origins := f.WBAOrigins
			if len(origins) == 0 {
				origins = DefaultOperatorOrigins[strings.ToLower(f.Operator)]
			}
			for _, o := range origins {
				n, err := NormalizeOrigin(o)
				if err != nil {
					continue
				}
				byOrig[n] = append(byOrig[n], Candidate{ID: f.ID, Purpose: f.Purpose})
			}
		}
	}
	for origin, cs := range r.extra {
		for _, c := range cs {
			if c.ID == "" {
				if len(byOrig[origin]) > 0 {
					continue // already vouched for by the tables
				}
				host := strings.TrimPrefix(origin, "https://")
				c = Candidate{ID: "wba:" + host, Purpose: "agent"}
			} else if p, ok := purposeOf[c.ID]; ok {
				c.Purpose = p
			} else {
				c.Purpose = "agent"
			}
			byOrig[origin] = append(byOrig[origin], c)
		}
	}
	r.snap = &regSnap{tables: t, byOrig: byOrig}
	return r.snap
}

// Allowed reports whether keys may be fetched for origin.
func (r *Registry) Allowed(origin string) bool {
	return len(r.load().byOrig[origin]) > 0
}

// Candidates returns the families origin may vouch for, in table order.
func (r *Registry) Candidates(origin string) []Candidate {
	return r.load().byOrig[origin]
}

// Resolve picks the family a verified origin vouches for: the UA-claimed
// family when the origin vouches for it, else the first "agent" family,
// else the first candidate.
func (r *Registry) Resolve(origin, uaFamily string) (Candidate, bool) {
	cs := r.Candidates(origin)
	if len(cs) == 0 {
		return Candidate{}, false
	}
	for _, c := range cs {
		if uaFamily != "" && c.ID == uaFamily {
			return c, true
		}
	}
	for _, c := range cs {
		if c.Purpose == "agent" {
			return c, true
		}
	}
	return cs[0], true
}

// Service bundles the registry (allowlist + family mapping), the key store
// and the verifier — the one object the decide handler holds.
type Service struct {
	Registry *Registry
	Store    *KeyStore
	Verifier *Verifier
	// Replay remembers (keyid, nonce) pairs for their validity window.
	// NewService installs a per-process MemoryReplay; cmd/decide swaps in
	// the Redis one so every instance shares it.
	Replay ReplayGuard
}

// NewService wires a Service over a tables source and the raw
// WBA_EXTRA_ORIGINS value.
func NewService(current func() *tables.Tables, extraOrigins string) *Service {
	reg := NewRegistry(current, extraOrigins)
	store := NewKeyStore(reg.Allowed)
	return &Service{Registry: reg, Store: store, Verifier: &Verifier{Keys: store}, Replay: NewMemoryReplay()}
}

// Check verifies the request and, when the signature is valid, resolves the
// family the origin vouches for. uaFamily is the family the UA claimed (""
// when none); domains are the site's registered domains (license claim).
// ok is true only for a verified signature with a family.
//
// With registered domains, a signature over any other @authority is
// invalid: the authority is the Host the customer's server saw, which a
// client controls, so without this a signature a crawler made for another
// site could be presented here. A nonce seen before within its validity
// window is a replay and invalid too.
func (s *Service) Check(ctx context.Context, r Request, uaFamily string, domains []string) (Outcome, Candidate, bool) {
	o := s.Verifier.Verify(r)
	if o.Status != StatusValid {
		return o, Candidate{}, false
	}
	if len(domains) > 0 && !AuthorityAllowed(r.authority(), domains) {
		return Outcome{Status: StatusInvalid, Label: o.Label, Origin: o.Origin, KeyID: o.KeyID,
			Err: errors.New("wba: @authority is not a registered domain of the site")}, Candidate{}, false
	}
	if o.Nonce != "" && s.Replay != nil {
		ttl := time.Until(o.ValidUntil) + MaxSkew
		sum := sha256.Sum256([]byte(o.KeyID + "|" + o.Nonce)) // bounded key, whatever the client sent
		if !s.Replay.FirstUse(ctx, hex.EncodeToString(sum[:16]), ttl) {
			return Outcome{Status: StatusInvalid, Label: o.Label, Origin: o.Origin, KeyID: o.KeyID,
				Err: errors.New("wba: nonce replayed")}, Candidate{}, false
		}
	}
	o.Bound = o.Nonce != "" && o.CoversTarget && len(domains) > 0
	c, ok := s.Registry.Resolve(o.Origin, uaFamily)
	if !ok {
		// Allowlist changed between the key fetch and now.
		o.Status = StatusUntrusted
		return o, Candidate{}, false
	}
	return o, c, true
}

// AuthorityAllowed reports whether a (normalised) @authority names one of
// the registered domains: the domain itself or a subdomain of it ("*.d"
// registers the subdomains of d only). The port is ignored.
func AuthorityAllowed(authority string, domains []string) bool {
	host := strings.ToLower(authority)
	if h, _, err := net.SplitHostPort(host); err == nil {
		host = h
	}
	host = strings.TrimSuffix(host, ".")
	if host == "" {
		return false
	}
	for _, d := range domains {
		if sub, ok := strings.CutPrefix(d, "*."); ok {
			if strings.HasSuffix(host, "."+sub) {
				return true
			}
			continue
		}
		if host == d || strings.HasSuffix(host, "."+d) {
			return true
		}
	}
	return false
}
