"""Load and validate ``bots.json``.

The schema is intentionally strict (``extra="forbid"``, enum purposes and
verification methods, CIDR-checked IP ranges) so that a bad pull request
fails loudly in CI instead of silently shipping a broken table to SDKs.
"""

from __future__ import annotations

import ipaddress
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

#: Table versions look like ``v2026.10.14.1``: date of publication plus a
#: same-day sequence number.
VERSION_PATTERN = r"^v\d{4}\.\d{2}\.\d{2}\.\d+$"
VERSION_RE = re.compile(VERSION_PATTERN)

#: A bare, lower-case https origin: no userinfo, path, query or fragment.
_ORIGIN_RE = re.compile(r"https://[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::\d{1,5})?")

Purpose = Literal["training", "search", "agent"]
Verify = Literal["ip", "rdns", "wba", "none"]


class _Entry(BaseModel):
    """Fields shared by crawler families and search engines."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9-]+:[a-z0-9.-]+$")
    operator: str = Field(min_length=1)
    name: str = Field(min_length=1)
    ua_tokens: list[str] = Field(min_length=1)
    verify: list[Verify] = Field(min_length=1)
    ip_ranges: list[str] = Field(default_factory=list)
    ip_ranges_url: str | None = None
    doc_url: str | None = None

    @field_validator("ip_ranges")
    @classmethod
    def _valid_cidrs(cls, value: list[str]) -> list[str]:
        for cidr in value:
            try:
                ipaddress.ip_network(cidr, strict=False)
            except ValueError as exc:
                raise ValueError(f"invalid CIDR {cidr!r}: {exc}") from exc
        return value

    @field_validator("ua_tokens")
    @classmethod
    def _nonempty_tokens(cls, value: list[str]) -> list[str]:
        if any(not token.strip() for token in value):
            raise ValueError("ua_tokens must not contain empty strings")
        return value


class Family(_Entry):
    """An AI crawler family: one entry per UA token with a single purpose."""

    purpose: Purpose
    #: Web Bot Auth key-directory origins (the ``Signature-Agent`` value)
    #: that may vouch for this family. Bare ``https://host[:port]`` origins;
    #: the key directory lives at
    #: ``<origin>/.well-known/http-message-signatures-directory``. Optional:
    #: omitted when the operator publishes no verified directory.
    wba_origins: list[str] | None = None

    @field_validator("wba_origins")
    @classmethod
    def _bare_https_origins(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("wba_origins must be omitted rather than empty")
        for origin in value:
            if not _ORIGIN_RE.fullmatch(origin):
                raise ValueError(
                    f"wba_origins entry {origin!r} is not a bare https origin "
                    "(https://host[:port], lower case, no path)"
                )
        return value


class SearchEngine(_Entry):
    """A traditional search engine crawler, verified via rDNS and/or IPs."""

    rdns_suffixes: list[str] = Field(default_factory=list)


class RawTool(BaseModel):
    """An unverified automation tool UA (curl, Scrapy, ...), not an operator."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^raw:[a-z0-9.-]+$")
    name: str = Field(min_length=1)
    ua_tokens: list[str] = Field(min_length=1)


class BotsFile(BaseModel):
    """The whole ``bots.json`` document."""

    model_config = ConfigDict(extra="forbid")

    version: str = Field(pattern=VERSION_PATTERN)
    families: list[Family]
    search_engines: list[SearchEngine] = Field(default_factory=list)
    raw_tools: list[RawTool] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> BotsFile:
        for label, entries in (
            ("families", self.families),
            ("search_engines", self.search_engines),
            ("raw_tools", self.raw_tools),
        ):
            seen: set[str] = set()
            for entry in entries:
                if entry.id in seen:
                    raise ValueError(f"duplicate id {entry.id!r} in {label}")
                seen.add(entry.id)
        return self


def load(path: str | Path) -> BotsFile:
    """Load and validate a ``bots.json`` file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return BotsFile.model_validate(raw)


def dump(bots: BotsFile, path: str | Path) -> None:
    """Write a ``BotsFile`` back to disk, stable and diff-friendly."""
    data = bots.model_dump(mode="json")
    for family in data["families"]:
        # Optional and rare: keep it out of the file unless it is set.
        if family.get("wba_origins") is None:
            family.pop("wba_origins", None)
    text = json.dumps(data, indent=2, ensure_ascii=False)
    Path(path).write_text(text + "\n", encoding="utf-8")
