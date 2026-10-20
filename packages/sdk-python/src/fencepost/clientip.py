"""Client IP behind proxies (``trusted_proxies``).

The same semantics in every Fencepost SDK, pinned by
``packages/testdata/client-ip.json``:

1. A configured platform preset whose header carries one valid address wins
   (first configured first).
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

Address = ipaddress.IPv4Address | ipaddress.IPv6Address
Network = ipaddress.IPv4Network | ipaddress.IPv6Network

_PORT = re.compile(r"^:\d{1,5}$")
_DIGITS = re.compile(r"^\d{1,5}$")
_MAPPED_DOTTED = re.compile(r"^::ffff:(\d{1,3}(?:\.\d{1,3}){3})$")


@dataclass
class TrustConfig:
    networks: list[Network] = field(default_factory=list)
    #: Platform header names, in configured order.
    headers: list[str] = field(default_factory=list)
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
            if PLATFORM_HEADERS[entry] not in out.headers:
                out.headers.append(PLATFORM_HEADERS[entry])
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
    for name in trust.headers:
        parsed = parse_address(header(name))
        if parsed is not None:
            return parsed[0]
    peer_addr = parse_address(peer)
    if peer_addr is not None and not _trusted(peer_addr[1], trust.networks):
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
