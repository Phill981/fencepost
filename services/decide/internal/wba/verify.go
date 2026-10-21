// Package wba verifies Web Bot Auth: HTTP Message Signatures (RFC 9421)
// made with Ed25519 keys that a bot operator publishes in a key directory
// (IETF webbotauth: draft-meunier-web-bot-auth-architecture and
// draft-meunier-http-message-signatures-directory). A valid signature proves
// the operator independently of the source IP.
//
// What is implemented (well-established core):
//   - RFC 8941 parsing of Signature-Input / Signature (dictionaries of inner
//     lists and byte sequences) and Signature-Agent.
//   - The RFC 9421 §2.5 signature base for derived components @method,
//     @authority, @scheme, @path, @query, @request-target, @target-uri, and
//     for HTTP fields (lower-cased names, trimmed values of repeated lines
//     joined with ", ", optional ;key="member" for dictionary fields), ending
//     with the "@signature-params" line (no trailing LF).
//   - Ed25519 (RFC 8032) verification over the base bytes; alg must be
//     "ed25519" when present.
//   - keyid = RFC 7638 JWK thumbprint (base64url SHA-256 of
//     {"crv":"Ed25519","kty":"OKP","x":"…"}), matched against thumbprints
//     computed for the directory keys (the directory's own "kid" is ignored).
//
// Validity rules (Web Bot Auth profile, as this package applies them):
//   - created is REQUIRED and may be at most MaxSkew (60 s) in the future.
//   - expires, when present, must not have passed, must be >= created and
//     at most MaxValidity (5 min) after it; without expires, created may be
//     at most MaxAgeNoExpiry (5 min) old. No signature is valid for longer.
//   - tag, when present, must be "web-bot-auth". Labels carrying another tag
//     are ignored; untagged labels are tried only when no label is tagged.
//   - "@authority" must be covered (binds the signature to the site), and
//     "signature-agent" must be covered whenever that header names the key
//     directory.
//
// Assumptions / not implemented (documented in README too):
//   - Signature-Agent is accepted as an sf-string holding an https origin
//     (draft text at the time of writing), or as an sf-dictionary keyed by
//     signature label (later draft revisions). A URL whose path is the
//     well-known directory path is reduced to its origin.
//   - The key directory response's own signature is NOT verified; trust
//     comes from fetching over HTTPS from an allowlisted origin, with
//     redirects disabled.
//   - Replay (Service.Check): a signature with a nonce is accepted once per
//     (keyid, nonce) within its validity window (ReplayGuard: Redis when
//     configured, else per process). A signature without a nonce cannot be
//     replay-checked; it still proves identity, but is not "bound".
//   - Binding (Outcome.Bound): a verified signature that carries a nonce,
//     covers the request target (@path, @target-uri or @request-target) and
//     whose @authority is one of the site's registered domains. Only a bound
//     signature can be charged for (pay-per-crawl), because only that one
//     cannot be lifted from one request and reused for another.
//   - Component parameters other than ;key (sf, bs, req, tr, name) and
//     response components (@status) are unsupported: such a signature is
//     treated as invalid (fail open).
//   - @signature-params is the canonical RFC 8941 re-serialization of the
//     parsed Signature-Input member, which equals the sender's bytes for any
//     canonically serialized header.
//   - @method is used as forwarded (not case-normalized), as RFC 9421 says.
package wba

import (
	"crypto/ed25519"
	"errors"
	"fmt"
	"strings"
	"time"
)

// Validity windows.
const (
	MaxSkew        = 60 * time.Second
	MaxAgeNoExpiry = 5 * time.Minute
	// MaxValidity caps expires - created: a signature claiming a longer
	// lifetime is invalid (a long-lived signature is a long replay window).
	MaxValidity = 5 * time.Minute
	Tag         = "web-bot-auth"
)

// Status classifies a verification attempt.
type Status int

const (
	// StatusNone: no signature headers at all.
	StatusNone Status = iota
	// StatusValid: a signature verified against an allowlisted origin's key.
	StatusValid
	// StatusInvalid: signature headers present but nothing verified.
	StatusInvalid
	// StatusPending: keys for the origin are not cached yet (fetch scheduled).
	StatusPending
	// StatusUntrusted: the Signature-Agent origin is not on the allowlist.
	StatusUntrusted
	// StatusUnavailable: the origin's key directory could not be fetched
	// (negative cache); the request is evaluated without WBA.
	StatusUnavailable
)

// Outcome is the result of Verify.
type Outcome struct {
	Status Status
	Origin string // normalized Signature-Agent origin (when known)
	Label  string // label of the verified signature
	KeyID  string
	Err    error // first reason for StatusInvalid

	// Set on StatusValid only.
	Nonce        string    // the signature's nonce parameter ("" when absent)
	ValidUntil   time.Time // expires, or created + MaxAgeNoExpiry
	CoversTarget bool      // @path, @target-uri or @request-target is covered
	// Bound: see the package comment. Computed by Service.Check (it needs
	// the replay guard and the site's registered domains).
	Bound bool
}

// Evidence returns the evidence string for the outcome ("" for none).
func (o Outcome) Evidence() string {
	switch o.Status {
	case StatusValid:
		return "wba:verified"
	case StatusInvalid:
		return "wba:invalid"
	case StatusPending:
		return "wba:pending"
	case StatusUntrusted:
		return "wba:untrusted_origin"
	case StatusUnavailable:
		return "wba:keys_unavailable"
	}
	return ""
}

// KeySource is what Verify needs from a KeyStore.
type KeySource interface {
	Keys(origin string) (map[string]ed25519.PublicKey, KeyStatus)
}

// Verifier ties a KeySource to a clock.
type Verifier struct {
	Keys KeySource
	Now  func() time.Time
}

func (v *Verifier) now() time.Time {
	if v.Now != nil {
		return v.Now()
	}
	return time.Now()
}

// Verify checks the request's Web Bot Auth signature. It never does I/O:
// a key-cache miss yields StatusPending.
func (v *Verifier) Verify(r Request) Outcome {
	sigInput, okIn := r.header("signature-input")
	sigVal, okSig := r.header("signature")
	if !okIn || !okSig {
		return Outcome{Status: StatusNone}
	}
	sigs, err := ParseSignatures(sigInput, sigVal)
	if err != nil {
		return Outcome{Status: StatusInvalid, Err: err}
	}
	cands := selectLabels(sigs)
	if len(cands) == 0 {
		return Outcome{Status: StatusInvalid, Err: errors.New("wba: no web-bot-auth signature")}
	}

	var pending, untrusted, invalid *Outcome
	for _, s := range cands {
		o := v.verifyOne(r, s)
		switch o.Status {
		case StatusValid:
			return o
		case StatusPending, StatusUnavailable:
			if pending == nil {
				pending = &o
			}
		case StatusUntrusted:
			if untrusted == nil {
				untrusted = &o
			}
		default:
			if invalid == nil {
				invalid = &o
			}
		}
	}
	switch {
	case pending != nil:
		return *pending
	case untrusted != nil:
		return *untrusted
	default:
		return *invalid
	}
}

func selectLabels(sigs []Signature) []Signature {
	var tagged, untagged []Signature
	for _, s := range sigs {
		tag, ok := s.Params.Get("tag")
		if !ok {
			untagged = append(untagged, s)
			continue
		}
		if str, _ := tag.(string); str == Tag {
			tagged = append(tagged, s)
		}
	}
	if len(tagged) > 0 {
		return tagged
	}
	return untagged
}

func invalidf(s Signature, format string, args ...any) Outcome {
	return Outcome{Status: StatusInvalid, Label: s.Label, Err: fmt.Errorf("wba: "+format, args...)}
}

// CheckValidity applies the created/expires/alg rules to one signature.
func CheckValidity(s Signature, now time.Time) error {
	created, ok := s.intParam("created")
	if !ok {
		return errors.New("wba: created missing")
	}
	if time.Unix(created, 0).After(now.Add(MaxSkew)) {
		return errors.New("wba: created in the future")
	}
	if exp, ok := s.intParam("expires"); ok {
		if exp < created {
			return errors.New("wba: expires before created")
		}
		if time.Duration(exp-created)*time.Second > MaxValidity {
			return errors.New("wba: validity longer than allowed")
		}
		if now.After(time.Unix(exp, 0)) {
			return errors.New("wba: signature expired")
		}
	} else if _, present := s.Params.Get("expires"); present {
		return errors.New("wba: expires is not an integer")
	} else if now.Sub(time.Unix(created, 0)) > MaxAgeNoExpiry {
		return errors.New("wba: signature too old")
	}
	if alg, present := s.Params.Get("alg"); present {
		if str, _ := alg.(string); str != "ed25519" {
			return fmt.Errorf("wba: unsupported alg %v", alg)
		}
	}
	return nil
}

func covers(s Signature, name string) bool {
	for _, c := range s.Components {
		if c.Value.(string) == name {
			return true
		}
	}
	return false
}

// agentOrigin extracts the key-directory origin for one signature label.
func agentOrigin(r Request, label string) (string, bool, error) {
	raw, ok := r.header("signature-agent")
	if !ok {
		return "", false, nil
	}
	var u string
	if it, err := ParseItem(raw); err == nil {
		str, ok := it.Value.(string)
		if !ok {
			return "", true, errors.New("wba: signature-agent is not a string")
		}
		u = str
	} else if d, err := ParseDictionary(raw); err == nil {
		m, ok := d.Get(label)
		if !ok || m.Item == nil {
			return "", true, fmt.Errorf("wba: signature-agent has no member %q", label)
		}
		str, ok := m.Item.Value.(string)
		if !ok {
			return "", true, errors.New("wba: signature-agent member is not a string")
		}
		u = str
	} else {
		return "", true, errors.New("wba: malformed signature-agent")
	}
	if i := strings.Index(u, DirectoryPath); i > 0 && strings.HasSuffix(u, DirectoryPath) {
		u = u[:i]
	}
	o, err := NormalizeOrigin(u)
	return o, true, err
}

func (v *Verifier) verifyOne(r Request, s Signature) Outcome {
	if err := CheckValidity(s, v.now()); err != nil {
		return Outcome{Status: StatusInvalid, Label: s.Label, Err: err}
	}
	keyid, ok := s.strParam("keyid")
	if !ok || keyid == "" {
		return invalidf(s, "keyid missing")
	}
	if !covers(s, "@authority") {
		return invalidf(s, "@authority not covered")
	}
	origin, present, err := agentOrigin(r, s.Label)
	if err != nil {
		return Outcome{Status: StatusInvalid, Label: s.Label, Err: err}
	}
	if !present {
		return invalidf(s, "signature-agent missing")
	}
	if !covers(s, "signature-agent") {
		return invalidf(s, "signature-agent not covered")
	}
	if len(s.Sig) != ed25519.SignatureSize {
		return invalidf(s, "signature is %d bytes", len(s.Sig))
	}
	base, err := SignatureBase(r, s)
	if err != nil {
		return Outcome{Status: StatusInvalid, Label: s.Label, Origin: origin, Err: err}
	}
	if v.Keys == nil {
		return Outcome{Status: StatusPending, Label: s.Label, Origin: origin}
	}
	keys, st := v.Keys.Keys(origin)
	switch st {
	case KeysNotAllowed:
		return Outcome{Status: StatusUntrusted, Label: s.Label, Origin: origin}
	case KeysMiss:
		return Outcome{Status: StatusPending, Label: s.Label, Origin: origin}
	case KeysNegative:
		return Outcome{Status: StatusUnavailable, Label: s.Label, Origin: origin,
			Err: errors.New("wba: key directory unavailable")}
	}
	pub, ok := keys[keyid]
	if !ok {
		return Outcome{Status: StatusInvalid, Label: s.Label, Origin: origin, KeyID: keyid,
			Err: errors.New("wba: unknown keyid")}
	}
	if !ed25519.Verify(pub, []byte(base), s.Sig) {
		return Outcome{Status: StatusInvalid, Label: s.Label, Origin: origin, KeyID: keyid,
			Err: errors.New("wba: bad signature")}
	}
	o := Outcome{Status: StatusValid, Label: s.Label, Origin: origin, KeyID: keyid,
		CoversTarget: covers(s, "@path") || covers(s, "@target-uri") || covers(s, "@request-target")}
	o.Nonce, _ = s.strParam("nonce")
	created, _ := s.intParam("created")
	o.ValidUntil = time.Unix(created, 0).Add(MaxAgeNoExpiry)
	if exp, ok := s.intParam("expires"); ok {
		o.ValidUntil = time.Unix(exp, 0)
	}
	return o
}
