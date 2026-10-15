package wba

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"
)

// DirectoryPath is the well-known key directory path
// (draft-meunier-http-message-signatures-directory).
const DirectoryPath = "/.well-known/http-message-signatures-directory"

// KeyStore defaults (see the package doc).
const (
	DefaultTTL          = time.Hour
	DefaultNegativeTTL  = 5 * time.Minute
	DefaultMaxOrigins   = 64
	DefaultFetchTimeout = 2 * time.Second
	DefaultMaxBytes     = 64 << 10
)

// JWK is the subset of a JSON Web Key the directory carries for Ed25519.
type JWK struct {
	Kty string `json:"kty"`
	Crv string `json:"crv"`
	X   string `json:"x"`
	Kid string `json:"kid,omitempty"`
}

// Thumbprint returns the RFC 7638 JWK thumbprint of an Ed25519 OKP key:
// base64url (no padding) of SHA-256 over the canonical JSON
// {"crv":"Ed25519","kty":"OKP","x":"<x>"} — required members only, in
// lexicographic order, no whitespace (RFC 8037 §2 names the OKP members).
func Thumbprint(x string) string {
	canon := `{"crv":"Ed25519","kty":"OKP","x":"` + x + `"}`
	sum := sha256.Sum256([]byte(canon))
	return base64.RawURLEncoding.EncodeToString(sum[:])
}

// ThumbprintKey is Thumbprint for a raw public key.
func ThumbprintKey(pub ed25519.PublicKey) string {
	return Thumbprint(base64.RawURLEncoding.EncodeToString(pub))
}

// ParseDirectory decodes a key directory {"keys":[JWK...]} into a keyid →
// public key map, keyed by JWK thumbprint. Non-Ed25519 keys are skipped.
func ParseDirectory(data []byte) (map[string]ed25519.PublicKey, error) {
	var doc struct {
		Keys []JWK `json:"keys"`
	}
	if err := json.Unmarshal(data, &doc); err != nil {
		return nil, fmt.Errorf("wba: directory: %w", err)
	}
	keys := make(map[string]ed25519.PublicKey)
	for _, k := range doc.Keys {
		if k.Kty != "OKP" || k.Crv != "Ed25519" {
			continue
		}
		raw, err := base64.RawURLEncoding.DecodeString(strings.TrimRight(k.X, "="))
		if err != nil || len(raw) != ed25519.PublicKeySize {
			continue
		}
		// Thumbprint over the canonical unpadded x, whatever the directory sent.
		keys[ThumbprintKey(raw)] = ed25519.PublicKey(raw)
	}
	if len(keys) == 0 {
		return nil, errors.New("wba: directory has no usable Ed25519 keys")
	}
	return keys, nil
}

// NormalizeOrigin reduces a Signature-Agent URL to "https://host[:port]".
// Only https origins without path, query, fragment or userinfo are
// accepted (a trailing "/" is tolerated).
func NormalizeOrigin(raw string) (string, error) {
	u, err := url.Parse(strings.TrimSpace(raw))
	if err != nil {
		return "", fmt.Errorf("wba: bad origin: %w", err)
	}
	if !strings.EqualFold(u.Scheme, "https") || u.Host == "" || u.User != nil ||
		(u.Path != "" && u.Path != "/") || u.RawQuery != "" || u.Fragment != "" {
		return "", fmt.Errorf("wba: origin %q is not a bare https origin", raw)
	}
	host := strings.ToLower(u.Host)
	host = strings.TrimSuffix(host, ":443")
	return "https://" + host, nil
}

// KeyStatus is the outcome of a KeyStore lookup.
type KeyStatus int

const (
	KeysHit        KeyStatus = iota // keys available (possibly stale while refreshing)
	KeysMiss                        // not cached yet; a background fetch is scheduled
	KeysNegative                    // the last fetch failed; retried after the negative TTL
	KeysNotAllowed                  // origin is not on the allowlist; never fetched
)

type keyEntry struct {
	keys    map[string]ed25519.PublicKey // nil for a negative entry
	expires time.Time
	stored  time.Time
}

// KeyStore caches key directories per origin. Lookups never block on the
// network: a miss schedules a background fetch and reports KeysMiss so the
// caller evaluates the request without WBA (fail open).
type KeyStore struct {
	Client       *http.Client
	Allowed      func(origin string) bool
	TTL          time.Duration
	NegativeTTL  time.Duration
	MaxOrigins   int
	FetchTimeout time.Duration
	MaxBytes     int64
	Now          func() time.Time

	mu       sync.Mutex
	entries  map[string]*keyEntry
	inflight map[string]bool
	wg       sync.WaitGroup
}

// NewKeyStore builds a store with the package defaults. allowed decides
// which origins may ever be fetched.
func NewKeyStore(allowed func(origin string) bool) *KeyStore {
	return &KeyStore{
		Allowed:      allowed,
		TTL:          DefaultTTL,
		NegativeTTL:  DefaultNegativeTTL,
		MaxOrigins:   DefaultMaxOrigins,
		FetchTimeout: DefaultFetchTimeout,
		MaxBytes:     DefaultMaxBytes,
	}
}

func (s *KeyStore) now() time.Time {
	if s.Now != nil {
		return s.Now()
	}
	return time.Now()
}

// Keys returns the cached keys for origin. It never performs I/O itself.
func (s *KeyStore) Keys(origin string) (map[string]ed25519.PublicKey, KeyStatus) {
	if s.Allowed == nil || !s.Allowed(origin) {
		return nil, KeysNotAllowed
	}
	now := s.now()
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.entries == nil {
		s.entries = make(map[string]*keyEntry)
		s.inflight = make(map[string]bool)
	}
	e, ok := s.entries[origin]
	if !ok {
		s.scheduleLocked(origin)
		return nil, KeysMiss
	}
	if now.After(e.expires) {
		s.scheduleLocked(origin) // stale-while-revalidate
	}
	if e.keys == nil {
		return nil, KeysNegative
	}
	return e.keys, KeysHit
}

func (s *KeyStore) scheduleLocked(origin string) {
	if s.inflight[origin] {
		return
	}
	max := s.MaxOrigins
	if max <= 0 {
		max = DefaultMaxOrigins
	}
	if _, cached := s.entries[origin]; !cached && len(s.entries)+len(s.inflight) >= max {
		if !s.evictOldestLocked() {
			return // every slot is a fetch in flight; try again on a later request
		}
	}
	s.inflight[origin] = true
	s.wg.Add(1)
	go s.fetch(origin)
}

func (s *KeyStore) evictOldestLocked() bool {
	var (
		oldest string
		at     time.Time
	)
	for o, e := range s.entries {
		if oldest == "" || e.stored.Before(at) {
			oldest, at = o, e.stored
		}
	}
	if oldest == "" {
		return false
	}
	delete(s.entries, oldest)
	return true
}

func (s *KeyStore) fetch(origin string) {
	defer s.wg.Done()
	keys, err := s.download(origin)
	now := s.now()
	s.mu.Lock()
	defer s.mu.Unlock()
	delete(s.inflight, origin)
	ttl, neg := s.TTL, s.NegativeTTL
	if ttl <= 0 {
		ttl = DefaultTTL
	}
	if neg <= 0 {
		neg = DefaultNegativeTTL
	}
	if err != nil {
		slog.Warn("wba: key directory fetch failed", "origin", origin, "err", err)
		if prev, ok := s.entries[origin]; ok && prev.keys != nil {
			// Keep serving the last good keys; retry after the negative TTL.
			prev.expires = now.Add(neg)
			return
		}
		s.entries[origin] = &keyEntry{expires: now.Add(neg), stored: now}
		return
	}
	s.entries[origin] = &keyEntry{keys: keys, expires: now.Add(ttl), stored: now}
}

func (s *KeyStore) download(origin string) (map[string]ed25519.PublicKey, error) {
	timeout := s.FetchTimeout
	if timeout <= 0 {
		timeout = DefaultFetchTimeout
	}
	maxBytes := s.MaxBytes
	if maxBytes <= 0 {
		maxBytes = DefaultMaxBytes
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, origin+DirectoryPath, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Accept", "application/http-message-signatures-directory+json, application/json")
	base := s.Client
	if base == nil {
		base = http.DefaultClient
	}
	// Never follow redirects: the keys must come from the allowlisted origin.
	client := *base
	client.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("wba: directory status %d", resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, maxBytes+1))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > maxBytes {
		return nil, fmt.Errorf("wba: directory larger than %d bytes", maxBytes)
	}
	return ParseDirectory(data)
}

// Wait blocks until all scheduled fetches have finished (tests, shutdown).
func (s *KeyStore) Wait() { s.wg.Wait() }
