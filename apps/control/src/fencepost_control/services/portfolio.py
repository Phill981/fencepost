"""Agency / multi-site portfolio: every site of an org on one screen.

``portfolio_live`` aggregates the org's sites from ClickHouse with exactly
three queries — one grouped by site for the current window, one for the
previous window (deltas), one for trend buckets — never one round trip per
site. Classification reuses services.classification via the dashboard_stats
row helpers, so "automated" / "verified" mean the same thing as on Overview.

``portfolio_demo`` is the deterministic fallback (``demo: true``) when
ClickHouse is absent or errors; ``seed_demo_portfolio`` adds a few extra demo
sites to the lab's demo org so the portfolio has more than one row.

Delta semantics: ``requests`` and ``blocked`` are percent change vs the
previous window; ``automatedPct``, ``blockedPct`` and ``verifiedPct`` are
percentage-point differences (a % change of a % is unreadable).
"""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.db import utcnow
from fencepost_control.models import AlertEvent, Org, Policy, Site
from fencepost_control.services.classification import HUMAN_SCORE_MAX, is_automated
from fencepost_control.services.clickhouse import (
    ClickHouse,
    Window,
    epoch_utc,
    format_ch_datetime,
    parse_ch_datetime,
    weighted,
    window_for,
)
from fencepost_control.services.dashboard_stats import (
    Catalog,
    _classify_row,
    _display_name,
    _iso,
    _pct_change,
)
from fencepost_control.services.heartbeat import heartbeat_state, last_seen_by_site
from fencepost_control.services.policy_compiler import compile_policy

VERIFIED_CLASSES = ("verified_search", "verified_ai_crawler")

#: Family values that name nothing; never shown as a site's top family.
_NO_FAMILY = ("", "unknown", "-", "none")


@dataclass(frozen=True)
class SiteInfo:
    """What the portfolio needs to know about a site from Postgres."""

    id: str
    name: str
    domains: list[str]
    status: str
    mode: str  # monitor / enforce (latest compiled policy, else site.default_mode)
    alerts24h: int
    #: SDK heartbeat from Postgres (services/heartbeat.py): ok / stale / never.
    sdk_heartbeat: str = "never"
    sdk_last_seen: str | None = None


# --------------------------------------------------------------------------
# Postgres side: sites, modes, alert counts (one query each)
# --------------------------------------------------------------------------

async def site_infos(db: AsyncSession, sites: list[Site]) -> list[SiteInfo]:
    """Mode + 24h alert count for each site: two queries total, not two per site."""
    ids = [s.id for s in sites]
    modes: dict[str, tuple[int, str]] = {}
    alerts: dict[str, int] = {}
    if ids:
        policies = (
            await db.execute(
                select(Policy.site_id, Policy.version, Policy.compiled_json).where(
                    Policy.site_id.in_(ids), Policy.is_draft.is_(False)
                )
            )
        ).all()
        for site_id, version, compiled in policies:
            mode = (compiled or {}).get("default_mode")
            if mode and version >= modes.get(site_id, (-1, ""))[0]:
                modes[site_id] = (version, mode)
        since = utcnow() - timedelta(hours=24)
        alert_rows = (
            await db.execute(
                select(AlertEvent.site_id, func.count())
                .where(AlertEvent.site_id.in_(ids), AlertEvent.fired_at >= since)
                .group_by(AlertEvent.site_id)
            )
        ).all()
        alerts = {site_id: int(n) for site_id, n in alert_rows}
    now = utcnow()
    seen = await last_seen_by_site(db, sites)
    return [
        SiteInfo(
            id=s.id,
            name=s.name,
            domains=list(s.domains or []),
            status=s.status,
            mode=modes.get(s.id, (0, s.default_mode or "monitor"))[1],
            alerts24h=alerts.get(s.id, 0),
            sdk_heartbeat=heartbeat_state(seen.get(s.id), now),
            sdk_last_seen=_iso(seen[s.id]) if s.id in seen else None,
        )
        for s in sites
    ]


# --------------------------------------------------------------------------
# Live (ClickHouse)
# --------------------------------------------------------------------------

def _array_param(values: list[str]) -> str:
    """ClickHouse Array(String) literal for an HTTP query parameter."""
    escaped = (v.replace("\\", "\\\\").replace("'", "\\'") for v in values)
    return "[" + ",".join(f"'{v}'" for v in escaped) + "]"


_WHERE = "site_id IN {sites:Array(String)} AND ts >= {from:DateTime} AND ts < {to:DateTime}"


def _params(site_ids: list[str], win: Window) -> dict[str, str]:
    return {
        "sites": _array_param(site_ids),
        "from": format_ch_datetime(win.start),
        "to": format_ch_datetime(win.end),
    }


def _grouped_sql() -> str:
    return (
        f"SELECT site_id, family, verified, score < {HUMAN_SCORE_MAX} AS low_score, verdict, "
        # c is real requests (sample-weighted), not event rows.
        f"{weighted()} AS c, max(ts) AS last_ts FROM events WHERE {_WHERE} "
        "GROUP BY site_id, family, verified, low_score, verdict FORMAT JSON"
    )


def _empty_agg() -> dict:
    return {"requests": 0, "automated": 0, "blocked": 0, "verified": 0,
            "families": {}, "last": None}


def _aggregate(rows: list[dict], catalog: Catalog) -> dict[str, dict]:
    per_site: dict[str, dict] = {}
    for row in rows:
        agg = per_site.setdefault(str(row["site_id"]), _empty_agg())
        count = int(row["c"])
        cls = _classify_row(row, catalog)
        agg["requests"] += count
        if is_automated(cls):
            agg["automated"] += count
            family = str(row.get("family") or "")
            if family.strip().lower() not in _NO_FAMILY:
                fam = _display_name(catalog, family)
                agg["families"][fam] = agg["families"].get(fam, 0) + count
        if cls in VERIFIED_CLASSES:
            agg["verified"] += count
        if row.get("verdict") == "block":
            agg["blocked"] += count
        if row.get("last_ts"):
            ts = parse_ch_datetime(str(row["last_ts"]))
            if agg["last"] is None or ts > agg["last"]:
                agg["last"] = ts
    return per_site


def _pct(part: int, whole: int) -> float:
    return 0.0 if whole == 0 else round(part / whole * 100, 1)


def _metrics(agg: dict) -> dict:
    return {
        "requests": agg["requests"],
        "automatedPct": _pct(agg["automated"], agg["requests"]),
        "blocked": agg["blocked"],
        "blockedPct": _pct(agg["blocked"], agg["requests"]),
        # Same definition as overview: share of automated traffic that verified.
        "verifiedPct": _pct(agg["verified"], agg["automated"]),
    }


def _delta(cur: dict, prev: dict) -> dict:
    if prev["requests"] == 0:  # nothing to compare against (new site / first window)
        return dict.fromkeys(("requests", "automatedPct", "blocked", "blockedPct",
                              "verifiedPct"), 0.0)
    return {
        "requests": _pct_change(cur["requests"], prev["requests"]),
        "automatedPct": round(cur["automatedPct"] - prev["automatedPct"], 1),
        "blocked": _pct_change(cur["blocked"], prev["blocked"]),
        "blockedPct": round(cur["blockedPct"] - prev["blockedPct"], 1),
        "verifiedPct": round(cur["verifiedPct"] - prev["verifiedPct"], 1),
    }


def _site_row(info: SiteInfo, cur: dict, prev: dict, trend: list[int]) -> dict:
    cur_m = _metrics(cur)
    prev_m = _metrics(prev)
    last = cur["last"] or prev["last"]
    top = max(cur["families"], key=cur["families"].get, default=None)
    return {
        "id": info.id,
        "name": info.name,
        "domains": info.domains,
        "status": info.status,
        "mode": info.mode,
        **cur_m,
        "trend": trend,
        "topFamily": top,
        "alerts24h": info.alerts24h,
        "lastEvent": _iso(last) if last else None,
        "sdkHeartbeat": info.sdk_heartbeat,
        "sdkLastSeen": info.sdk_last_seen,
        "delta": _delta(cur_m, prev_m),
    }


def _totals(rows: list[dict]) -> dict:
    requests = sum(r["requests"] for r in rows)
    automated = sum(r["requests"] * r["automatedPct"] / 100 for r in rows)
    return {
        "sites": len(rows),
        "requests": requests,
        "automatedPct": 0.0 if requests == 0 else round(automated / requests * 100, 1),
        "blocked": sum(r["blocked"] for r in rows),
        "alerts24h": sum(r["alerts24h"] for r in rows),
    }


async def portfolio_live(
    ch: ClickHouse,
    infos: list[SiteInfo],
    range_key: str,
    catalog: Catalog,
    now: datetime | None = None,
) -> dict:
    """Three ClickHouse queries for any number of sites."""
    now = now or utcnow()
    ids = [i.id for i in infos]
    cur_win = window_for(range_key, now=now, periods_back=0)
    prev_win = window_for(range_key, now=now, periods_back=1)
    if ids:
        # rows_for: one query per data region (RegionalClickHouse) or one in
        # total (a plain client); every query groups by site_id, so the
        # per-region rows simply concatenate and _totals sums them in Python.
        cur_rows = await ch.rows_for(ids, _grouped_sql(), lambda part: _params(part, cur_win))
        prev_rows = await ch.rows_for(ids, _grouped_sql(), lambda part: _params(part, prev_win))
        trend_rows = await ch.rows_for(
            ids,
            f"SELECT site_id, toStartOfInterval(ts, INTERVAL {cur_win.step_s} SECOND) AS bucket, "
            f"{weighted()} AS c FROM events WHERE {_WHERE} GROUP BY site_id, bucket FORMAT JSON",
            lambda part: _params(part, cur_win),
        )
    else:
        cur_rows = prev_rows = trend_rows = []

    cur = _aggregate(cur_rows, catalog)
    prev = _aggregate(prev_rows, catalog)
    trends: dict[str, list[int]] = {}
    for row in trend_rows:
        bucket = parse_ch_datetime(str(row["bucket"]))
        idx = (epoch_utc(bucket) - epoch_utc(cur_win.start)) // cur_win.step_s
        if not 0 <= idx < cur_win.count:
            continue
        trends.setdefault(str(row["site_id"]), [0] * cur_win.count)[idx] += int(row["c"])

    sites = [
        _site_row(
            info,
            cur.get(info.id, _empty_agg()),
            prev.get(info.id, _empty_agg()),
            trends.get(info.id, [0] * cur_win.count),
        )
        for info in infos
    ]
    return {"range": range_key, "sites": sites, "totals": _totals(sites)}


# --------------------------------------------------------------------------
# Demo fallback (deterministic)
# --------------------------------------------------------------------------

#: (requests/day, automated %, blocked % of requests, verified % of automated,
#:  top family, previous-period volume factor) — cycled over the org's sites.
_DEMO_PROFILES = [
    (182_000, 41.2, 6.8, 58.4, "GPTBot", 0.91),
    (64_000, 63.5, 12.1, 44.0, "ClaudeBot", 1.08),
    (23_500, 28.9, 0.0, 71.3, "Googlebot", 0.97),
    (9_800, 77.4, 21.6, 22.5, "Bytespider", 0.64),
    (41_000, 35.0, 3.2, 66.1, "OAI-SearchBot", 1.02),
]

#: Shown when the org has no sites at all (fresh lab without seed).
DEMO_SITES = [
    SiteInfo("site_demo", "Demo Site", ["demo.fencepost.dev"], "active", "monitor", 2),
    SiteInfo("site_demo_docs", "Demo Docs", ["docs.fencepost.dev"], "active", "enforce", 0),
    SiteInfo("site_demo_shop", "Demo Shop", ["shop.fencepost.dev"], "active", "monitor", 1),
    SiteInfo("site_demo_news", "Demo News", ["news.fencepost.dev"], "active", "enforce", 3),
]

_RANGE_DAYS = {"1h": 1 / 24, "24h": 1.0, "7d": 7.0, "30d": 30.0}


def portfolio_demo(infos: list[SiteInfo], range_key: str, now: datetime | None = None) -> dict:
    now = now or utcnow()
    infos = infos or DEMO_SITES
    win = window_for(range_key, now=now)
    days = _RANGE_DAYS[range_key]
    sites = []
    for idx, info in enumerate(infos):
        per_day, auto, blk, ver, fam, prev_factor = _DEMO_PROFILES[idx % len(_DEMO_PROFILES)]
        if info.mode == "monitor":
            blk = round(blk * 0.6, 1)  # "would have" blocks only
        requests = max(1, round(per_day * days))
        blocked = round(requests * blk / 100)
        prev_requests = max(1, round(requests * prev_factor))
        rnd = random.Random(f"portfolio:{idx}:{range_key}")
        mean = requests / win.count
        trend = [max(0, round(mean * (0.75 + rnd.random() * 0.5))) for _ in range(win.count)]
        cur_m = {"requests": requests, "automatedPct": auto, "blocked": blocked,
                 "blockedPct": blk, "verifiedPct": ver}
        prev_m = {"requests": prev_requests, "automatedPct": round(auto - 1.5 + idx, 1),
                  "blocked": round(prev_requests * blk / 100), "blockedPct": blk,
                  "verifiedPct": round(ver + 0.8, 1)}
        last = win.end - timedelta(seconds=60 * (idx * 7 + 1))
        sites.append({
            "id": info.id, "name": info.name, "domains": info.domains,
            "status": info.status, "mode": info.mode, **cur_m, "trend": trend,
            "topFamily": fam, "alerts24h": info.alerts24h,
            "lastEvent": _iso(min(last, now)), "sdkHeartbeat": info.sdk_heartbeat,
            "sdkLastSeen": info.sdk_last_seen, "delta": _delta(cur_m, prev_m),
        })
    return {"range": range_key, "sites": sites, "totals": _totals(sites), "demo": True}


# --------------------------------------------------------------------------
# Lab seed: extra demo sites (idempotent)
# --------------------------------------------------------------------------

DEMO_PORTFOLIO_SITES = [
    {"name": "Demo Docs", "domain": "docs.fencepost.dev", "mode": "enforce",
     "actions": {"ai_training": "block", "ai_search": "allow"}},
    {"name": "Demo Shop", "domain": "shop.fencepost.dev", "mode": "monitor",
     "actions": {"ai_training": "block", "unverified_automation": "limit"}},
    {"name": "Demo News", "domain": "news.fencepost.dev", "mode": "enforce",
     "actions": {"ai_training": "block", "ai_agent": "limit"}},
]


async def _demo_org(session: AsyncSession) -> Org | None:
    org = await session.scalar(select(Org).where(Org.name == "Demo Org"))
    if org is not None:
        return org
    first = await session.scalar(
        select(Site).where(Site.status == "active").order_by(Site.created_at, Site.id).limit(1)
    )
    return await session.get(Org, first.org_id) if first else None


async def seed_demo_portfolio(session: AsyncSession) -> dict:
    """Add 3 demo sites (with a compiled v1 policy each) to the demo org.

    Idempotent: a site whose primary domain already exists in the org is
    skipped. Run after ``seed_demo``; the caller commits.
    """
    org = await _demo_org(session)
    if org is None:
        return {"skipped": True, "reason": "no demo org (run seed_demo first)"}
    existing = (await session.scalars(select(Site).where(Site.org_id == org.id))).all()
    domains = {d for s in existing for d in (s.domains or [])}
    created: list[str] = []
    for spec in DEMO_PORTFOLIO_SITES:
        if spec["domain"] in domains:
            continue
        # created_at = now, so the lab's "first active site" (oldest) stays put.
        site = Site(org_id=org.id, name=spec["name"], domains=[spec["domain"]],
                    default_mode=spec["mode"])
        session.add(site)
        await session.flush()
        compiled = compile_policy(
            site.id,
            1,
            {"default_mode": spec["mode"], "default_actions": spec["actions"],
             "routes": [], "allowlist": []},
        )
        session.add(Policy(site_id=site.id, version=1, compiled_json=compiled,
                           created_by="seed"))
        created.append(site.id)
    await session.flush()
    return {"org": org.id, "created": created, "skipped": len(DEMO_PORTFOLIO_SITES) - len(created)}
