// Package tablesync keeps a decide instance's bot tables and site policies in
// step with the control plane's table publisher (build plan §6: "versioned
// tables to PoPs via object storage + pub/sub").
//
// The publisher writes, under a prefix in an S3-compatible bucket:
//
//	bundles/<seq>/bots.json       the bot-family tables (same document as bots.json)
//	bundles/<seq>/policies.json   {"sites": {"<site id>": <compiled policy>}}
//	latest.json                   the signed envelope naming the current bundle
//
// and then PUBLISHes the seq on a Redis channel. Every decide verifies the
// Ed25519 signature over the manifest, each file's SHA-256, and that seq only
// ever grows; then it swaps both snapshots in. Anything wrong keeps the last
// good bundle. A missed notification is caught by the periodic poll.
package tablesync

import (
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"time"
)

// maxObjectBytes caps a downloaded object (the bot tables are ~200 KB).
const maxObjectBytes = 64 << 20

// Format is the manifest format this decide understands.
const Format = 1

// Envelope is latest.json. Manifest is the base64 of the exact manifest
// bytes that were signed, so no JSON canonicalisation is involved.
type Envelope struct {
	Manifest  string `json:"manifest"`
	Signature string `json:"signature"`
	KeyID     string `json:"key_id,omitempty"`
}

// File is one payload of a bundle.
type File struct {
	Key    string `json:"key"` // relative to the prefix
	SHA256 string `json:"sha256"`
	Size   int    `json:"size"`
}

// Manifest describes one published bundle.
type Manifest struct {
	Format      int    `json:"format"`
	Seq         int64  `json:"seq"`
	PublishedAt string `json:"published_at"`
	BotsVersion string `json:"bots_version"`
	Sites       int    `json:"sites"`
	// NotAfter (RFC 3339) ends the manifest's validity: an expired manifest
	// is refused, so a frozen or replayed latest.json cannot pin old tables
	// forever. Environment names the deployment it was published for; one
	// for another environment (a staging bundle signed with the same key)
	// is refused. Both are absent on manifests from older publishers, which
	// are still accepted (seq monotonicity is their only guard).
	NotAfter    string `json:"not_after,omitempty"`
	Environment string `json:"environment,omitempty"`
	Files       struct {
		Bots     File `json:"bots"`
		Policies File `json:"policies"`
	} `json:"files"`
}

// Errors of the verification steps.
var (
	ErrSignature   = errors.New("tablesync: manifest signature invalid")
	ErrChecksum    = errors.New("tablesync: file checksum mismatch")
	ErrExpired     = errors.New("tablesync: manifest expired")
	ErrEnvironment = errors.New("tablesync: manifest published for another environment")
)

// CheckManifest applies the validity rules a signature alone cannot: expiry
// (not_after) and environment binding. env is this decide's
// FENCEPOST_ENVIRONMENT; "" skips the environment check.
func CheckManifest(m *Manifest, now time.Time, env string) error {
	if m.NotAfter != "" {
		na, err := time.Parse(time.RFC3339, m.NotAfter)
		if err != nil {
			return fmt.Errorf("tablesync: manifest not_after %q: %w", m.NotAfter, err)
		}
		if now.After(na) {
			return fmt.Errorf("%w: not_after %s", ErrExpired, m.NotAfter)
		}
	}
	if env != "" && m.Environment != "" && !strings.EqualFold(m.Environment, env) {
		return fmt.Errorf("%w: %q, this decide runs %q", ErrEnvironment, m.Environment, env)
	}
	return nil
}

// KeyID is the short identifier of a public key (first 8 bytes of its
// SHA-256, hex), so a log line can say which key signed a bundle.
func KeyID(pub ed25519.PublicKey) string {
	sum := sha256.Sum256(pub)
	return hex.EncodeToString(sum[:8])
}

// ParsePublicKey reads a base64 (std or URL, padded or not) Ed25519 public key.
func ParsePublicKey(s string) (ed25519.PublicKey, error) {
	b, err := decodeB64(s)
	if err != nil || len(b) != ed25519.PublicKeySize {
		return nil, fmt.Errorf("tablesync: TABLES_PUBLIC_KEY must be a base64 32-byte Ed25519 key")
	}
	return ed25519.PublicKey(b), nil
}

func decodeB64(s string) ([]byte, error) {
	for _, enc := range []*base64.Encoding{base64.StdEncoding, base64.RawStdEncoding, base64.URLEncoding, base64.RawURLEncoding} {
		if b, err := enc.DecodeString(s); err == nil {
			return b, nil
		}
	}
	return nil, errors.New("not base64")
}

// OpenEnvelope checks the signature (when pub is non-nil) and returns the
// manifest. pub nil means checksum-only mode (dev; see TABLES_PUBLIC_KEY).
func OpenEnvelope(data []byte, pub ed25519.PublicKey) (*Manifest, error) {
	var env Envelope
	if err := json.Unmarshal(data, &env); err != nil {
		return nil, fmt.Errorf("tablesync: latest.json: %w", err)
	}
	raw, err := base64.StdEncoding.DecodeString(env.Manifest)
	if err != nil {
		return nil, fmt.Errorf("tablesync: manifest is not base64: %w", err)
	}
	if pub != nil {
		sig, err := decodeB64(env.Signature)
		if err != nil || !ed25519.Verify(pub, raw, sig) {
			return nil, ErrSignature
		}
	}
	var m Manifest
	if err := json.Unmarshal(raw, &m); err != nil {
		return nil, fmt.Errorf("tablesync: manifest: %w", err)
	}
	if m.Format != Format {
		return nil, fmt.Errorf("tablesync: manifest format %d, this decide reads %d", m.Format, Format)
	}
	if m.Seq <= 0 || m.Files.Bots.Key == "" || m.Files.Policies.Key == "" {
		return nil, errors.New("tablesync: manifest incomplete")
	}
	return &m, nil
}

// CheckFile verifies a downloaded payload against its manifest entry.
func CheckFile(f File, data []byte) error {
	sum := sha256.Sum256(data)
	if hex.EncodeToString(sum[:]) != f.SHA256 || (f.Size > 0 && len(data) != f.Size) {
		return fmt.Errorf("%w: %s", ErrChecksum, f.Key)
	}
	return nil
}

// Seal builds a signed envelope (used by tests and the integration test; the
// production publisher is the control plane, apps/control table_publisher).
func Seal(m *Manifest, priv ed25519.PrivateKey) ([]byte, error) {
	raw, err := json.Marshal(m)
	if err != nil {
		return nil, err
	}
	env := Envelope{Manifest: base64.StdEncoding.EncodeToString(raw)}
	if priv != nil {
		pub := priv.Public().(ed25519.PublicKey)
		env.Signature = base64.StdEncoding.EncodeToString(ed25519.Sign(priv, raw))
		env.KeyID = KeyID(pub)
	}
	return json.Marshal(env)
}

// FileFor returns the manifest entry of a payload.
func FileFor(key string, data []byte) File {
	sum := sha256.Sum256(data)
	return File{Key: key, SHA256: hex.EncodeToString(sum[:]), Size: len(data)}
}
