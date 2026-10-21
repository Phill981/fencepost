"""Human-traffic export: what share of each route's requests were people.

Web analytics (GA4, Plausible, server-log analysers) count requests or
pageviews without knowing which were automated. Fencepost does. This module
turns the events table into a per-route, per-period table a customer can lay
next to their analytics' pageviews (GA4 Data API ``pagePath`` x ``date`` /
``dateHour``; Plausible Stats API ``event:page`` x ``time:day`` / ``time:hour``)
to see how much of a naive count was bots.

Nothing here sends data anywhere: it is a read-only export. Pushing events into
GA4/Plausible would ADD pageviews (both APIs record, neither deletes or
re-labels), which is the opposite of what a customer wants; see
docs/bot-free-analytics in the report and the README section.

Counting rules
--------------
* Every volume is sample-weighted (:func:`weighted` / :func:`weighted_if`):
  the SDKs keep 1-in-10 plain allows with ``sample_rate = 10``.
* SQL only groups; Python classifies each (family, verified, low_score) slice
  with :func:`classify_event`, exactly like the dashboard, so the numbers here
  match the Overview and Routes pages.
* ``human`` is the dashboard's ``human`` class. Everything else (verified
  search / AI crawlers, unverified automation, and ``unknown`` = no family but
  a high automation score) is ``automated``.
* ``methods="get"`` (the default) keeps only GET requests, the closest
  server-side analogue of a pageview; ``"all"`` keeps every method.
"""

import csv
import io
import random
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fencepost_control.db import utcnow
from fencepost_control.services.classification import HUMAN_SCORE_MAX, classify_event
from fencepost_control.services.clickhouse import (
    ClickHouse,
    Window,
    _from_epoch,
    epoch_utc,
    format_ch_datetime,
    parse_ch_datetime,
    weighted,
)
from fencepost_control.services.dashboard_stats import Catalog, _display_name, _purpose

#: range → total seconds. Mirrors the dashboard's range keys.
RANGE_SECONDS: dict[str, int] = {
    "1h": 3_600,
    "24h": 86_400,
    "7d": 7 * 86_400,
    "30d": 30 * 86_400,
}
GRANULARITY_SECONDS: dict[str, int] = {"hour": 3_600, "day": 86_400}
TOP_FAMILIES = 3

#: The CSV header. Stable: append new columns at the end, never reorder.
CSV_COLUMNS = (
    "period_start",
    "route",
    "total_requests",
    "human_requests",
    "automated_requests",
    "automated_share",
    "verified_bot_requests",
    "unverified_automation_requests",
    "unknown_requests",
    "automated_blocked_requests",
    "top_automated_families",
)

#: Label for automated traffic that carries no family (``unknown`` class).
UNIDENTIFIED = "unidentified"


class ExportParamError(ValueError):
    """Invalid range / granularity combination (the API maps it to 422)."""


@dataclass(frozen=True)
class ExportQuery:
    range_key: str
    granularity: str
    methods: str  # "get" | "all"


def export_window(q: ExportQuery, now: datetime | None = None) -> Window:
    """[start, end) aligned to the granularity, ending at the current period's end.

    The newest (partial) period is included so "today" shows up, and the window
    reaches back far enough to cover the whole range before ``now``: right after
    midnight, 24h at day granularity is yesterday and today, not just today.
    """
    if q.range_key not in RANGE_SECONDS:
        raise ExportParamError(f"unknown range {q.range_key!r}")
    if q.granularity not in GRANULARITY_SECONDS:
        raise ExportParamError(f"unknown granularity {q.granularity!r}")
    span, step = RANGE_SECONDS[q.range_key], GRANULARITY_SECONDS[q.granularity]
    if step > span:
        raise ExportParamError(
            f"granularity {q.granularity!r} is coarser than range {q.range_key!r}; "
            "use granularity=hour"
        )
    now = now or utcnow()
    end = (epoch_utc(now) // step + 1) * step
    start = (epoch_utc(now) - span) // step * step
    count = (end - start) // step
    return Window(start=_from_epoch(start), end=_from_epoch(end), count=count, step_s=step)


def export_sql(q: ExportQuery, step_s: int) -> str:
    """One grouped slice per (period, route, family, verified, low_score, verdict).

    Only server-derived integers are formatted in; every user value is a
    ``{name:Type}`` parameter.
    """
    where = "site_id = {site:String} AND ts >= {from:DateTime} AND ts < {to:DateTime}"
    if q.methods == "get":
        where += " AND method = 'GET'"
    return (
        f"SELECT toStartOfInterval(ts, INTERVAL {int(step_s)} SECOND) AS bucket, route, "
        f"family, verified, score < {HUMAN_SCORE_MAX} AS low_score, verdict, "
        f"{weighted()} AS c "
        f"FROM events WHERE {where} "
        "GROUP BY bucket, route, family, verified, low_score, verdict FORMAT JSON"
    )


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat() + "Z"


class _Acc:
    __slots__ = ("total", "human", "verified", "unverified", "unknown", "blocked", "families")

    def __init__(self) -> None:
        self.total = self.human = self.verified = self.unverified = self.unknown = 0
        self.blocked = 0
        self.families: dict[str, int] = {}

    def add(self, cls: str, family_label: str, verdict: str, n: int) -> None:
        self.total += n
        if cls == "human":
            self.human += n
            return
        if cls in ("verified_search", "verified_ai_crawler"):
            self.verified += n
        elif cls == "unverified_automation":
            self.unverified += n
        else:
            self.unknown += n
        if verdict == "block":
            self.blocked += n
        self.families[family_label] = self.families.get(family_label, 0) + n

    def merge(self, other: "_Acc") -> None:
        self.total += other.total
        self.human += other.human
        self.verified += other.verified
        self.unverified += other.unverified
        self.unknown += other.unknown
        self.blocked += other.blocked
        for fam, n in other.families.items():
            self.families[fam] = self.families.get(fam, 0) + n

    def out(self) -> dict[str, Any]:
        automated = self.total - self.human
        top = sorted(self.families.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_FAMILIES]
        return {
            "requests": self.total,
            "human": self.human,
            "automated": automated,
            "automatedShare": round(automated / self.total, 4) if self.total else 0.0,
            "verifiedBots": self.verified,
            "unverifiedAutomation": self.unverified,
            "unknown": self.unknown,
            "automatedBlocked": self.blocked,
            # Naive count / human count: how much a bot-blind counter overstates people.
            "inflationFactor": round(self.total / self.human, 2) if self.human else None,
            "topAutomatedFamilies": [{"family": f, "requests": n} for f, n in top],
        }


def aggregate(rows: list[dict], win: Window, catalog: Catalog) -> dict[str, Any]:
    """Classify grouped slices into per-(period, route) rows + per-route totals."""
    cells: dict[tuple[int, str], _Acc] = {}
    start = epoch_utc(win.start)
    for row in rows:
        bucket = parse_ch_datetime(str(row["bucket"]))
        idx = (epoch_utc(bucket) - start) // win.step_s
        if not 0 <= idx < win.count:
            continue
        family = str(row.get("family") or "")
        verified = bool(row.get("verified"))
        score = 0 if row.get("low_score") else HUMAN_SCORE_MAX
        cls = classify_event(family, verified, score, _purpose(catalog, family))
        label = _display_name(catalog, family) if cls != "unknown" else UNIDENTIFIED
        cells.setdefault((idx, str(row["route"])), _Acc()).add(
            cls, label, str(row.get("verdict") or ""), int(row["c"])
        )
    return _assemble(cells, win)


def _assemble(cells: dict[tuple[int, str], _Acc], win: Window) -> dict[str, Any]:
    starts = win.bucket_starts()
    out_rows = []
    per_route: dict[str, _Acc] = {}
    overall = _Acc()
    for (idx, route), acc in sorted(cells.items()):
        out_rows.append({"periodStart": _iso(starts[idx]), "route": route, **acc.out()})
        per_route.setdefault(route, _Acc()).merge(acc)
        overall.merge(acc)
    routes = [{"route": r, **a.out()} for r, a in per_route.items()]
    routes.sort(key=lambda r: (-r["requests"], r["route"]))
    return {"rows": out_rows, "routes": routes, "totals": overall.out()}


async def human_traffic(
    ch: ClickHouse, site_id: str, q: ExportQuery, catalog: Catalog,
    now: datetime | None = None,
) -> dict[str, Any]:
    win = export_window(q, now)
    rows = await ch.rows(
        export_sql(q, win.step_s),
        {"site": site_id, "from": format_ch_datetime(win.start),
         "to": format_ch_datetime(win.end)},
    )
    return {**_meta(q, win), **aggregate(rows, win, catalog)}


def _meta(q: ExportQuery, win: Window) -> dict[str, Any]:
    return {
        "range": q.range_key,
        "granularity": q.granularity,
        "methods": q.methods,
        "from": _iso(win.start),
        "to": _iso(win.end),
        "weighting": "sample_rate",
    }


# --------------------------------------------------------------------------
# Demo fallback (no ClickHouse, or it failed): deterministic, same shape
# --------------------------------------------------------------------------

#: (route, human/hour, [(family label, class, /hour, blocked share)])
_DEMO_ROUTES = (
    ("/", 420, [("Googlebot", "verified", 30, 0.0), (UNIDENTIFIED, "unknown", 24, 0.0)]),
    ("/blog/*", 260, [
        ("GPTBot", "verified", 90, 1.0), ("raw:scrapy", "unverified", 70, 0.6),
        ("headless:chrome", "unverified", 45, 0.0), ("Googlebot", "verified", 25, 0.0),
    ]),
    ("/docs/*", 140, [
        ("ClaudeBot", "verified", 60, 1.0), ("Googlebot", "verified", 20, 0.0),
        (UNIDENTIFIED, "unknown", 15, 0.0),
    ]),
    ("/pricing", 80, [("headless:chrome", "unverified", 35, 0.0),
                      ("raw:python-requests", "unverified", 12, 1.0)]),
)

_DEMO_CLASS = {
    "verified": "verified_search",
    "unverified": "unverified_automation",
    "unknown": "unknown",
}


def demo_human_traffic(q: ExportQuery, site_id: str, now: datetime | None = None) -> dict:
    win = export_window(q, now)
    hours = win.step_s / 3_600
    cells: dict[tuple[int, str], _Acc] = {}
    for idx, start in enumerate(win.bucket_starts()):
        rand = random.Random(f"{site_id}:{epoch_utc(start)}:{win.step_s}")
        # Diurnal shape for humans only: bots crawl around the clock.
        human_wave = 0.6 + 0.4 * (1 - abs(12 - start.hour) / 12) if win.step_s < 86_400 else 1.0
        for route, human_ph, bots in _DEMO_ROUTES:
            acc = _Acc()
            jitter = 0.85 + 0.3 * rand.random()
            acc.add("human", "", "allow", round(human_ph * hours * human_wave * jitter))
            for label, kind, per_hour, blocked_share in bots:
                n = round(per_hour * hours * (0.7 + 0.6 * rand.random()))
                blocked = round(n * blocked_share)
                acc.add(_DEMO_CLASS[kind], label, "block", blocked)
                acc.add(_DEMO_CLASS[kind], label, "allow", n - blocked)
            cells[(idx, route)] = acc
    return {**_meta(q, win), **_assemble(cells, win), "demo": True}


# --------------------------------------------------------------------------
# CSV
# --------------------------------------------------------------------------

def _csv_cell(value: Any) -> Any:
    """Neutralise spreadsheet formula injection (route values are request data)."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def to_csv(body: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for row in body["rows"]:
        # Each part on its own: a spreadsheet may split the cell on ";".
        families = ";".join(
            _csv_cell(f"{f['family']}={f['requests']}") for f in row["topAutomatedFamilies"]
        )
        writer.writerow([_csv_cell(cell) for cell in (
            row["periodStart"], row["route"], row["requests"], row["human"], row["automated"],
            f"{row['automatedShare']:.4f}", row["verifiedBots"], row["unverifiedAutomation"],
            row["unknown"], row["automatedBlocked"], families,
        )])
    return buf.getvalue()
