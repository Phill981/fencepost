"""Scraper Radar: what a site's robots.txt and llms.txt say to the AI crawler catalog.

The public website lets anyone type a domain and see which catalog families
that domain allows, blocks or does not mention. Fencepost cannot see a
stranger's logs, so everything here comes from two public files the site
itself publishes — nothing is measured, and the result says so.

Fetching a URL that a stranger typed in is the textbook SSRF hole, so the
fetch is fenced in:

- the input must be a hostname (no scheme, port, path, userinfo or IP literal);
- it is resolved first, and every address must be public (no loopback,
  private, link-local, multicast, reserved or unspecified ranges, also behind
  an IPv4-mapped IPv6 address);
- the connection goes to the resolved address, with the hostname as SNI and
  Host, so a DNS answer cannot change between the check and the connect;
- redirects are followed by hand (3 hops at most) and every hop is checked
  the same way; only http(s) on the default ports is allowed;
- 5 s per request, 256 KB per body, an overall deadline per scan;
- results are cached for 10 minutes and the endpoint is rate limited per IP.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

log = logging.getLogger("fencepost.radar")

TIMEOUT_S = 5.0
DEADLINE_S = 12.0
MAX_BODY = 256 * 1024
MAX_REDIRECTS = 3
CACHE_TTL_S = 600
CACHE_MAX = 2000

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
DOMAIN_RE = re.compile(rf"^(?=.{{1,253}}\Z)(?:{_LABEL}\.)+[a-z]{{2,63}}\Z")


class RadarError(Exception):
    """A scan that cannot proceed; ``code`` is stable for the UI."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


# ----------------------------------------------------------------- input


def normalize_domain(raw: str) -> str:
    """A bare lowercase hostname out of whatever the person typed, or RadarError."""
    s = (raw or "").strip().lower()
    if len(s) > 300:
        raise RadarError("invalid", "That does not look like a domain name.")
    if "://" in s:
        s = urlsplit(s).hostname or ""
    else:
        s = s.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        if "@" in s:
            s = s.rsplit("@", 1)[1]
        # A port is not a different site, but anything else after ':' is junk.
        if s.count(":") == 1:
            host, _, port = s.partition(":")
            if port.isdigit():
                s = host
    s = s.rstrip(".")
    if not s:
        raise RadarError("invalid", "That does not look like a domain name.")
    try:
        ipaddress.ip_address(s.strip("[]"))
    except ValueError:
        pass
    else:
        raise RadarError("invalid", "Enter a domain name, not an IP address.")
    try:
        s = s.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise RadarError("invalid", "That does not look like a domain name.") from exc
    if not DOMAIN_RE.match(s):
        raise RadarError("invalid", "That does not look like a public domain name.")
    return s


# -------------------------------------------------------------- addresses


def is_public_address(value: str) -> bool:
    """True only for a globally routable unicast address."""
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.is_site_local:
        return False  # fec0::/10: deprecated, still not public
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    return ip.is_global


Resolver = Callable[[str], Awaitable[list[str]]]


async def resolve(host: str) -> list[str]:
    """Every address the system resolver returns for ``host`` (unique, ordered)."""
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return []
    seen: list[str] = []
    for info in infos:
        addr = str(info[4][0])
        if addr not in seen:
            seen.append(addr)
    return seen


async def resolve_public(host: str, resolver: Resolver) -> str:
    """The address to connect to; RadarError when the host is not public."""
    addresses = await resolver(host)
    if not addresses:
        raise RadarError("unresolvable", f"{host} does not resolve to any address.")
    for addr in addresses:
        if not is_public_address(addr):
            raise RadarError("not_public", f"{host} points at a non-public address.")
    return addresses[0]


# ------------------------------------------------------------------ fetch


@dataclass
class Fetched:
    status: str  # ok | missing | too_large | not_text | unreachable | error
    url: str
    http_status: int | None = None
    text: str = ""
    size: int = 0


def _looks_like_html(text: str) -> bool:
    head = text.lstrip()[:64].lower()
    return head.startswith("<!doctype") or head.startswith("<html") or head.startswith("<?xml")


async def fetch_text(
    client: httpx.AsyncClient, host: str, path: str, resolver: Resolver
) -> Fetched:
    """GET https://host/path (http as a fallback), pinned to a checked address."""
    attempts = [("https", host, path)]
    url = f"https://{host}{path}"
    try:
        for hop in range(MAX_REDIRECTS + 1):
            scheme, cur_host, cur_path = attempts[-1]
            url = f"{scheme}://{cur_host}{cur_path}"
            try:
                addr = await resolve_public(cur_host, resolver)
            except RadarError:
                # The caller checked the first host; a redirect elsewhere
                # that is not public is simply not followed.
                return Fetched("error", url)
            pinned_host = f"[{addr}]" if ":" in addr else addr
            pinned = f"{scheme}://{pinned_host}{cur_path}"
            try:
                async with client.stream(
                    "GET",
                    pinned,
                    headers={
                        "Host": cur_host,
                        "User-Agent": "FencepostRadar/1.0 (+https://fencepost.dev/radar)",
                        "Accept": "text/plain, */*;q=0.1",
                    },
                    extensions={"sni_hostname": cur_host},
                    follow_redirects=False,
                    timeout=TIMEOUT_S,
                ) as res:
                    if res.status_code in (301, 302, 303, 307, 308):
                        target = res.headers.get("location", "")
                        nxt = _redirect_target(scheme, cur_host, cur_path, target)
                        if nxt is None or hop == MAX_REDIRECTS:
                            return Fetched("error", url, res.status_code)
                        attempts.append(nxt)
                        continue
                    if res.status_code == 404 or res.status_code == 410:
                        return Fetched("missing", url, res.status_code)
                    if res.status_code != 200:
                        return Fetched("error", url, res.status_code)
                    buf = bytearray()
                    async for chunk in res.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf) > MAX_BODY:
                            return Fetched("too_large", url, 200, size=len(buf))
                    text = buf.decode("utf-8", errors="replace")
                    ctype = res.headers.get("content-type", "").lower()
                    if "text/html" in ctype or _looks_like_html(text):
                        return Fetched("not_text", url, 200, size=len(buf))
                    return Fetched("ok", url, 200, text=text, size=len(buf))
            except httpx.HTTPError as exc:
                if scheme == "https" and hop == 0:
                    # No TLS at all is rare but legal for a robots.txt.
                    log.info("radar https failed for %s (%s); trying http", cur_host, exc)
                    attempts.append(("http", cur_host, cur_path))
                    continue
                return Fetched("unreachable", url)
        return Fetched("error", url)
    except Exception:  # never let a stranger's server crash the scan
        log.exception("radar fetch failed for %s", url)
        return Fetched("unreachable", url)


def _redirect_target(
    scheme: str, host: str, path: str, location: str
) -> tuple[str, str, str] | None:
    if not location:
        return None
    parts = urlsplit(location)
    if parts.scheme and parts.scheme not in ("http", "https"):
        return None
    if parts.username or parts.password:
        return None
    new_scheme = parts.scheme or scheme
    new_host = parts.hostname or host
    if parts.port not in (None, 80, 443):
        return None
    try:
        new_host = normalize_domain(new_host)
    except RadarError:
        return None
    new_path = parts.path or "/"
    if parts.query:
        new_path += "?" + parts.query
    if (new_scheme, new_host, new_path) == (scheme, host, path):
        return None
    return new_scheme, new_host, new_path


# ----------------------------------------------------------- robots.txt


@dataclass
class RobotsGroup:
    agents: list[str] = field(default_factory=list)
    allow: list[str] = field(default_factory=list)
    disallow: list[str] = field(default_factory=list)


def parse_robots(text: str) -> list[RobotsGroup]:
    """Groups of user-agent lines and the allow/disallow rules below them (RFC 9309)."""
    groups: list[RobotsGroup] = []
    current: RobotsGroup | None = None
    seen_rule = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            if current is None or seen_rule:
                current = RobotsGroup()
                groups.append(current)
                seen_rule = False
            current.agents.append(value.split("/", 1)[0].strip().lower())
        elif key in ("allow", "disallow"):
            if current is None:
                continue  # rules before any user-agent line are ignored
            seen_rule = True
            (current.allow if key == "allow" else current.disallow).append(value)
    return groups


def _covers_everything(rule: str) -> bool:
    rule = rule.strip()
    return rule in ("/", "/*", "*")


def evaluate_rules(allow: list[str], disallow: list[str]) -> str:
    """allowed | blocked | partial for the site root, given one agent's rules."""
    disallow = [d for d in disallow if d.strip() != ""]
    if not disallow:
        return "allowed"
    if any(_covers_everything(d) for d in disallow):
        # Equal-length allow wins over disallow (RFC 9309 §2.2.2).
        return "allowed" if any(_covers_everything(a) for a in allow) else "blocked"
    return "partial"


def evaluate_token(groups: list[RobotsGroup], tokens: list[str]) -> tuple[str, bool]:
    """(status, mentioned) for a crawler identified by any of ``tokens``."""
    wanted = {t.lower() for t in tokens}
    allow: list[str] = []
    disallow: list[str] = []
    mentioned = False
    for g in groups:
        if any(a in wanted for a in g.agents):
            mentioned = True
            allow += g.allow
            disallow += g.disallow
    if not mentioned:
        for g in groups:
            if "*" in g.agents:
                allow += g.allow
                disallow += g.disallow
    return evaluate_rules(allow, disallow), mentioned


# ---------------------------------------------------------------- scan


@dataclass
class RadarResult:
    domain: str
    checked_at: str
    catalog_version: str
    robots: dict[str, Any]
    llms: dict[str, Any]
    families: list[dict[str, Any]]
    search_engines: list[dict[str, Any]]
    summary: dict[str, Any]
    cached: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "checked_at": self.checked_at,
            "catalog_version": self.catalog_version,
            "cached": self.cached,
            "robots": self.robots,
            "llms": self.llms,
            "families": self.families,
            "search_engines": self.search_engines,
            "summary": self.summary,
        }


def _entry(fam: dict, groups: list[RobotsGroup] | None, purpose: str | None) -> dict[str, Any]:
    tokens = list(fam.get("ua_tokens") or [])
    if groups is None:
        status, mentioned = "allowed", False
    else:
        status, mentioned = evaluate_token(groups, tokens)
    return {
        "id": fam["id"],
        "slug": fam["id"].split(":", 1)[-1],
        "name": fam.get("name") or tokens[0],
        "operator": fam.get("operator", ""),
        "purpose": purpose,
        "token": tokens[0] if tokens else "",
        "verify": [v for v in (fam.get("verify") or []) if v != "none"],
        "status": status,
        "mentioned": mentioned,
    }


def evaluate_catalog(catalog: dict, robots: Fetched, llms: Fetched, domain: str) -> RadarResult:
    groups = parse_robots(robots.text) if robots.status == "ok" else None
    families = [_entry(f, groups, f.get("purpose")) for f in catalog.get("families") or []]
    engines = [_entry(e, groups, None) for e in catalog.get("search_engines") or []]
    wildcard, _ = evaluate_token(groups, ["*"]) if groups is not None else ("allowed", False)
    mentioned = [f for f in families if f["mentioned"]]
    summary = {
        "allowed": sum(1 for f in mentioned if f["status"] == "allowed"),
        "blocked": sum(1 for f in mentioned if f["status"] == "blocked"),
        "partial": sum(1 for f in mentioned if f["status"] == "partial"),
        "not_mentioned": len(families) - len(mentioned),
        "wildcard": wildcard,
        "search_blocked": sum(1 for e in engines if e["status"] == "blocked"),
    }
    return RadarResult(
        domain=domain,
        checked_at=datetime.now(UTC).isoformat(timespec="seconds"),
        catalog_version=str(catalog.get("version", "")),
        robots={
            "status": robots.status,
            "url": robots.url,
            "http_status": robots.http_status,
            "size": robots.size,
            "groups": len(groups) if groups is not None else 0,
        },
        llms={"status": llms.status, "url": llms.url, "http_status": llms.http_status},
        families=families,
        search_engines=engines,
        summary=summary,
    )


class RadarCache:
    """Domain → result for CACHE_TTL_S, bounded, per process."""

    def __init__(self, ttl: float = CACHE_TTL_S, max_items: int = CACHE_MAX) -> None:
        self.ttl = ttl
        self.max_items = max_items
        self._items: OrderedDict[str, tuple[float, RadarResult]] = OrderedDict()
        self._clock = time.monotonic

    def get(self, domain: str) -> RadarResult | None:
        hit = self._items.get(domain)
        if hit is None:
            return None
        expires, result = hit
        if expires <= self._clock():
            del self._items[domain]
            return None
        self._items.move_to_end(domain)
        return result

    def put(self, domain: str, result: RadarResult) -> None:
        self._items[domain] = (self._clock() + self.ttl, result)
        self._items.move_to_end(domain)
        while len(self._items) > self.max_items:
            self._items.popitem(last=False)


async def scan(
    domain: str,
    catalog: dict,
    client: httpx.AsyncClient,
    resolver: Resolver = resolve,
) -> RadarResult:
    """One scan of a normalized domain (no cache, no rate limit).

    Raises RadarError when the domain does not resolve or is not public.
    """
    await resolve_public(domain, resolver)
    try:
        async with asyncio.timeout(DEADLINE_S):
            robots, llms = await asyncio.gather(
                fetch_text(client, domain, "/robots.txt", resolver),
                fetch_text(client, domain, "/llms.txt", resolver),
            )
    except TimeoutError:
        robots = Fetched("unreachable", f"https://{domain}/robots.txt")
        llms = Fetched("unreachable", f"https://{domain}/llms.txt")
    return evaluate_catalog(catalog, robots, llms, domain)
