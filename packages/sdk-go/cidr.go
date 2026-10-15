package fencepost

import (
	"net/netip"
	"strings"
)

// parseAddr parses an IPv4 or IPv6 address, dropping any zone and unmapping
// IPv4-mapped IPv6 ("::ffff:192.0.2.1") so it matches IPv4 ranges.
func parseAddr(raw string) (netip.Addr, bool) {
	s := strings.TrimSpace(raw)
	if s == "" || len(s) > 64 {
		return netip.Addr{}, false
	}
	addr, err := netip.ParseAddr(s)
	if err != nil {
		return netip.Addr{}, false
	}
	return addr.WithZone("").Unmap(), true
}

// parsePrefix parses "20.15.240.0/20", "2a01:4f8::/32" or a bare IP (as a
// single-host prefix). Host bits are allowed and ignored.
func parsePrefix(raw string) (netip.Prefix, bool) {
	s := strings.TrimSpace(raw)
	if !strings.Contains(s, "/") {
		addr, ok := parseAddr(s)
		if !ok {
			return netip.Prefix{}, false
		}
		return netip.PrefixFrom(addr, addr.BitLen()), true
	}
	p, err := netip.ParsePrefix(s)
	if err != nil {
		return netip.Prefix{}, false
	}
	if p.Addr().Is4In6() {
		// "::ffff:1.2.3.0/120" -> "1.2.3.0/24"
		bits := p.Bits() - 96
		if bits < 0 {
			return netip.Prefix{}, false
		}
		p = netip.PrefixFrom(p.Addr().Unmap(), bits)
	}
	return p.Masked(), true
}

// cidrContains reports whether ip falls inside cidr. Never panics.
func cidrContains(cidr, ip string) bool {
	p, ok := parsePrefix(cidr)
	if !ok {
		return false
	}
	addr, ok := parseAddr(ip)
	if !ok {
		return false
	}
	return p.Contains(addr)
}

// compilePrefixes parses ranges once; unparseable entries are skipped.
func compilePrefixes(ranges []string) []netip.Prefix {
	out := make([]netip.Prefix, 0, len(ranges))
	for _, r := range ranges {
		if p, ok := parsePrefix(r); ok {
			out = append(out, p)
		}
	}
	return out
}

func addrInPrefixes(ip string, prefixes []netip.Prefix) bool {
	if len(prefixes) == 0 {
		return false
	}
	addr, ok := parseAddr(ip)
	if !ok {
		return false
	}
	for _, p := range prefixes {
		if p.Contains(addr) {
			return true
		}
	}
	return false
}
