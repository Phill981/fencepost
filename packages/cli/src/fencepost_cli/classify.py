"""Classify one request by user agent and, where published, IP range.

Same rules as the decision API (longest UA token wins, search engines
before families on ties), applied offline against the
table embedded in this package:

* the UA names a family or search engine that publishes IP ranges and the
  IP is inside them        -> ``verified``
* ... and the IP is outside -> ``impersonator``
* the entry publishes no ranges (or the line has no usable IP)
                           -> ``unverifiable``

No reverse DNS: this tool never touches the network.
"""

from __future__ import annotations

import ipaddress
import json
from dataclasses import dataclass
from importlib import resources
from typing import Any

AI = "ai"
SEARCH = "search"
AUTOMATION = "automation"
HUMAN = "human"

VERIFIED = "verified"
IMPERSONATOR = "impersonator"
UNVERIFIABLE = "unverifiable"

HUMAN_ID = "human"
HUMAN_NAME = "human or unknown"

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True, slots=True)
class Entry:
    id: str
    name: str
    operator: str | None
    category: str  # AI | SEARCH | AUTOMATION
    purpose: str | None  # training | search | agent for AI families
    networks: tuple[Network, ...] = ()

    @property
    def has_ranges(self) -> bool:
        return bool(self.networks)


@dataclass(frozen=True, slots=True)
class Classification:
    id: str
    name: str
    category: str
    purpose: str | None = None
    operator: str | None = None
    #: VERIFIED / IMPERSONATOR / UNVERIFIABLE for AI families and search
    #: engines, ``None`` for raw tools and humans.
    status: str | None = None

    @property
    def automated(self) -> bool:
        return self.category != HUMAN


_HUMAN = Classification(id=HUMAN_ID, name=HUMAN_NAME, category=HUMAN)


def load_table() -> dict[str, Any]:
    """The bots table shipped inside this package."""
    text = resources.files("fencepost_cli").joinpath("data/bots.json").read_text("utf-8")
    return json.loads(text)


def _networks(cidrs: list[str]) -> tuple[Network, ...]:
    out = []
    for cidr in cidrs:
        try:
            out.append(ipaddress.ip_network(cidr, strict=False))
        except ValueError:
            continue
    return tuple(out)


class Classifier:
    def __init__(self, table: dict[str, Any] | None = None) -> None:
        table = table if table is not None else load_table()
        self.version: str | None = table.get("version")
        tokens: list[tuple[str, int, Entry]] = []
        order = 0
        for key, category in (("families", AI), ("search_engines", SEARCH)):
            for raw in table.get(key) or []:
                entry = Entry(
                    id=raw["id"],
                    name=raw.get("name") or raw["id"],
                    operator=raw.get("operator"),
                    category=category,
                    purpose=raw.get("purpose") if category == AI else "search",
                    networks=_networks(raw.get("ip_ranges") or []),
                )
                for token in raw.get("ua_tokens") or []:
                    tokens.append((token.lower(), order, entry))
                    order += 1
        # Longest token first; on a tie the search engine wins, so a crawler
        # listed both as family and search engine (Bingbot, Applebot) is
        # reported as a search engine — the decision API's resolution.
        tokens.sort(key=lambda item: (-len(item[0]), item[2].category != SEARCH, item[1]))
        self._tokens = [(token, entry) for token, _, entry in tokens]

        raw_tokens: list[tuple[str, Entry]] = []
        for raw in table.get("raw_tools") or []:
            entry = Entry(
                id=raw["id"], name=raw.get("name") or raw["id"], operator=None,
                category=AUTOMATION, purpose=None,
            )
            for token in raw.get("ua_tokens") or []:
                raw_tokens.append((token.lower(), entry))
        raw_tokens.sort(key=lambda item: -len(item[0]))
        self._raw_tokens = raw_tokens

        self._ua_cache: dict[str, Entry | None] = {}
        self._ip_cache: dict[tuple[str, str], bool | None] = {}

    # ------------------------------------------------------------------

    def _match_ua(self, ua: str) -> Entry | None:
        cached = self._ua_cache.get(ua, False)
        if cached is not False:
            return cached  # type: ignore[return-value]
        lowered = ua.lower()
        found: Entry | None = None
        if lowered:
            for token, entry in self._tokens:
                if token in lowered:
                    found = entry
                    break
            else:
                for token, entry in self._raw_tokens:
                    if token in lowered:
                        found = entry
                        break
        if len(self._ua_cache) < 100_000:
            self._ua_cache[ua] = found
        return found

    def _ip_in(self, entry: Entry, ip: str) -> bool | None:
        """True/False membership, ``None`` when the IP is not parseable."""
        key = (entry.id, ip)
        if key in self._ip_cache:
            return self._ip_cache[key]
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            result: bool | None = None
        else:
            if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            result = any(
                address.version == net.version and address in net for net in entry.networks
            )
        if len(self._ip_cache) < 200_000:
            self._ip_cache[key] = result
        return result

    def classify(self, ua: str, ip: str) -> Classification:
        """Classify one request. Never raises."""
        entry = self._match_ua(ua or "")
        if entry is None:
            return _HUMAN
        if entry.category == AUTOMATION:
            return Classification(id=entry.id, name=entry.name, category=AUTOMATION)
        if not entry.has_ranges:
            status = UNVERIFIABLE
        else:
            inside = self._ip_in(entry, ip)
            status = UNVERIFIABLE if inside is None else (VERIFIED if inside else IMPERSONATOR)
        return Classification(
            id=entry.id,
            name=entry.name,
            category=entry.category,
            purpose=entry.purpose,
            operator=entry.operator,
            status=status,
        )
