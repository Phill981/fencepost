package fencepost

import (
	"net/http"
	"net/netip"
	"regexp"
	"strconv"
	"strings"
)

// Client IP behind proxies (Config.TrustedProxies). The same semantics in
// every Fencepost SDK, pinned by packages/testdata/client-ip.json:
//
//  0. Not configured (TrustedProxies nil, TrustProxy false): the socket
//     peer, nothing else. No header is read.
//  1. A configured platform preset whose header carries one valid address
//     wins (first configured first), but only when there is no socket peer,
//     the peer is in the platform's published ranges (PlatformRanges) or the
//     peer is itself a trusted proxy.
//  2. A known peer outside the trusted ranges is the client.
//  3. Otherwise X-Forwarded-For is walked from the right; the first address
//     outside the trusted ranges is the client. A malformed entry stops the
//     walk at the nearest trusted hop; when every hop is trusted the leftmost
//     entry wins. An unknown peer counts as trusted, so the walk starts at
//     the rightmost entry.

// TrustPresets are the named CIDR sets TrustedProxies accepts.
var TrustPresets = map[string][]string{
	"loopback": {"127.0.0.0/8", "::1/128"},
	"private": {
		"10.0.0.0/8",
		"172.16.0.0/12",
		"192.168.0.0/16",
		"100.64.0.0/10",
		"169.254.0.0/16",
		"fc00::/7",
		"fe80::/10",
	},
}

// PlatformHeaders are the platform presets: the header the platform sets
// and a client cannot.
var PlatformHeaders = map[string]string{
	"cloudflare": "cf-connecting-ip",
	"vercel":     "x-vercel-forwarded-for",
	"fly":        "fly-client-ip",
	"netlify":    "x-nf-client-connection-ip",
}

// PlatformRanges are where each platform's header may come from
// (packages/testdata/platform-ranges.json; how to update it: its README).
// Empty: the platform publishes no proxy ranges, so only a missing socket or
// a trusted proxy vouches for its header.
var PlatformRanges = map[string][]string{
	"cloudflare": {
		"173.245.48.0/20",
		"103.21.244.0/22",
		"103.22.200.0/22",
		"103.31.4.0/22",
		"141.101.64.0/18",
		"108.162.192.0/18",
		"190.93.240.0/20",
		"188.114.96.0/20",
		"197.234.240.0/22",
		"198.41.128.0/17",
		"162.158.0.0/15",
		"104.16.0.0/13",
		"104.24.0.0/14",
		"172.64.0.0/13",
		"131.0.72.0/22",
		"2400:cb00::/32",
		"2606:4700::/32",
		"2803:f800::/32",
		"2405:b500::/32",
		"2405:8100::/32",
		"2a06:98c0::/29",
		"2c0f:f248::/32",
	},
	"fly":     {"172.16.0.0/12", "fdaa::/16"},
	"vercel":  {},
	"netlify": {},
}

type platform struct {
	header   string
	prefixes []netip.Prefix
}

type trustConfig struct {
	prefixes  []netip.Prefix
	platforms []platform // platform presets, in configured order
	invalid   []string   // neither a preset nor an address/CIDR (ignored)
}

var mappedDotted = regexp.MustCompile(`^::ffff:(\d{1,3}(?:\.\d{1,3}){3})$`)

type addr struct {
	text string
	ip   netip.Addr
}

func parseStrict(host string) (addr, bool) {
	if host == "" || len(host) > 64 {
		return addr{}, false
	}
	if strings.Contains(host, ":") {
		if i := strings.IndexByte(host, '%'); i >= 0 {
			host = host[:i]
		}
	}
	ip, err := netip.ParseAddr(host)
	if err != nil {
		return addr{}, false
	}
	text := strings.ToLower(host)
	if m := mappedDotted.FindStringSubmatch(text); m != nil {
		text = m[1]
	}
	return addr{text: text, ip: ip.Unmap()}, true
}

func isPort(s string) bool {
	return s != "" && len(s) <= 5 && strings.Trim(s, "0123456789") == ""
}

// parseAddress parses one address token: surrounding blanks, brackets and a
// port are dropped.
func parseAddress(raw string) (addr, bool) {
	s := strings.TrimSpace(raw)
	if strings.HasPrefix(s, "[") {
		end := strings.IndexByte(s, ']')
		if end < 0 {
			return addr{}, false
		}
		if rest := s[end+1:]; rest != "" && (!strings.HasPrefix(rest, ":") || !isPort(rest[1:])) {
			return addr{}, false
		}
		s = s[1:end]
	} else if strings.Count(s, ":") == 1 {
		// "a.b.c.d:port" (one colon is never IPv6)
		host, port, _ := strings.Cut(s, ":")
		if !isPort(port) {
			return addr{}, false
		}
		s = host
	}
	return parseStrict(s)
}

func parseTrustPrefix(entry string) (netip.Prefix, bool) {
	base, bits, hasBits := strings.Cut(entry, "/")
	a, ok := parseStrict(base)
	if !ok {
		return netip.Prefix{}, false
	}
	if !hasBits {
		return netip.PrefixFrom(a.ip, a.ip.BitLen()), true
	}
	if len(bits) == 0 || len(bits) > 3 || strings.Trim(bits, "0123456789") != "" {
		return netip.Prefix{}, false
	}
	n, _ := strconv.Atoi(bits)
	if a.ip.Is4() && strings.Contains(base, ":") {
		n -= 96 // "::ffff:1.2.3.0/120" -> "1.2.3.0/24"
	}
	if n < 0 || n > a.ip.BitLen() {
		return netip.Prefix{}, false
	}
	return netip.PrefixFrom(a.ip, n).Masked(), true
}

func compileTrustedProxies(entries []string) *trustConfig {
	t := &trustConfig{}
	for _, raw := range entries {
		entry := strings.TrimSpace(raw)
		if preset, ok := TrustPresets[entry]; ok {
			for _, cidr := range preset {
				p, _ := parseTrustPrefix(cidr)
				t.prefixes = append(t.prefixes, p)
			}
			continue
		}
		if h, ok := PlatformHeaders[entry]; ok {
			dup := false
			for _, have := range t.platforms {
				dup = dup || have.header == h
			}
			if !dup {
				pl := platform{header: h}
				for _, cidr := range PlatformRanges[entry] {
					p, _ := parseTrustPrefix(cidr)
					pl.prefixes = append(pl.prefixes, p)
				}
				t.platforms = append(t.platforms, pl)
			}
			continue
		}
		if p, ok := parseTrustPrefix(entry); ok {
			t.prefixes = append(t.prefixes, p)
		} else {
			t.invalid = append(t.invalid, raw)
		}
	}
	return t
}

func inPrefixes(ip netip.Addr, prefixes []netip.Prefix) bool {
	for _, p := range prefixes {
		if p.Contains(ip) {
			return true
		}
	}
	return false
}

func (t *trustConfig) trusted(ip netip.Addr) bool {
	for _, p := range t.prefixes {
		if p.Contains(ip) {
			return true
		}
	}
	return false
}

// resolve returns the client IP, "" when nothing usable is known.
func (t *trustConfig) resolve(peer string, h http.Header) string {
	peerAddr, ok := parseAddress(peer)
	peerTrusted := ok && t.trusted(peerAddr.ip)
	for _, pl := range t.platforms {
		if ok && !peerTrusted && !inPrefixes(peerAddr.ip, pl.prefixes) {
			continue
		}
		if a, ok := parseAddress(strings.Join(h.Values(pl.header), ",")); ok {
			return a.text
		}
	}
	if ok && !peerTrusted {
		return peerAddr.text
	}
	candidate := ""
	if ok {
		candidate = peerAddr.text
	}
	entries := strings.Join(h.Values("X-Forwarded-For"), ",")
	if strings.TrimSpace(entries) == "" {
		return candidate
	}
	hops := strings.Split(entries, ",")
	for i := len(hops) - 1; i >= 0; i-- {
		a, ok := parseAddress(hops[i])
		if !ok {
			return candidate
		}
		if !t.trusted(a.ip) {
			return a.text
		}
		candidate = a.text
	}
	return candidate
}

// peerClientIP is the client IP without TrustedProxies: the socket peer only
// ("" when it is not an address).
func peerClientIP(peer string) string {
	if a, ok := parseAddress(peer); ok {
		return a.text
	}
	return ""
}
