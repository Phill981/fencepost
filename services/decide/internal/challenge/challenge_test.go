package challenge

import (
	"net/netip"
	"strings"
	"testing"
	"time"
)

var (
	secret = []byte("test-secret")
	site   = "site_dev"
	ip     = netip.MustParseAddr("203.0.113.37")
	now    = time.Date(2026, 10, 15, 9, 0, 0, 0, time.UTC)
)

func solved(t *testing.T, token string, difficulty int) string {
	t.Helper()
	suffix := Solve(Nonce(token), difficulty)
	if suffix == "" {
		t.Fatal("could not solve the challenge")
	}
	return token + "." + suffix
}

func TestIssueAndVerifyRoundTrip(t *testing.T) {
	token := Issue(secret, site, ip, DefaultDifficulty, now)
	ok, reason := Verify(secret, solved(t, token, DefaultDifficulty), site, ip, now.Add(time.Minute))
	if !ok {
		t.Fatalf("a freshly solved token must verify, got reason %q", reason)
	}
}

func TestVerifyRejections(t *testing.T) {
	token := Issue(secret, site, ip, DefaultDifficulty, now)
	good := solved(t, token, DefaultDifficulty)

	cases := []struct {
		name   string
		token  string
		site   string
		ip     netip.Addr
		at     time.Time
		reason string
	}{
		{"unsolved", token, site, ip, now, "malformed"},
		{"garbage", "not-a-token", site, ip, now, "malformed"},
		{"empty", "", site, ip, now, "malformed"},
		{"expired", good, site, ip, now.Add(DefaultTTL + time.Second), "expired"},
		{"another site", good, "site_other", ip, now, "wrong_site"},
		{"another network", good, site, netip.MustParseAddr("198.51.100.9"), now, "wrong_network"},
		{"no address", good, site, netip.Addr{}, now, "wrong_network"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			ok, reason := Verify(secret, c.token, c.site, c.ip, c.at)
			if ok {
				t.Fatalf("%s must not verify", c.name)
			}
			if reason != c.reason {
				t.Errorf("reason = %q, want %q", reason, c.reason)
			}
		})
	}
}

func TestVerifyRejectsAnotherSecret(t *testing.T) {
	token := solved(t, Issue(secret, site, ip, DefaultDifficulty, now), DefaultDifficulty)
	ok, reason := Verify([]byte("different-secret"), token, site, ip, now)
	if ok || reason != "bad_signature" {
		t.Errorf("foreign secret: ok=%v reason=%q, want false/bad_signature", ok, reason)
	}
}

func TestVerifyRejectsTamperedPayload(t *testing.T) {
	token := solved(t, Issue(secret, site, ip, DefaultDifficulty, now), DefaultDifficulty)
	parts := strings.Split(token, ".")
	// Re-encode a payload claiming a far-future expiry; the signature no
	// longer covers it.
	forged := enc.EncodeToString([]byte(site + "|" + IPKey(ip) + "|0|99999999999|8|AAAA"))
	ok, reason := Verify(secret, forged+"."+parts[1]+"."+parts[2], site, ip, now)
	if ok || reason != "bad_signature" {
		t.Errorf("tampered payload: ok=%v reason=%q, want false/bad_signature", ok, reason)
	}
}

func TestVerifyRejectsInsufficientWork(t *testing.T) {
	token := Issue(secret, site, ip, DefaultDifficulty, now)
	// A suffix that almost certainly does not satisfy 16 leading zero bits.
	ok, reason := Verify(secret, token+".not-a-proof", site, ip, now)
	if ok || reason != "insufficient_work" {
		t.Errorf("bogus proof: ok=%v reason=%q, want false/insufficient_work", ok, reason)
	}
}

func TestDifficultyIsClampedAndHonoured(t *testing.T) {
	// Above the cap, the issued token asks for MaxDifficulty, not more.
	token := Issue(secret, site, ip, 999, now)
	fields := strings.Split(decodePayload(t, token), "|")
	if fields[4] != "24" {
		t.Errorf("difficulty = %s, want it clamped to 24", fields[4])
	}

	// Zero means "use the default".
	token = Issue(secret, site, ip, 0, now)
	fields = strings.Split(decodePayload(t, token), "|")
	if fields[4] != "16" {
		t.Errorf("difficulty = %s, want the default 16", fields[4])
	}
}

func TestProvesCountsLeadingZeroBits(t *testing.T) {
	// A proof for 8 bits need not satisfy 16, and one for 16 always satisfies 8.
	nonce := "abc"
	eight := Solve(nonce, 8)
	if !proves(nonce, eight, 8) {
		t.Fatal("8-bit proof must satisfy 8 bits")
	}
	sixteen := Solve(nonce, 16)
	if !proves(nonce, sixteen, 8) {
		t.Error("a 16-bit proof must also satisfy 8 bits")
	}
	if proves(nonce, "", 16) {
		t.Error("an empty suffix must never prove anything")
	}
	if proves(nonce, sixteen, 0) {
		t.Error("difficulty 0 must not be provable (it would mean no challenge)")
	}
}

func TestIPKeyTruncatesToNetwork(t *testing.T) {
	if got := IPKey(netip.MustParseAddr("203.0.113.37")); got != "203.0.113.0/24" {
		t.Errorf("IPv4 key = %q", got)
	}
	if got := IPKey(netip.MustParseAddr("2001:db8:1234:5678::1")); got != "2001:db8:1234::/48" {
		t.Errorf("IPv6 key = %q", got)
	}
	// A token issued to one address verifies from a neighbour in the same /24:
	// NAT and mobile networks shuffle the final octet constantly.
	token := Issue(secret, site, ip, 8, now)
	neighbour := netip.MustParseAddr("203.0.113.90")
	ok, reason := Verify(secret, token+"."+Solve(Nonce(token), 8), site, neighbour, now)
	if !ok {
		t.Errorf("same-network address must verify, got %q", reason)
	}
}

func TestNonceOfMalformedToken(t *testing.T) {
	for _, bad := range []string{"", "x", "!!!.yyy"} {
		if got := Nonce(bad); got != "" {
			t.Errorf("Nonce(%q) = %q, want empty", bad, got)
		}
	}
}

func decodePayload(t *testing.T, token string) string {
	t.Helper()
	raw, err := enc.DecodeString(strings.Split(token, ".")[0])
	if err != nil {
		t.Fatalf("decode: %v", err)
	}
	return string(raw)
}
