"""Local UA + IP fast path against the cached crawler tables.

Tables follow the ``bots.json`` schema published in ``packages/bots`` and are
fetched from ``GET {api}/v1/tables/{version}``. The fast path never decides a
verdict by itself (all intelligence is server-side); it classifies the
request locally so that events are labelled and raw automation tools are
recognized even when the API is unreachable.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

#: Raw HTTP tooling recognized even with no tables loaded. These are
#: unverified automation, not operators.
DEFAULT_RAW_TOOL_TOKENS: tuple[str, ...] = (
    "scrapy",
    "python-requests",
    "python-httpx",
    "go-http-client",
    "curl",
    "wget",
    "axios",
    "node-fetch",
)


@dataclass(slots=True)
class FastPathResult:
    """Local classification of one request."""

    kind: str | None = None  # "family" | "search_engine" | "raw_tool" | None
    family_id: str | None = None
    token: str | None = None
    purpose: str | None = None
    #: True/False when the matched entry publishes IP ranges; None when it
    #: does not (nothing to verify against locally).
    ip_verified: bool | None = None

    @property
    def is_raw_tool(self) -> bool:
        return self.kind == "raw_tool"


def parse_networks(cidrs: Iterable[str]) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    """Parse CIDR strings, silently dropping malformed ones."""
    networks = []
    for cidr in cidrs:
        try:
            networks.append(ipaddress.ip_network(cidr, strict=False))
        except ValueError:
            continue
    return networks


def ip_in_networks(ip: str, networks: Iterable[Any]) -> bool:
    """IPv4/IPv6 membership test; malformed input is simply 'no match'."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(address in network for network in networks)


def match_cidrs(ip: str, cidrs: Iterable[str]) -> bool:
    """Convenience: does ``ip`` fall inside any of these CIDR strings?"""
    return ip_in_networks(ip, parse_networks(cidrs))


class Tables:
    """A compiled, queryable view of one version of the crawler tables."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        data = data or {}
        self.version: str | None = data.get("version")
        # (token, id, kind, purpose, networks) — longest tokens first so the
        # most specific UA token wins ("perplexity-user" over "perplexity").
        self._entries: list[tuple[str, str, str, str | None, list[Any]]] = []
        self._raw_tokens: list[tuple[str, str]] = []

        for kind, key in (("family", "families"), ("search_engine", "search_engines")):
            for entry in data.get(key) or []:
                networks = parse_networks(entry.get("ip_ranges") or [])
                for token in entry.get("ua_tokens") or []:
                    self._entries.append(
                        (token.lower(), entry.get("id", ""), kind, entry.get("purpose"), networks)
                    )
        # Longest token first; on a tie the search engine wins, so an operator
        # listed both ways (Bingbot, Applebot) is labelled a search engine —
        # the same resolution the decision API applies.
        self._entries.sort(key=lambda item: (-len(item[0]), item[2] != "search_engine"))

        seen = set(DEFAULT_RAW_TOOL_TOKENS)
        self._raw_tokens = [(token, f"raw:{token}") for token in DEFAULT_RAW_TOOL_TOKENS]
        for tool in data.get("raw_tools") or []:
            for token in tool.get("ua_tokens") or []:
                lowered = token.lower()
                if lowered not in seen:
                    seen.add(lowered)
                    self._raw_tokens.append((lowered, tool.get("id", f"raw:{lowered}")))

    def classify(self, ua: str, ip: str) -> FastPathResult:
        """Classify a UA + IP pair against the tables. Never raises."""
        ua_lower = (ua or "").lower()
        if not ua_lower:
            return FastPathResult()

        for token, entry_id, kind, purpose, networks in self._entries:
            if token in ua_lower:
                verified = ip_in_networks(ip, networks) if networks else None
                return FastPathResult(
                    kind=kind,
                    family_id=entry_id,
                    token=token,
                    purpose=purpose,
                    ip_verified=verified,
                )

        for token, tool_id in self._raw_tokens:
            if token in ua_lower:
                return FastPathResult(kind="raw_tool", family_id=tool_id, token=token)

        return FastPathResult()
