"""Extract the request facts Fencepost needs from an ASGI scope."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from fencepost.challenge import token_from_headers
from fencepost.clientip import TrustConfig, peer_client_ip, resolve_client_ip
from fencepost.paths import normalize_path
from fencepost.types import Extracted

#: Headers forwarded to the decision API, besides any ``sec-fetch-*`` header.
SELECTED_HEADERS = frozenset(
    {
        "accept",
        "accept-language",
        "accept-encoding",
        "referer",
        # Web Bot Auth (RFC 9421): forwarded verbatim so the decision API can
        # verify a signed crawler. Absent on ordinary traffic.
        "signature",
        "signature-input",
        "signature-agent",
        # Pay-per-crawl (beta): the price a crawler declares it will pay,
        # forwarded verbatim so the decision API can let it through.
        "crawler-max-price",
        "crawler-exact-price",
    }
)


def _is_selected(name: str) -> bool:
    return name in SELECTED_HEADERS or name.startswith("sec-fetch-")


_HOST_RE = re.compile(r"^[a-z0-9.\-\[\]:]+$")
_MAX_REFERER = 4096


def _normalize_host(host: str) -> str:
    """Lowercase, drop a port, a trailing dot and a leading ``www.``."""
    h = host.strip().lower()
    if h.startswith("["):
        end = h.find("]")
        h = "" if end == -1 else h[: end + 1]
    else:
        h = h.split(":", 1)[0]
    h = h.removesuffix(".")
    return h.removeprefix("www.")


def referer_host(referer: str | None, request_host: str | None = None) -> str:
    """Data-minimised Referer: only the HOST of a cross-site referer.

    Returns ``""`` when the header is absent, unparsable, not http(s), or points
    at the request's own host (same-site navigation is not a referral). Path,
    query, fragment, userinfo, scheme and port are never kept.
    """
    try:
        if not referer or len(referer) > _MAX_REFERER:
            return ""
        parts = urlsplit(referer.strip())
        if parts.scheme.lower() not in ("http", "https"):
            return ""
        raw = parts.hostname or ""
        host = _normalize_host(f"[{raw}]" if ":" in raw else raw)
        if not host or not _HOST_RE.match(host):
            return ""
        if request_host and _normalize_host(request_host.split(",")[0]) == host:
            return ""
        return host
    except ValueError:  # urlsplit/hostname on e.g. a broken IPv6 literal
        return ""


def raw_request_path(scope: dict[str, Any]) -> bytes:
    """The path as received, without the query.

    ASGI's ``path`` is already percent-decoded, so ``raw_path`` is preferred;
    without it, ``path`` is re-encoded so a literal ``%`` stays a ``%``.
    """
    raw = scope.get("raw_path")
    if isinstance(raw, bytes | bytearray) and raw:
        return bytes(raw).split(b"?", 1)[0]
    path = scope.get("path") or "/"
    return str(path).replace("%", "%25").encode("utf-8", "surrogateescape")


def request_path(scope: dict[str, Any]) -> str:
    """The normalised request path (packages/testdata/paths.json)."""
    return normalize_path(raw_request_path(scope))


def extract(scope: dict[str, Any], trust: TrustConfig | None = None) -> Extracted:
    """Pull ip, ua, selected headers (in request order), path and method.

    ``trust`` is the compiled ``trusted_proxies``; None means the socket peer
    only (no header is read).
    """
    ua = ""
    xff: list[str] = []
    selected: list[list[str]] = []
    all_headers: list[list[str]] = []

    for raw_name, raw_value in scope.get("headers") or []:
        name = raw_name.decode("latin-1").lower()
        value = raw_value.decode("latin-1")
        if name == "user-agent" and not ua:
            ua = value
        elif name == "x-forwarded-for":
            xff.append(value)
        all_headers.append([name, value])
        if _is_selected(name):
            selected.append([name, value])

    # First occurrence of each header wins.
    lookup = {name: value for name, value in reversed(all_headers)}
    client = scope.get("client")
    peer = str(client[0]) if client else ""

    if trust is not None:
        ip = resolve_client_ip(peer, lookup.get, xff, trust)
    else:
        ip = peer_client_ip(peer)

    # Only a signed request needs the host and query: the signature base
    # covers them. Everything else keeps sending the bare path (data
    # minimisation — query strings can carry personal parameters).
    signed = "signature-input" in lookup
    authority = query = raw_path = None
    if signed:
        raw_path = raw_request_path(scope).decode("latin-1")
        authority = lookup.get("host") or lookup.get("x-forwarded-host")
        raw_query = scope.get("query_string") or b""
        query = raw_query.decode("latin-1") or None

    ref_host = referer_host(
        lookup.get("referer"), lookup.get("x-forwarded-host") or lookup.get("host")
    )

    return Extracted(
        ip=ip,
        ua=ua,
        headers=selected,
        path=request_path(scope),
        raw_path=raw_path,
        method=scope.get("method", "GET"),
        tok=token_from_headers(all_headers),
        authority=authority,
        query=query,
        referer_host=ref_host,
    )
