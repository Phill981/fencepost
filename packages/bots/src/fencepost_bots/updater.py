"""Refresh the published IP ranges in ``bots.json``.

For every family or search engine that carries an ``ip_ranges_url``, the
updater fetches the operator's published ranges, normalizes them to CIDR
strings, and diffs them against what the table currently holds. If anything
changed it bumps the table version (``v<date>.<n>``), rewrites ``bots.json``
and prepends a CHANGELOG entry.

Supported upstream formats:

* ``{"prefixes": [{"ipv4Prefix": "..."} | {"ipv6Prefix": "..."}]}``
  (OpenAI, Google, Bing all publish this shape)
* a bare JSON list of CIDR strings
"""

from __future__ import annotations

import datetime as _dt
import ipaddress
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from fencepost_bots.loader import VERSION_RE, BotsFile, dump, load

_VERSION_PARTS_RE = re.compile(r"^v(\d{4}\.\d{2}\.\d{2})\.(\d+)$")


@dataclass(slots=True)
class EntryDiff:
    """Ranges added and removed for one family or search engine."""

    id: str
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


@dataclass(slots=True)
class UpdateResult:
    """Outcome of one updater run."""

    old_version: str
    new_version: str
    diffs: list[EntryDiff] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    dry_run: bool = False

    @property
    def changed(self) -> bool:
        return bool(self.diffs)


def parse_ranges(payload: Any) -> list[str]:
    """Normalize an upstream IP-range document to a sorted list of CIDRs.

    Unknown or malformed entries are skipped rather than fatal: one bad
    prefix in an operator's file must not block the rest of the update.
    """
    candidates: list[str] = []
    if isinstance(payload, dict):
        items = payload.get("prefixes") or payload.get("ranges") or []
        for item in items:
            if isinstance(item, dict):
                for key in ("ipv4Prefix", "ipv6Prefix", "prefix"):
                    value = item.get(key)
                    if isinstance(value, str):
                        candidates.append(value)
            elif isinstance(item, str):
                candidates.append(item)
    elif isinstance(payload, list):
        candidates = [item for item in payload if isinstance(item, str)]

    cidrs: set[str] = set()
    for candidate in candidates:
        try:
            cidrs.add(str(ipaddress.ip_network(candidate, strict=False)))
        except ValueError:
            continue
    return sorted(cidrs)


def bump_version(current: str, today: _dt.date | None = None) -> str:
    """Compute the next table version: ``v<today>.<n>``.

    Same-day re-releases increment ``n``; a new day resets it to 1.
    """
    if not VERSION_RE.match(current):
        raise ValueError(f"not a valid table version: {current!r}")
    today = today or _dt.date.today()
    date_part = today.strftime("%Y.%m.%d")
    match = _VERSION_PARTS_RE.match(current)
    if match and match.group(1) == date_part:
        return f"v{date_part}.{int(match.group(2)) + 1}"
    return f"v{date_part}.1"


def _diff_entry(entry: Any, new_ranges: list[str]) -> EntryDiff | None:
    old = set(entry.ip_ranges)
    new = set(new_ranges)
    if old == new:
        return None
    return EntryDiff(
        id=entry.id,
        added=sorted(new - old),
        removed=sorted(old - new),
    )


def _changelog_entry(result: UpdateResult, today: _dt.date) -> str:
    lines = [f"## {result.new_version} — {today.isoformat()}", ""]
    for diff in result.diffs:
        lines.append(f"- `{diff.id}`: +{len(diff.added)} ranges, -{len(diff.removed)} ranges")
    for entry_id, error in sorted(result.errors.items()):
        lines.append(f"- `{entry_id}`: fetch failed ({error})")
    return "\n".join(lines) + "\n"


def _prepend_changelog(path: Path, entry: str) -> None:
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if existing.startswith("# "):
        # Keep the top-level heading at the top.
        heading, _, rest = existing.partition("\n")
        existing = rest.lstrip("\n")
        path.write_text(f"{heading}\n\n{entry}\n{existing}", encoding="utf-8")
    else:
        path.write_text(f"{entry}\n{existing}", encoding="utf-8")


def update(
    path: str | Path,
    *,
    changelog_path: str | Path | None = None,
    client: httpx.Client | None = None,
    dry_run: bool = False,
    today: _dt.date | None = None,
) -> UpdateResult:
    """Run one update pass over ``bots.json``.

    ``client`` is injectable so tests (and callers behind proxies) never
    depend on real network access.
    """
    path = Path(path)
    changelog = Path(changelog_path) if changelog_path else path.parent / "CHANGELOG.md"
    today = today or _dt.date.today()

    bots: BotsFile = load(path)
    result = UpdateResult(old_version=bots.version, new_version=bots.version, dry_run=dry_run)

    own_client = client is None
    client = client or httpx.Client(timeout=10.0, follow_redirects=True)
    try:
        for entry in [*bots.families, *bots.search_engines]:
            if not entry.ip_ranges_url:
                continue
            try:
                response = client.get(entry.ip_ranges_url)
                response.raise_for_status()
                new_ranges = parse_ranges(response.json())
            except Exception as exc:  # noqa: BLE001 - any upstream failure is non-fatal
                result.errors[entry.id] = f"{type(exc).__name__}: {exc}"
                continue
            diff = _diff_entry(entry, new_ranges)
            if diff is not None:
                entry.ip_ranges = new_ranges
                result.diffs.append(diff)
    finally:
        if own_client:
            client.close()

    if result.changed:
        result.new_version = bump_version(bots.version, today)
        bots.version = result.new_version
        if not dry_run:
            dump(bots, path)
            _prepend_changelog(changelog, _changelog_entry(result, today))
    return result


if __name__ == "__main__":  # pragma: no cover - thin shim for `python -m`
    from fencepost_bots.cli import main

    raise SystemExit(main())
