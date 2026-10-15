"""Extract the request facts Fencepost needs from an ASGI scope."""

from __future__ import annotations

from typing import Any

from fencepost.challenge import token_from_headers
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
    }
)


def _is_selected(name: str) -> bool:
    return name in SELECTED_HEADERS or name.startswith("sec-fetch-")


def extract(scope: dict[str, Any]) -> Extracted:
    """Pull ip, ua, selected headers (in request order), path and method."""
    ua = ""
    xff: str | None = None
    selected: list[list[str]] = []
    all_headers: list[list[str]] = []

    for raw_name, raw_value in scope.get("headers") or []:
        name = raw_name.decode("latin-1").lower()
        value = raw_value.decode("latin-1")
        if name == "user-agent" and not ua:
            ua = value
        elif name == "x-forwarded-for" and xff is None:
            xff = value
        all_headers.append([name, value])
        if _is_selected(name):
            selected.append([name, value])

    if xff:
        # Leftmost entry: the client as seen by the first proxy.
        ip = xff.split(",")[0].strip()
    else:
        client = scope.get("client")
        ip = client[0] if client else ""

    # Only a signed request needs the host and query: the signature base
    # covers them. Everything else keeps sending the bare path (data
    # minimisation — query strings can carry personal parameters).
    names = {name for name, _ in all_headers}
    signed = "signature-input" in names
    authority = query = None
    if signed:
        lookup = {name: value for name, value in reversed(all_headers)}
        authority = lookup.get("host") or lookup.get("x-forwarded-host")
        raw_query = scope.get("query_string") or b""
        query = raw_query.decode("latin-1") or None

    return Extracted(
        ip=ip,
        ua=ua,
        headers=selected,
        path=scope.get("path", "/"),
        method=scope.get("method", "GET"),
        tok=token_from_headers(all_headers),
        authority=authority,
        query=query,
    )
