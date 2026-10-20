"""Benchmarks vs similar sites + policy recommendations from shared aggregates.

PRIVACY DESIGN (this module is the boundary)
--------------------------------------------
* Consent, give-to-get: ``Org.share_benchmarks`` (default OFF). Only sites of
  consenting orgs are ever read into a cohort, and only consenting orgs get an
  answer. A non-consenting org gets ``{"available": false, "consent": false}``
  and its sites never appear in anyone's cohort.
* Cohort = active sites of consenting orgs OTHER than the requester's org (the
  requesting site and its sibling sites are excluded: a cohort a viewer partly
  knows would let them subtract their way to the rest). Narrowed to the
  requester's plan tier only when the narrowed cohort still passes k.
* k-anonymity: no aggregate is computed from fewer than :data:`K_SITES`
  distinct sites or :data:`K_ORGS` distinct orgs. Below that the answer is
  ``{"available": false, "reason": "Not enough consenting sites yet (n/5)"}``.
  For benchmarks the count is of cohort sites that actually had traffic in the
  window (a site with no requests contributes nothing, so it cannot count).
* What leaves a cohort site: per-site SHARES (automated / verified AI /
  unverified / blocked / AI-referral, as % of that site's requests) reduced to
  median, p25, p75 rounded to 1 decimal, and — for recommendations — the share
  of cohort sites whose effective action for a family is block / limit / allow.
  Never routes, IPs, counts, site or org names/ids. Cohort size is bucketed.

Benchmarks: ONE grouped ClickHouse query over the cohort + the requesting site
(the same grouped SQL as the portfolio, sample-weighted via ``weighted()``),
classified in Python with services.classification, percentiles in Python. The
AI-referral share needs the 002 ``referer_host`` column and is a second,
optional query; when it fails the metric is simply omitted.

Recommendations: the cohort's CURRENT compiled policies (Postgres). For every
catalog family the requesting site saw in the last 7 days, each cohort site's
site-wide effective action is resolved with the decision-API precedence in
api.blocked.explain_family (family override > group default; route rules are
path-scoped, so they are left out of a site-wide comparison). When at least
:data:`RECOMMEND_SHARE` of the cohort takes an action stricter or looser than
the site's own, it is recommended. A search-engine family is never recommended
for block (a family override hits the real crawler too, not just impostors).
Applying one goes through the existing ``POST /api/v1/blocked/action``.

No demo data on these paths: without ClickHouse or enough consenting sites the
answer is an honest "unavailable". :func:`seed_demo_cohort` builds a consenting
demo cohort for the LAB only.
"""

import math
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.blocked import explain_family
from fencepost_control.db import utcnow
from fencepost_control.models import BotFamily, Org, Policy, Site
from fencepost_control.services.classification import HUMAN_SCORE_MAX, group_for_event
from fencepost_control.services.clickhouse import (
    ClickHouse,
    ClickHouseError,
    format_ch_datetime,
    weighted,
    weighted_if,
    window_for,
)
from fencepost_control.services.dashboard_stats import (
    Catalog,
    _classify_row,
    _display_name,
    _lookup,
)
from fencepost_control.services.policy_compiler import compile_policy, family_alias_map
from fencepost_control.services.portfolio import _array_param, _grouped_sql, _params
from fencepost_control.services.visibility import AI_ASSISTANT_HOSTS

#: Minimum distinct sites / orgs behind any aggregate.
K_SITES = 5
K_ORGS = 3
#: Share of cohort sites that must agree before a recommendation is made.
RECOMMEND_SHARE = 0.70
BENCHMARK_RANGES = ("7d", "30d")
#: How far back "families this site sees" looks.
RECOMMEND_LOOKBACK = "7d"
MAX_RECOMMENDATIONS = 10

NO_CONSENT_REASON = (
    "Benchmarks are opt-in. Turn on benchmark sharing in Settings to compare "
    "with similar sites."
)
NO_CLICKHOUSE_REASON = "Benchmarks need traffic data (ClickHouse is not configured)."
CH_FAILED_REASON = "Traffic data is temporarily unavailable."

#: Compiled action → the three buckets recommendations reason about.
ACTION_BUCKET = {"allow": "allow", "cache": "allow", "limit": "limit", "tarpit": "limit",
                 "block": "block"}
STRICTNESS = {"allow": 0, "limit": 1, "block": 2}
VERB = {"block": "block", "limit": "rate-limit", "allow": "allow"}

#: Benchmark metrics, in display order: (key, label, what higher means).
METRICS = (
    ("automated", "Automated share", "of requests are automated"),
    ("verifiedAi", "Verified AI crawlers", "of requests are verified AI crawlers"),
    ("unverified", "Unverified automation", "of requests are unverified automation"),
    ("blocked", "Blocked share", "of requests are blocked"),
    ("aiReferral", "AI-assistant referrals", "of human visits come from AI assistants"),
)


# --------------------------------------------------------------------------
# Cohort + k-anonymity
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class CohortSite:
    id: str
    org_id: str
    plan: str


#: Stable codes of the English reasons, for the dashboard's translation.
REASON_CODES = {
    NO_CONSENT_REASON: "no_consent",
    NO_CLICKHOUSE_REASON: "no_clickhouse",
    CH_FAILED_REASON: "data_unavailable",
}


def unavailable(reason: str, *, consent: bool = True, **extra: Any) -> dict:
    out = {"available": False, "consent": consent, "reason": reason, **extra}
    if reason in REASON_CODES:
        out["reasonCode"] = REASON_CODES[reason]
    return out


async def consenting_cohort(db: AsyncSession, requester_org_id: str) -> list[CohortSite]:
    """Active sites of consenting orgs, minus every site of the requesting org."""
    rows = (
        await db.execute(
            select(Site.id, Site.org_id, Org.plan)
            .join(Org, Org.id == Site.org_id)
            .where(
                Org.share_benchmarks.is_(True),
                Site.status == "active",
                Org.id != requester_org_id,
            )
            .order_by(Site.id)
        )
    ).all()
    return [CohortSite(id=r[0], org_id=r[1], plan=r[2] or "free") for r in rows]


def meets_k(sites: list[CohortSite]) -> bool:
    return len(sites) >= K_SITES and len({s.org_id for s in sites}) >= K_ORGS


def shortfall_reason(sites: list[CohortSite]) -> str:
    if len(sites) < K_SITES:
        return f"Not enough consenting sites yet ({len(sites)}/{K_SITES})"
    orgs = len({s.org_id for s in sites})
    return f"Not enough consenting organizations yet ({orgs}/{K_ORGS})"


def shortfall(sites: list[CohortSite]) -> dict:
    """:func:`unavailable` for a cohort below k, with code and numbers."""
    orgs = len({s.org_id for s in sites})
    few_sites = len(sites) < K_SITES
    return unavailable(
        shortfall_reason(sites),
        minSites=K_SITES,
        reasonCode="few_sites" if few_sites else "few_orgs",
        reasonParams={
            "n": len(sites) if few_sites else orgs,
            "k": K_SITES if few_sites else K_ORGS,
        },
    )


def narrow_by_plan(sites: list[CohortSite], plan: str | None) -> tuple[list[CohortSite], dict]:
    """The plan-tier cohort when it still passes k, else every consenting site."""
    same = [s for s in sites if plan and s.plan == plan]
    if plan and meets_k(same):
        return same, {"label": f"Consenting sites on the {plan.capitalize()} plan", "tier": plan}
    return sites, {"label": "All consenting sites", "tier": None}


def size_range(n: int) -> str:
    """Cohort size, bucketed: the exact number of consenting customers is not shared."""
    if n < 10:
        return f"{K_SITES}–9"
    if n < 25:
        return "10–24"
    if n < 100:
        return "25–99"
    return "100+"


def size_bucket(n: int) -> str:
    return f"{size_range(n)} sites"


def cohort_out(meta: dict, n: int) -> dict:
    return {**meta, "size": size_bucket(n), "sizeRange": size_range(n)}


# --------------------------------------------------------------------------
# Percentile math
# --------------------------------------------------------------------------

def quantile(values: list[float], q: float) -> float:
    """Linear-interpolated quantile (the numpy / Excel PERCENTILE.INC default)."""
    if not values:
        raise ValueError("quantile of an empty list")
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def percentile_rank(value: float, values: list[float]) -> float:
    """Share of the cohort below ``value``, ties counted half (mid-rank), 0–100."""
    if not values:
        raise ValueError("percentile rank against an empty cohort")
    below = sum(1 for v in values if v < value)
    equal = sum(1 for v in values if v == value)
    return (below + 0.5 * equal) / len(values) * 100


def _r1(x: float) -> float:
    return round(x + 0.0, 1)


def metric_summary(site_value: float | None, cohort_values: list[float]) -> dict:
    return {
        "site": None if site_value is None else _r1(site_value),
        "median": _r1(quantile(cohort_values, 0.5)),
        "p25": _r1(quantile(cohort_values, 0.25)),
        "p75": _r1(quantile(cohort_values, 0.75)),
        "percentile": None if site_value is None
        else _r1(percentile_rank(site_value, cohort_values)),
    }


# --------------------------------------------------------------------------
# Benchmarks (ClickHouse)
# --------------------------------------------------------------------------

def site_shares(rows: list[dict], catalog: Catalog) -> dict[str, dict]:
    """Per-site request totals and class volumes from the grouped rows."""
    out: dict[str, dict] = {}
    for row in rows:
        agg = out.setdefault(
            str(row["site_id"]),
            {"requests": 0, "automated": 0, "verifiedAi": 0, "unverified": 0, "blocked": 0},
        )
        count = int(row["c"])
        cls = _classify_row(row, catalog)
        agg["requests"] += count
        if cls != "human":
            agg["automated"] += count
        if cls == "verified_ai_crawler":
            agg["verifiedAi"] += count
        if cls == "unverified_automation":
            agg["unverified"] += count
        if row.get("verdict") == "block":
            agg["blocked"] += count
    return out


def _pct(part: int, whole: int) -> float:
    return part / whole * 100


async def _referral_shares(ch: ClickHouse, ids: list[str], win) -> dict[str, float] | None:
    """% of unattributed (human-ish) visits per site that an AI assistant referred."""
    try:
        rows = await ch.rows_for(
            ids,
            "SELECT site_id, "
            f"{weighted_if('referer_host IN {hosts:Array(String)}')} AS ai, {weighted()} AS c "
            "FROM events WHERE site_id IN {sites:Array(String)} AND ts >= {from:DateTime} "
            "AND ts < {to:DateTime} AND family IN ('', 'unknown') GROUP BY site_id FORMAT JSON",
            lambda part: {**_params(part, win), "hosts": _array_param(sorted(AI_ASSISTANT_HOSTS))},
        )
    except ClickHouseError:
        return None
    return {
        str(r["site_id"]): _pct(int(r["ai"]), int(r["c"])) for r in rows if int(r["c"]) > 0
    }


async def benchmarks(
    ch: ClickHouse | None,
    db: AsyncSession,
    site: Site,
    org: Org,
    range_key: str,
    catalog: Catalog,
    now: datetime | None = None,
) -> dict:
    if not org.share_benchmarks:
        return unavailable(NO_CONSENT_REASON, consent=False)
    cohort = await consenting_cohort(db, org.id)
    if not meets_k(cohort):  # cheap pre-check: no query when it cannot pass
        return shortfall(cohort)
    if ch is None:
        return unavailable(NO_CLICKHOUSE_REASON)

    win = window_for(range_key, now=now or utcnow())
    ids = [site.id, *(s.id for s in cohort)]
    try:
        # Cohorts may span data regions: each region's store returns per-site
        # aggregates for its own sites only, merged here (services/regions.py).
        rows = await ch.rows_for(ids, _grouped_sql(), lambda part: _params(part, win))
    except ClickHouseError:
        return unavailable(CH_FAILED_REASON)
    per_site = site_shares(rows, catalog)

    active = [s for s in cohort if per_site.get(s.id, {}).get("requests", 0) > 0]
    chosen, meta = narrow_by_plan(active, org.plan)
    if not meets_k(chosen):
        return shortfall(active)

    referrals = await _referral_shares(ch, ids, win)
    mine = per_site.get(site.id)
    metrics = []
    for key, label, means in METRICS:
        if key == "aiReferral":
            if referrals is None:
                continue
            reporting = [s for s in chosen if s.id in referrals]
            if not meets_k(reporting):  # k applies per metric too
                continue
            values = [referrals[s.id] for s in reporting]
            own = referrals.get(site.id)
        else:
            values = [_pct(per_site[s.id][key], per_site[s.id]["requests"]) for s in chosen]
            own = _pct(mine[key], mine["requests"]) if mine and mine["requests"] else None
        metrics.append({"key": key, "label": label, "means": means,
                        **metric_summary(own, values)})
    return {
        "available": True,
        "consent": True,
        "range": range_key,
        "cohort": cohort_out(meta, len(chosen)),
        "metrics": metrics,
    }


# --------------------------------------------------------------------------
# Recommendations (Postgres policies + this site's families)
# --------------------------------------------------------------------------

def site_wide(policy_doc: dict) -> dict:
    """A policy as it applies site-wide: route rules are path-scoped, so drop them."""
    return {**policy_doc, "routes": []}


def effective_bucket(policy_doc: dict, group: str, family_id: str) -> tuple[str, str]:
    """(bucket, source) for a family under ``policy_doc`` — decision-API precedence."""
    source, action = explain_family(site_wide(policy_doc), group, family_id)
    return ACTION_BUCKET.get(action, "allow"), source


async def latest_policies(db: AsyncSession, site_ids: list[str]) -> dict[str, dict]:
    """site id → its latest non-draft compiled policy (one query)."""
    if not site_ids:
        return {}
    rows = (
        await db.execute(
            select(Policy.site_id, Policy.version, Policy.compiled_json).where(
                Policy.site_id.in_(site_ids), Policy.is_draft.is_(False)
            )
        )
    ).all()
    best: dict[str, tuple[int, dict]] = {}
    for site_id, version, compiled in rows:
        if compiled and version >= best.get(site_id, (-1, {}))[0]:
            best[site_id] = (version, compiled)
    return {sid: doc for sid, (_, doc) in best.items()}


async def seen_families(ch: ClickHouse, site_id: str, now: datetime | None = None) -> list[dict]:
    """Families this site saw in the lookback, with their verified share (weighted)."""
    win = window_for(RECOMMEND_LOOKBACK, now=now or utcnow())
    return await ch.rows(
        f"SELECT family, {weighted_if('verified != 0')} AS v, {weighted()} AS c "
        "FROM events WHERE site_id = {site:String} AND ts >= {from:DateTime} "
        "AND ts < {to:DateTime} AND family != '' AND family != 'unknown' "
        "GROUP BY family FORMAT JSON",
        {"site": site_id, "from": format_ch_datetime(win.start),
         "to": format_ch_datetime(win.end)},
    )


def build_recommendations(
    families: list[dict],
    own_policy: dict,
    cohort_policies: list[dict],
    aliases: dict[str, str],
    catalog: Catalog,
) -> list[dict]:
    """Pure core: which families the cohort treats differently from this site."""
    # Canonical family id → (requests, verified) — the busiest spelling wins.
    seen: dict[str, tuple[int, bool, str]] = {}
    for row in families:
        raw = str(row["family"])
        canonical = aliases.get(raw.strip().lower())
        if canonical is None:  # not in the catalog → cannot be overridden anyway
            continue
        count = int(row["c"])
        verified = count > 0 and int(row["v"]) / count >= 0.5
        if count > seen.get(canonical, (-1, False, ""))[0]:
            seen[canonical] = (count, verified, raw)

    n = len(cohort_policies)
    out: list[dict] = []
    for canonical, (_, verified, raw) in seen.items():
        fam = _lookup(catalog, canonical) or _lookup(catalog, raw)
        purpose = fam.purpose if fam else None
        group = group_for_event(canonical, verified, HUMAN_SCORE_MAX, purpose)
        mine, source = effective_bucket(own_policy, group, canonical)
        votes = Counter(effective_bucket(doc, group, canonical)[0] for doc in cohort_policies)
        top, agree = max(votes.items(), key=lambda kv: (kv[1], -STRICTNESS[kv[0]]))
        share = agree / n
        if share < RECOMMEND_SHARE or top == mine:
            continue
        if purpose == "search_engine" and top == "block":
            continue  # never push a search engine to block
        pct = round(share * 100)
        name = _display_name(catalog, canonical)
        out.append({
            "family": canonical,
            "name": name,
            "operator": fam.operator if fam else "Unknown",
            "group": group,
            "current": mine,
            "currentSource": source,
            "suggested": top,
            "direction": "stricter" if STRICTNESS[top] > STRICTNESS[mine] else "looser",
            "sharePct": _r1(share * 100),
            "text": f"{pct}% of similar sites {VERB[top]} {name} (you: {mine})",
            "apply": {"family": canonical, "action": top},
        })
    out.sort(key=lambda r: (-r["sharePct"], r["name"]))
    return out[:MAX_RECOMMENDATIONS]


async def recommendations(
    ch: ClickHouse | None,
    db: AsyncSession,
    site: Site,
    org: Org,
    own_policy: dict,
    catalog: Catalog,
    now: datetime | None = None,
) -> dict:
    if not org.share_benchmarks:
        return unavailable(NO_CONSENT_REASON, consent=False)
    cohort = await consenting_cohort(db, org.id)
    policies = await latest_policies(db, [s.id for s in cohort])
    with_policy = [s for s in cohort if s.id in policies]
    chosen, meta = narrow_by_plan(with_policy, org.plan)
    if not meets_k(chosen):
        return shortfall(with_policy)
    if ch is None:
        return unavailable(NO_CLICKHOUSE_REASON)
    try:
        families = await seen_families(ch, site.id, now)
    except ClickHouseError:
        return unavailable(CH_FAILED_REASON)
    aliases = family_alias_map((await db.scalars(select(BotFamily))).all())
    recs = build_recommendations(
        families, own_policy, [policies[s.id] for s in chosen], aliases, catalog
    )
    return {
        "available": True,
        "consent": True,
        "cohort": cohort_out(meta, len(chosen)),
        "threshold": RECOMMEND_SHARE,
        "recommendations": recs,
    }


# --------------------------------------------------------------------------
# LAB seed: a consenting demo cohort (idempotent). Never run outside the lab.
# --------------------------------------------------------------------------

#: (org name, plan, [(site name, domain, mode, default_actions, family_actions)])
DEMO_COHORT = (
    ("Cohort Demo Media", "growth", [
        ("Media One", "media-one.cohort.fencepost.dev", "enforce",
         {"ai_training": "block"}, {"bytedance:bytespider": "block"}),
        ("Media Two", "media-two.cohort.fencepost.dev", "enforce",
         {"ai_training": "block", "ai_search": "allow"},
         {"commoncrawl:ccbot": "block", "bytedance:bytespider": "block"}),
    ]),
    ("Cohort Demo Shops", "growth", [
        ("Shop One", "shop-one.cohort.fencepost.dev", "monitor",
         {"ai_training": "block", "unverified_automation": "block"}, {}),
        ("Shop Two", "shop-two.cohort.fencepost.dev", "enforce",
         {"ai_training": "limit"}, {"bytedance:bytespider": "block"}),
    ]),
    ("Cohort Demo Docs", "starter", [
        ("Docs One", "docs-one.cohort.fencepost.dev", "enforce",
         {"ai_training": "block", "ai_search": "allow"}, {"openai:gptbot": "allow"}),
        ("Docs Two", "docs-two.cohort.fencepost.dev", "monitor",
         {"ai_training": "block", "ai_agent": "limit"}, {"bytedance:bytespider": "block"}),
    ]),
)


async def seed_demo_cohort(session: AsyncSession, consent_demo_org: bool = True) -> dict:
    """Create 3 consenting orgs × 2 sites with varied compiled policies (LAB ONLY).

    Idempotent: orgs are matched by name and sites by domain. With
    ``consent_demo_org`` the lab's demo org is opted in too, so it can see the
    cohort. Benchmarks additionally need traffic for these sites — see
    :func:`demo_cohort_events`. The caller commits.
    """
    from fencepost_control.services.portfolio import _demo_org  # lab helper

    aliases = family_alias_map((await session.scalars(select(BotFamily))).all())
    created_orgs: list[str] = []
    created_sites: list[str] = []
    site_ids: list[str] = []
    for org_name, plan, sites in DEMO_COHORT:
        org = await session.scalar(select(Org).where(Org.name == org_name))
        if org is None:
            org = Org(name=org_name, plan=plan, share_benchmarks=True)
            session.add(org)
            await session.flush()
            created_orgs.append(org.id)
        org.share_benchmarks = True
        for name, domain, mode, defaults, overrides in sites:
            existing = (
                await session.scalars(select(Site).where(Site.org_id == org.id))
            ).all()
            site = next((s for s in existing if domain in (s.domains or [])), None)
            if site is None:
                site = Site(org_id=org.id, name=name, domains=[domain], default_mode=mode)
                session.add(site)
                await session.flush()
                draft = {"default_mode": mode, "default_actions": defaults,
                         "family_actions": {k: v for k, v in overrides.items()
                                            if k in aliases or not aliases},
                         "routes": [], "allowlist": []}
                compiled = compile_policy(site.id, 1, draft,
                                          valid_families=aliases or None)
                session.add(Policy(site_id=site.id, version=1, compiled_json=compiled,
                                   created_by="seed-cohort"))
                created_sites.append(site.id)
            site_ids.append(site.id)
    demo = await _demo_org(session) if consent_demo_org else None
    if demo is not None:
        demo.share_benchmarks = True
    await session.flush()
    return {"orgs": created_orgs, "sites": created_sites, "cohortSites": site_ids,
            "demoOrg": demo.id if demo else None}


#: Per cohort site: (requests/day, human %, verified-AI %, unverified %, blocked %).
_DEMO_TRAFFIC = (
    (9_000, 64, 18, 10, 9),
    (5_500, 58, 22, 12, 14),
    (14_000, 71, 11, 9, 6),
    (7_200, 55, 20, 17, 19),
    (3_100, 69, 15, 8, 4),
    (4_400, 61, 16, 15, 11),
)


def demo_cohort_events(site_ids: list[str], now: datetime | None = None,
                       days: int = 7) -> list[dict]:
    """Synthetic ClickHouse event rows for the LAB cohort sites (JSONEachRow).

    Pre-aggregated: one row per (site, day, class) carrying the volume in
    ``sample_rate``, so a week of traffic for six sites is a few hundred rows.
    Never call this against a real deployment.
    """
    now = now or utcnow()
    rows: list[dict] = []
    for i, site_id in enumerate(site_ids):
        per_day, human, ver_ai, unver, blocked = _DEMO_TRAFFIC[i % len(_DEMO_TRAFFIC)]
        other = 100 - human - ver_ai - unver
        slices = (
            ("", 0, 5, "allow", human),
            ("openai:gptbot", 1, 80, "allow", ver_ai * (100 - blocked) / 100),
            ("openai:gptbot", 1, 80, "block", ver_ai * blocked / 100),
            ("bytedance:bytespider", 0, 90, "block", unver * 0.6),
            ("raw:scrapy", 0, 95, "limit", unver * 0.4),
            ("google:googlebot", 1, 70, "allow", other),
        )
        for day in range(days):
            ts = (now - timedelta(days=day, hours=1)).strftime("%Y-%m-%d %H:%M:%S")
            for family, verified, score, verdict, pct in slices:
                volume = round(per_day * pct / 100)
                if volume <= 0:
                    continue
                rows.append({
                    "ts": ts, "site_id": site_id, "request_id": f"cohort-{i}-{day}-{family}",
                    "route": "/", "method": "GET", "status": 200, "family": family,
                    "verified": verified, "score": score, "verdict": verdict,
                    "mode": "enforce", "ip_prefix": "192.0.2.0/24", "asn": 64500,
                    "country": "DE", "ja4": "", "ua_hash": 0, "latency_us": 800,
                    "fastpath": 0, "referer_host": "", "sample_rate": min(volume, 65535),
                })
    return rows


__all__ = [
    "K_ORGS",
    "K_SITES",
    "RECOMMEND_SHARE",
    "benchmarks",
    "build_recommendations",
    "consenting_cohort",
    "demo_cohort_events",
    "meets_k",
    "percentile_rank",
    "quantile",
    "recommendations",
    "seed_demo_cohort",
]
