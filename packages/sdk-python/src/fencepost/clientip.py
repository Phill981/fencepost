"""Client IP behind proxies (``trusted_proxies``).

The same semantics in every Fencepost SDK, pinned by
``packages/testdata/client-ip.json``:

0. Not configured (``trusted_proxies`` unset): the socket peer, nothing else.
   No header is read, so no client can choose its own address.
1. A configured platform preset whose header carries one valid address wins
   (first configured first), but only when there is no socket peer, the peer
   is in the platform's published ranges (``PLATFORM_RANGES``) or the peer is
   itself a trusted proxy.
2. A known peer outside the trusted ranges is the client.
3. Otherwise X-Forwarded-For is walked from the right; the first address
   outside the trusted ranges is the client. A malformed entry stops the walk
   at the nearest trusted hop; when every hop is trusted the leftmost entry
   wins. An unknown peer counts as trusted, so the walk starts at the
   rightmost entry.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

TRUST_PRESETS: dict[str, list[str]] = {
    "loopback": ["127.0.0.0/8", "::1/128"],
    "private": [
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "100.64.0.0/10",
        "169.254.0.0/16",
        "fc00::/7",
        "fe80::/10",
    ],
}

#: Platform presets: the header the platform sets and a client cannot.
PLATFORM_HEADERS: dict[str, str] = {
    "cloudflare": "cf-connecting-ip",
    "vercel": "x-vercel-forwarded-for",
    "fly": "fly-client-ip",
    "netlify": "x-nf-client-connection-ip",
}

#: Where each platform's header may come from (packages/testdata/
#: platform-ranges.json; how to update it: its README). Empty: the platform
#: publishes no proxy ranges, so only a missing socket or a trusted proxy
#: vouches for its header.
PLATFORM_RANGES: dict[str, list[str]] = {
    "cloudflare": [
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
    ],
    "fly": ["172.16.0.0/12", "fdaa::/16"],
    "vercel": [],
    "netlify": [],
}

Address = ipaddress.IPv4Address | ipaddress.IPv6Address
Network = ipaddress.IPv4Network | ipaddress.IPv6Network

_PORT = re.compile(r"^:\d{1,5}$")
_DIGITS = re.compile(r"^\d{1,5}$")
_MAPPED_DOTTED = re.compile(r"^::ffff:(\d{1,3}(?:\.\d{1,3}){3})$")


@dataclass
class Platform:
    header: str
    networks: list[Network] = field(default_factory=list)


@dataclass
class TrustConfig:
    networks: list[Network] = field(default_factory=list)
    #: Platform presets (header + source ranges), in configured order.
    platforms: list[Platform] = field(default_factory=list)
    #: Entries that are neither a preset nor a valid address/CIDR (ignored).
    invalid: list[str] = field(default_factory=list)


def _parse_strict(host: str) -> tuple[str, Address] | None:
    if not host or len(host) > 64:
        return None
    if ":" in host:
        host = host.split("%", 1)[0]
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return None
    text = host.lower()
    m = _MAPPED_DOTTED.match(text)
    if m:
        text = m.group(1)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return text, addr.ipv4_mapped
    return text, addr


def parse_address(raw: str | None) -> tuple[str, Address] | None:
    """One address token: surrounding blanks, brackets and a port are dropped."""
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if s.startswith("["):
        end = s.find("]")
        if end == -1:
            return None
        rest = s[end + 1 :]
        if rest and not _PORT.match(rest):
            return None
        s = s[1:end]
    elif s.count(":") == 1:
        # "a.b.c.d:port" (one colon is never IPv6)
        s, port = s.split(":")
        if not _DIGITS.match(port):
            return None
    return _parse_strict(s)


def _parse_network(entry: str) -> Network | None:
    base, slash, bits = entry.partition("/")
    parsed = _parse_strict(base)
    if parsed is None:
        return None
    addr = parsed[1]
    if not slash:
        return ipaddress.ip_network(addr)
    if not re.fullmatch(r"\d{1,3}", bits):
        return None
    prefix = int(bits)
    if isinstance(addr, ipaddress.IPv4Address) and ":" in base:
        prefix -= 96  # "::ffff:1.2.3.0/120" -> "1.2.3.0/24"
    if prefix < 0 or prefix > addr.max_prefixlen:
        return None
    return ipaddress.ip_network(f"{addr}/{prefix}", strict=False)


def compile_trusted_proxies(entries: Iterable[object]) -> TrustConfig:
    """Compile a ``trusted_proxies`` list once; invalid entries are kept aside."""
    out = TrustConfig()
    for raw in entries:
        entry = raw.strip() if isinstance(raw, str) else ""
        if entry in TRUST_PRESETS:
            out.networks.extend(ipaddress.ip_network(c) for c in TRUST_PRESETS[entry])
        elif entry in PLATFORM_HEADERS:
            header = PLATFORM_HEADERS[entry]
            if all(p.header != header for p in out.platforms):
                ranges = [ipaddress.ip_network(c) for c in PLATFORM_RANGES.get(entry, [])]
                out.platforms.append(Platform(header, ranges))
        else:
            network = _parse_network(entry) if entry else None
            if network is None:
                out.invalid.append(str(raw))
            else:
                out.networks.append(network)
    return out


def _trusted(addr: Address, networks: list[Network]) -> bool:
    return any(addr.version == n.version and addr in n for n in networks)


def resolve_client_ip(
    peer: str | None,
    header: Callable[[str], str | None],
    forwarded_for: list[str],
    trust: TrustConfig,
) -> str:
    """The client IP; ``header(name)`` gives a header's (joined) value and
    ``forwarded_for`` every X-Forwarded-For value in request order. "" when
    nothing usable is known."""
    peer_addr = parse_address(peer)
    peer_trusted = peer_addr is not None and _trusted(peer_addr[1], trust.networks)
    for platform in trust.platforms:
        outside = peer_addr is not None and not _trusted(peer_addr[1], platform.networks)
        if outside and not peer_trusted:
            continue
        parsed = parse_address(header(platform.header))
        if parsed is not None:
            return parsed[0]
    if peer_addr is not None and not peer_trusted:
        return peer_addr[0]

    candidate = peer_addr[0] if peer_addr is not None else ""
    entries = ",".join(forwarded_for)
    if not entries.strip():
        return candidate
    for hop in reversed(entries.split(",")):
        parsed = parse_address(hop)
        if parsed is None:
            return candidate
        if not _trusted(parsed[1], trust.networks):
            return parsed[0]
        candidate = parsed[0]
    return candidate


def peer_client_ip(peer: str | None) -> str:
    """The client IP without ``trusted_proxies``: the socket peer only ("" when none)."""
    parsed = parse_address(peer)
    return parsed[0] if parsed is not None else ""
