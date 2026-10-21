"""Aggregate classified requests and render them as a terminal table or JSON."""

from __future__ import annotations

import os
import re
import textwrap
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from fencepost_cli import __version__
from fencepost_cli.classify import (
    AI,
    AUTOMATION,
    HUMAN,
    IMPERSONATOR,
    SEARCH,
    UNVERIFIABLE,
    VERIFIED,
    Classification,
    Classifier,
)
from fencepost_cli.parsers import ParseStats, Record

JSON_SCHEMA = "fencepost-cli/report@1"
FOOTER = "Want to act on this per route? Fencepost does it from one middleware: https://fencepost.dev"
NOTE_OFFLINE = (
    "Verified = IP inside the operator's published ranges. No reverse DNS lookups were made "
    "(this tool never uses the network), so crawlers that only verify by rDNS show as "
    "unverifiable."
)
NOTE_DASH = (
    "A '-' under VERIFIED/IMPERSONATOR means the operator publishes no IP ranges, so its "
    "user agent cannot be checked offline."
)
DEFAULT_TOP = 10
TOP_PATHS = 3


# --------------------------------------------------------------------------
# Aggregation
# --------------------------------------------------------------------------


def _path_key(path: str) -> str:
    return path.split("?", 1)[0].split("#", 1)[0] or "/"


@dataclass(slots=True)
class FamilyStats:
    id: str
    name: str
    category: str
    purpose: str | None
    operator: str | None
    requests: int = 0
    verified: int = 0
    impersonator: int = 0
    unverifiable: int = 0
    bytes: int = 0
    paths: Counter[str] = field(default_factory=Counter)


@dataclass(slots=True)
class ImpersonatorStats:
    id: str
    name: str
    ip: str
    requests: int = 0
    user_agent: str = ""
    paths: Counter[str] = field(default_factory=Counter)


class Analysis:
    def __init__(self, classifier: Classifier) -> None:
        self.classifier = classifier
        self.sources: list[ParseStats] = []
        self.requests = 0
        self.by_category: Counter[str] = Counter()
        self.bytes_by_category: Counter[str] = Counter()
        self.has_bytes = False
        #: requests per category whose log line carried a bytes field
        self.bytes_known: Counter[str] = Counter()
        self.families: dict[str, FamilyStats] = {}
        self.impersonators: dict[tuple[str, str], ImpersonatorStats] = {}

    def add_source(self, stats: ParseStats, records: Iterable[Record]) -> None:
        self.sources.append(stats)
        for record in records:
            self.add(record, self.classifier.classify(record.ua, record.ip))

    def add(self, record: Record, result: Classification) -> None:
        self.requests += 1
        self.by_category[result.category] += 1
        size = record.bytes or 0
        if record.bytes is not None:
            self.has_bytes = True
            self.bytes_known[result.category] += 1
            self.bytes_by_category[result.category] += size

        fam = self.families.get(result.id)
        if fam is None:
            fam = self.families[result.id] = FamilyStats(
                id=result.id,
                name=result.name,
                category=result.category,
                purpose=result.purpose,
                operator=result.operator,
            )
        fam.requests += 1
        fam.bytes += size
        path = _path_key(record.path)
        fam.paths[path] += 1
        if result.status == VERIFIED:
            fam.verified += 1
        elif result.status == UNVERIFIABLE:
            fam.unverifiable += 1
        elif result.status == IMPERSONATOR:
            fam.impersonator += 1
            key = (result.id, record.ip)
            imp = self.impersonators.get(key)
            if imp is None:
                imp = self.impersonators[key] = ImpersonatorStats(
                    id=result.id, name=result.name, ip=record.ip, user_agent=record.ua
                )
            imp.requests += 1
            imp.paths[path] += 1

    # -- derived numbers ------------------------------------------------

    @property
    def lines(self) -> int:
        return sum(s.lines for s in self.sources)

    @property
    def malformed(self) -> int:
        return sum(s.malformed for s in self.sources)

    @property
    def automated(self) -> int:
        return self.requests - self.by_category[HUMAN]

    @property
    def impersonator_requests(self) -> int:
        return sum(i.requests for i in self.impersonators.values())

    def pct(self, n: int) -> float:
        return round(100.0 * n / self.requests, 1) if self.requests else 0.0

    def ranked_families(self) -> list[FamilyStats]:
        """Automated entries by request count; the human bucket is excluded."""
        rows = [f for f in self.families.values() if f.category != HUMAN]
        return sorted(rows, key=lambda f: (-f.requests, f.name.lower()))

    def ranked_impersonators(self) -> list[ImpersonatorStats]:
        return sorted(self.impersonators.values(), key=lambda i: (-i.requests, i.name, i.ip))


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def human_bytes(n: int) -> str:
    value = float(n)
    for unit in ("B", "kB", "MB", "GB", "TB"):
        if value < 1000 or unit == "TB":
            return f"{int(value)} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1000
    return f"{n} B"  # pragma: no cover


def purpose_label(fam: FamilyStats) -> str:
    if fam.category == AI:
        return f"AI {fam.purpose}" if fam.purpose else "AI crawler"
    if fam.category == SEARCH:
        return "search engine"
    if fam.category == AUTOMATION:
        return "unverified automation"
    return "-"


def use_color(mode: str, stream: Any) -> bool:
    if mode == "always":
        return True
    if mode == "never":
        return False
    if os.environ.get("NO_COLOR"):
        return False
    isatty = getattr(stream, "isatty", None)
    return bool(isatty and isatty())


class Style:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.enabled and text else text

    def bold(self, t: str) -> str:
        return self._wrap("1", t)

    def dim(self, t: str) -> str:
        return self._wrap("2", t)

    def red(self, t: str) -> str:
        return self._wrap("31", t)

    def alert(self, t: str) -> str:
        return self._wrap("1;37;41", t)

    def green(self, t: str) -> str:
        return self._wrap("32", t)

    def yellow(self, t: str) -> str:
        return self._wrap("33", t)

    def cyan(self, t: str) -> str:
        return self._wrap("36", t)


#: Control and format characters: a log line is attacker-controlled, and an
#: escape sequence or bidi override in a path or address must not reach the
#: terminal (it could recolour, rewrite or hide the report).
_UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")


def _escape(m: re.Match[str]) -> str:
    code = ord(m.group())
    return f"\\x{code:02x}" if code < 0x100 else f"\\u{code:04x}"


def safe(text: object) -> str:
    """Log-derived text made printable: unsafe characters shown as escapes."""
    return _UNSAFE.sub(_escape, str(text))


def _pad(text: str, width: int, styled: str | None = None, right: bool = False) -> str:
    """Pad by the plain text's length so ANSI codes do not break alignment."""
    gap = " " * max(0, width - len(text))
    shown = styled if styled is not None else text
    return gap + shown if right else shown + gap


def _truncate(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


# --------------------------------------------------------------------------
# Text report
# --------------------------------------------------------------------------


def render_text(
    analysis: Analysis,
    *,
    color: bool = False,
    top: int | None = None,
    footer: bool = True,
) -> str:
    s = Style(color)
    top = DEFAULT_TOP if top is None else top
    out: list[str] = []
    a = analysis

    out.append(s.bold("fencepost") + s.dim(" · who is crawling me"))
    for src in a.sources:
        bits = [f"{safe(src.source)} ({src.format})", f"{src.lines:,} lines"]
        if src.malformed:
            bits.append(s.yellow(f"{src.malformed:,} malformed skipped"))
        out.append(s.dim("  ") + s.dim(" · ").join(bits))
    out.append(s.dim(f"  bots table {a.classifier.version or 'unknown'}"))
    out.append("")

    if not a.requests:
        out.append("No requests could be parsed. Try --format combined|json|caddy.")
        return "\n".join(out) + "\n"

    # -- totals -------------------------------------------------------------
    total_rows = [
        ("Requests", a.requests, None),
        ("Automated", a.automated, a.pct(a.automated)),
        ("  AI crawlers", a.by_category[AI], a.pct(a.by_category[AI])),
        ("  Search engines", a.by_category[SEARCH], a.pct(a.by_category[SEARCH])),
        ("  Unverified automation", a.by_category[AUTOMATION], a.pct(a.by_category[AUTOMATION])),
        ("Human or unknown", a.by_category[HUMAN], a.pct(a.by_category[HUMAN])),
    ]
    label_w = max(len(r[0]) for r in total_rows)
    num_w = max(len(f"{r[1]:,}") for r in total_rows)
    for label, n, pct in total_rows:
        num = f"{n:,}"
        line = "  " + _pad(label, label_w) + "  " + _pad(num, num_w, s.bold(num), right=True)
        if pct is not None:
            line += "  " + _pad(f"{pct:.1f}%", 6, right=True)
        if label.strip() == "AI crawlers":
            line = s.cyan(line) if color else line
        out.append(line)

    if a.bytes_known[AI]:
        total_bytes = sum(a.bytes_by_category.values())
        ai_bytes = a.bytes_by_category[AI]
        share = f" ({100.0 * ai_bytes / total_bytes:.1f}% of all bytes)" if total_bytes else ""
        out.append("")
        out.append("  " + s.bold(f"AI crawlers transferred {human_bytes(ai_bytes)}") + share)
    out.append("")

    # -- impersonators (the wow moment) -------------------------------------
    imps = a.ranked_impersonators()
    if imps:
        n_ips = len(imps)
        head = (
            f" {a.impersonator_requests:,} IMPERSONATOR REQUEST"
            f"{'S' if a.impersonator_requests != 1 else ''} FROM {n_ips} IP"
            f"{'S' if n_ips != 1 else ''} "
        )
        out.append(s.alert(head))
        out.append(
            s.red("  The user agent claims a known crawler, but the IP is outside the ranges")
        )
        out.append(s.red("  that crawler's operator publishes. Somebody is wearing a costume."))
        out.append("")
        name_w = max(len("CLAIMS TO BE"), *(len(safe(i.name)) for i in imps[:top]))
        ip_w = max(len("FROM IP"), *(len(safe(i.ip)) for i in imps[:top]))
        out.append(
            "  "
            + s.dim(_pad("CLAIMS TO BE", name_w))
            + "  "
            + s.dim(_pad("FROM IP", ip_w))
            + "  "
            + s.dim(_pad("REQS", 6, right=True))
            + "  "
            + s.dim("PATHS")
        )
        for imp in imps[:top]:
            paths = ", ".join(safe(p) for p, _ in imp.paths.most_common(TOP_PATHS))
            reqs = f"{imp.requests:,}"
            name = safe(imp.name)
            out.append(
                "  "
                + _pad(name, name_w, s.red(s.bold(name)))
                + "  "
                + _pad(safe(imp.ip), ip_w)
                + "  "
                + _pad(reqs, 6, right=True)
                + "  "
                + s.dim(_truncate(paths, 60))
            )
        if len(imps) > top:
            out.append(s.dim(f"  … and {len(imps) - top} more IPs (use --top or --json)"))
        out.append("")
    else:
        checked = sum(f.verified for f in a.families.values())
        if checked:
            out.append(
                s.green(
                    f"  No impersonators: all {checked:,} requests from crawlers with published "
                    "ranges came from inside them."
                )
            )
            out.append("")

    # -- families table -----------------------------------------------------
    fams = a.ranked_families()
    if fams:
        out.append(s.bold("WHO IS CRAWLING YOU"))
        shown = fams[:top]
        headers = ("FAMILY", "PURPOSE", "REQS", "SHARE", "VERIFIED", "IMPERSONATOR")
        names = [safe(f.name + (f" ({f.operator})" if f.operator else "")) for f in shown]
        name_w = max(len(headers[0]), *(len(n) for n in names))
        purp_w = max(len(headers[1]), *(len(purpose_label(f)) for f in shown))
        reqs_w = max(len(headers[2]), *(len(f"{f.requests:,}") for f in shown))
        out.append(
            "  "
            + s.dim(_pad(headers[0], name_w))
            + "  "
            + s.dim(_pad(headers[1], purp_w))
            + "  "
            + s.dim(_pad(headers[2], reqs_w, right=True))
            + "  "
            + s.dim(_pad(headers[3], 6, right=True))
            + "  "
            + s.dim(_pad(headers[4], 8, right=True))
            + "  "
            + s.dim(headers[5])
        )
        for fam, name in zip(shown, names, strict=True):
            checkable = fam.verified + fam.impersonator
            if fam.category == AUTOMATION:
                ver, imp_txt = "", ""
            elif checkable == 0:
                ver, imp_txt = "-", "-"
            else:
                ver, imp_txt = f"{fam.verified:,}", f"{fam.impersonator:,}"
            imp_styled = s.red(s.bold(imp_txt)) if fam.impersonator else imp_txt
            ver_styled = s.green(ver) if fam.verified else ver
            reqs = f"{fam.requests:,}"
            share = f"{a.pct(fam.requests):.1f}%"
            name_styled = s.bold(name) if fam.category == AI else name
            out.append(
                "  "
                + _pad(name, name_w, name_styled)
                + "  "
                + _pad(purpose_label(fam), purp_w)
                + "  "
                + _pad(reqs, reqs_w, right=True)
                + "  "
                + _pad(share, 6, right=True)
                + "  "
                + _pad(ver, 8, ver_styled, right=True)
                + "  "
                + _pad(imp_txt, 12, imp_styled)
            )
            paths = "  ·  ".join(f"{safe(p)} ({n:,})" for p, n in fam.paths.most_common(TOP_PATHS))
            out.append("    " + s.dim(_truncate(paths, 96)))
        if len(fams) > top:
            rest = fams[top:]
            rest_reqs = sum(f.requests for f in rest)
            out.append(
                s.dim(
                    f"  … {len(rest)} more ({rest_reqs:,} requests, {a.pct(rest_reqs):.1f}%); "
                    "use --top"
                )
            )
        out.append("")

    for chunk in textwrap.wrap(NOTE_OFFLINE + " " + NOTE_DASH, 86):
        out.append(s.dim("  " + chunk))
    if footer:
        out.append("")
        out.append(FOOTER)
    return "\n".join(line.rstrip() for line in out) + "\n"


# --------------------------------------------------------------------------
# JSON report
# --------------------------------------------------------------------------


def to_json(analysis: Analysis, *, top: int | None = None) -> dict[str, Any]:
    a = analysis
    fams = a.ranked_families()
    imps = a.ranked_impersonators()
    if top is not None:
        fams, imps = fams[:top], imps[:top]

    bytes_block: dict[str, Any] | None = None
    if a.has_bytes:
        bytes_block = {
            "total": sum(a.bytes_by_category.values()),
            "ai_crawlers": a.bytes_by_category[AI],
            "search_engines": a.bytes_by_category[SEARCH],
            "unverified_automation": a.bytes_by_category[AUTOMATION],
            "human_or_unknown": a.bytes_by_category[HUMAN],
        }

    human = a.families.get("human")
    return {
        "schema": JSON_SCHEMA,
        "generator": f"fencepost-cli {__version__}",
        "bots_table_version": a.classifier.version,
        "sources": [
            {
                "source": src.source,
                "format": src.format,
                "lines": src.lines,
                "parsed": src.parsed,
                "malformed": src.malformed,
            }
            for src in a.sources
        ],
        "totals": {
            "lines": a.lines,
            "requests": a.requests,
            "malformed": a.malformed,
            "automated": a.automated,
            "automated_pct": a.pct(a.automated),
            "ai_crawlers": a.by_category[AI],
            "ai_crawlers_pct": a.pct(a.by_category[AI]),
            "search_engines": a.by_category[SEARCH],
            "unverified_automation": a.by_category[AUTOMATION],
            "human_or_unknown": a.by_category[HUMAN],
            "impersonator_requests": a.impersonator_requests,
            "impersonator_ips": len(a.impersonators),
        },
        "bytes": bytes_block,
        "families": [
            {
                "id": f.id,
                "name": f.name,
                "operator": f.operator,
                "category": f.category,
                "purpose": f.purpose,
                "requests": f.requests,
                "share_pct": a.pct(f.requests),
                "verified": f.verified,
                "impersonator": f.impersonator,
                "unverifiable": f.unverifiable,
                "bytes": f.bytes if a.has_bytes else None,
                "top_paths": [
                    {"path": p, "requests": n} for p, n in f.paths.most_common(TOP_PATHS)
                ],
            }
            for f in fams
        ],
        "human_or_unknown": {
            "requests": human.requests if human else 0,
            "top_paths": [
                {"path": p, "requests": n}
                for p, n in (human.paths.most_common(TOP_PATHS) if human else [])
            ],
        },
        "impersonators": [
            {
                "claims": i.id,
                "name": i.name,
                "ip": i.ip,
                "requests": i.requests,
                "user_agent": i.user_agent,
                "top_paths": [
                    {"path": p, "requests": n} for p, n in i.paths.most_common(TOP_PATHS)
                ],
            }
            for i in imps
        ],
        "notes": [NOTE_OFFLINE, NOTE_DASH],
    }
