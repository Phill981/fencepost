// Package challenge implements the opt-in client challenge: a tiny
// proof-of-work a browser solves in a few milliseconds and a non-browser
// client has to implement on purpose. It raises the cost of scraping; it is
// not a CAPTCHA and makes no claim to stop a determined adversary.
//
// Token format (compact, not a JWT — license JWTs use a different secret
// purpose so the two can never be confused):
//
//	base64url(payload) "." base64url(hmac_sha256(secret, "fp-challenge:" + payload))
//
// where payload is "site|ipkey|issued_unix|expiry_unix|difficulty|nonce".
// A solved token appends the proof-of-work suffix:
//
//	<token> "." <suffix>
//
// The proof is: sha256(nonce + ":" + suffix) must begin with `difficulty`
// zero BITS. 16 bits costs a browser a few milliseconds.
package challenge

import (
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/binary"
	"fmt"
	"net/netip"
	"strconv"
	"strings"
	"time"
)

const (
	// DefaultDifficulty is the leading-zero-bit count required of a proof.
	DefaultDifficulty = 16
	// MaxDifficulty caps what a policy may ask of a visitor's CPU.
	MaxDifficulty = 24
	// DefaultTTL is how long a solved token stays valid.
	DefaultTTL = 30 * time.Minute

	hmacPurpose = "fp-challenge:"
)

var enc = base64.RawURLEncoding

// Issue mints an unsolved challenge token bound to the site and the source
// address's prefix, so a solved token cannot be replayed from another network.
func Issue(secret []byte, site string, ip netip.Addr, difficulty int, now time.Time) string {
	if difficulty <= 0 {
		difficulty = DefaultDifficulty
	}
	if difficulty > MaxDifficulty {
		difficulty = MaxDifficulty
	}
	nonceBytes := make([]byte, 9)
	if _, err := rand.Read(nonceBytes); err != nil {
		// A failed RNG must not fail the request: fall back to the clock,
		// which still gives a distinct challenge per request.
		binary.BigEndian.PutUint64(nonceBytes[:8], uint64(now.UnixNano()))
	}
	payload := strings.Join([]string{
		site,
		IPKey(ip),
		strconv.FormatInt(now.Unix(), 10),
		strconv.FormatInt(now.Add(DefaultTTL).Unix(), 10),
		strconv.Itoa(difficulty),
		enc.EncodeToString(nonceBytes),
	}, "|")
	return enc.EncodeToString([]byte(payload)) + "." + sign(secret, payload)
}

// Verify checks a solved token: signature, expiry, address binding and the
// proof of work. The reason is for logging and the signal trail, never for
// the visitor.
func Verify(secret []byte, token, site string, ip netip.Addr, now time.Time) (ok bool, reason string) {
	parts := strings.Split(token, ".")
	if len(parts) != 3 {
		return false, "malformed"
	}
	raw, err := enc.DecodeString(parts[0])
	if err != nil {
		return false, "malformed"
	}
	payload := string(raw)
	if !hmac.Equal([]byte(sign(secret, payload)), []byte(parts[1])) {
		return false, "bad_signature"
	}

	fields := strings.Split(payload, "|")
	if len(fields) != 6 {
		return false, "malformed"
	}
	expiry, err := strconv.ParseInt(fields[3], 10, 64)
	if err != nil {
		return false, "malformed"
	}
	switch {
	case fields[0] != site:
		return false, "wrong_site"
	case fields[1] != IPKey(ip):
		return false, "wrong_network"
	case now.Unix() >= expiry:
		return false, "expired"
	}

	difficulty, err := strconv.Atoi(fields[4])
	if err != nil {
		return false, "malformed"
	}
	if !proves(fields[5], parts[2], difficulty) {
		return false, "insufficient_work"
	}
	return true, "ok"
}

// Nonce extracts the proof-of-work nonce from an unsolved token, which is
// what the client page needs to search against.
func Nonce(token string) string {
	parts := strings.Split(token, ".")
	if len(parts) < 2 {
		return ""
	}
	raw, err := enc.DecodeString(parts[0])
	if err != nil {
		return ""
	}
	fields := strings.Split(string(raw), "|")
	if len(fields) != 6 {
		return ""
	}
	return fields[5]
}

// IPKey is the network the token is bound to: the /24 (IPv4) or /48 (IPv6)
// prefix, matching how reputation keys are scoped. An invalid address binds
// to "-", which still ties the token to "no address".
func IPKey(ip netip.Addr) string {
	if !ip.IsValid() {
		return "-"
	}
	bits := 48
	addr := ip
	if ip.Is4() || ip.Is4In6() {
		addr = ip.Unmap()
		bits = 24
	}
	p, err := addr.Prefix(bits)
	if err != nil {
		return "-"
	}
	return p.Masked().String()
}

func sign(secret []byte, payload string) string {
	mac := hmac.New(sha256.New, secret)
	mac.Write([]byte(hmacPurpose + payload))
	return enc.EncodeToString(mac.Sum(nil))
}

// proves reports whether sha256(nonce + ":" + suffix) starts with the
// required number of zero bits.
func proves(nonce, suffix string, difficulty int) bool {
	if difficulty <= 0 || suffix == "" {
		return false
	}
	sum := sha256.Sum256([]byte(nonce + ":" + suffix))
	full, rest := difficulty/8, difficulty%8
	if full > len(sum) {
		return false
	}
	for i := range full {
		if sum[i] != 0 {
			return false
		}
	}
	if rest == 0 {
		return true
	}
	return sum[full]>>(8-rest) == 0
}

// Solve searches for a suffix satisfying the proof. The server never calls
// it — it exists so tests (and anyone reading the package) can see exactly
// what the browser is asked to do.
func Solve(nonce string, difficulty int) string {
	for i := 0; ; i++ {
		suffix := strconv.Itoa(i)
		if proves(nonce, suffix, difficulty) {
			return suffix
		}
		if i > 1<<26 {
			return "" // refuse to spin forever on an absurd difficulty
		}
	}
}

// String renders a token for logs without leaking the signature.
func String(token string) string {
	if i := strings.Index(token, "."); i > 0 {
		return fmt.Sprintf("%s…", token[:i])
	}
	return "…"
}
