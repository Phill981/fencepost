"""Dashboard-compat API: the exact contract the SvelteKit dashboard client calls.

Mounted under /api/v1. Paths, query params and response shapes mirror
apps/dashboard/src/lib/api/index.ts + metadata.ts (camelCase fields and all) —
a wrong shape makes the dashboard silently fall back to its mock, so shapes here
are load-bearing.

Data sources:
- ClickHouse (FENCEPOST_CLICKHOUSE_URL) for stats/traffic aggregations.
- Postgres/SQLite for sites, policy, keys, alerts, billing, org.

When ClickHouse is unset or errors, every stats endpoint serves deterministic
demo payloads (``"demo": true`` where the shape allows it) and never 500s.

Site resolution: FENCEPOST_OPEN_DASHBOARD=1 → no auth, first active site (the
seeded demo site). Otherwise the regular session/mgmt-token auth applies and
the site comes from the actor's orgs (optional ``?site=`` to pick one).
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import get_actor, get_db, get_site_checked
from fencepost_control.api.policies import latest_compiled
from fencepost_control.db import utcnow
from fencepost_control.models import (
    AlertEvent,
    AlertRule,
    ApiKey,
    BotFamily,
    Membership,
    MgmtToken,
    Org,
    Policy,
    RouteRule,
    Site,
    UsageHourly,
    User,
)
from fencepost_control.services import dashboard_stats as stats
from fencepost_control.services import demo_dashboard as demo
from fencepost_control.services.billing import PLANS
from fencepost_control.services.clickhouse import ClickHouse, RegionalClickHouse, clients_for
from fencepost_control.services.dashboard_stats import Catalog, CatalogFamily
from fencepost_control.services.policy_compiler import (
    PolicyValidationError,
    compile_policy,
    family_alias_map,
    family_purpose_map,
)
from fencepost_control.services.regions import DEFAULT_REGION, normalize_region, site_region
from fencepost_control.services.security import audit, new_api_key_secret, sha256_hex
from fencepost_control.services.theft import most_scraped

log = logging.getLogger("fencepost.dashboard")

router = APIRouter(tags=["dashboard"])

RangeKey = Literal["1h", "24h", "7d", "30d"]

ALERT_LABELS = {
    "new_family": "New family seen",
    "spike": "Traffic spike",
    "block_rate": "Block-rate change",
    "low_confidence": "Low-confidence traffic",
    "weekly_digest": "Weekly digest",
    "anomaly": "Traffic anomaly",
    "content_theft": "Fresh content scraped fast",
}
ALERT_KIND_OUT = {"block_rate": "block_rate_change"}  # dashboard naming


# --------------------------------------------------------------------------
# Context: auth + site resolution
# --------------------------------------------------------------------------

@dataclass
class DashCtx:
    site: Site | None
    org: Org | None
    actor_label: str

    @property
    def site_id(self) -> str:
        return self.site.id if self.site else "site_demo"

    @property
    def region(self) -> str:
        """The site's data region: the only store its stats may be read from."""
        return site_region(self.site)


#: request.state attribute dash_ctx sets, so `_clickhouse(request)` in any
#: handler that depends on dash_ctx reads the resolved site's region.
_REGION_STATE = "fp_data_region"


def _remember_region(request: Request, ctx: DashCtx) -> DashCtx:
    setattr(request.state, _REGION_STATE, ctx.region)
    return ctx


async def dash_ctx(request: Request, db: AsyncSession = Depends(get_db)) -> DashCtx:
    settings = request.app.state.settings
    if settings.open_dashboard:
        site = await db.scalar(
            select(Site)
            .where(Site.status == "active")
            .order_by(Site.created_at, Site.id)
            .limit(1)
        )
        # Lab mode honours ?site= when it names an active site of the same org
        # (the portfolio/site switcher); anything else keeps the first site.
        site_param = request.query_params.get("site")
        if site is not None and site_param and site_param != site.id:
            picked = await db.get(Site, site_param)
            if picked is not None and picked.org_id == site.org_id and picked.status == "active":
                site = picked
        org = await db.get(Org, site.org_id) if site else None
        return _remember_region(request, DashCtx(site=site, org=org, actor_label="open-dashboard"))

    actor = await get_actor(request, db)
    site_param = request.query_params.get("site")
    if site_param:
        site = await get_site_checked(db, actor, site_param)
    else:
        if actor.mgmt_org_id:
            org_ids = [actor.mgmt_org_id]
        else:
            org_ids = list(
                (
                    await db.scalars(
                        select(Membership.org_id).where(Membership.user_id == actor.user.id)
                    )
                ).all()
            )
        site = await db.scalar(
            select(Site)
            .where(Site.org_id.in_(org_ids), Site.status == "active")
            .order_by(Site.created_at, Site.id)
            .limit(1)
        )
    if site is None:
        raise HTTPException(status_code=404, detail="No site for this account")
    org = await db.get(Org, site.org_id)
    return _remember_region(request, DashCtx(site=site, org=org, actor_label=actor.label))


def _clickhouses(request: Request) -> dict[str, ClickHouse]:
    """region → ClickHouse for every configured analytics store."""
    return clients_for(
        request.app.state.settings.clickhouse_urls(),
        client=getattr(request.app.state, "clickhouse_client", None),
    )


def _clickhouse(request: Request, region: str | None = None) -> ClickHouse | None:
    """The ClickHouse of one data region, or None when that region has no store.

    ``region`` defaults to the region of the site dash_ctx resolved for this
    request (every single-site stats handler depends on it), else the default
    region. A region without a configured store yields None (callers serve
    their no-ClickHouse fallback): a site is never read from another
    region's store.
    """
    if region is None:
        region = getattr(request.state, _REGION_STATE, None) or DEFAULT_REGION
    return _clickhouses(request).get(normalize_region(region))


async def site_regions(db: AsyncSession, site_ids: list[str]) -> dict[str, str]:
    """{site id: data region} for the given (known) sites."""
    if not site_ids:
        return {}
    rows = (await db.execute(select(Site.id, Site.data_region).where(Site.id.in_(site_ids)))).all()
    return {sid: normalize_region(region) for sid, region in rows}


def _regional_clickhouse(request: Request, db: AsyncSession) -> RegionalClickHouse | None:
    """A per-region client for queries over many sites; None when no store is configured."""
    clients = _clickhouses(request)
    if not clients:
        return None
    return RegionalClickHouse(clients, lambda ids: site_regions(db, ids))


async def _catalog(db: AsyncSession) -> Catalog:
    rows = (await db.scalars(select(BotFamily))).all()
    catalog: Catalog = {}
    for fam in rows:
        name = (fam.ua_tokens or [fam.id])[0]
        entry = CatalogFamily(
            slug=fam.id, name=name, operator=fam.operator,
            purpose=fam.purpose, doc_url=fam.doc_url,
        )
        catalog[fam.id.lower()] = entry
        # Events carry "operator:name"-style family ids (e.g. "google:googlebot"
        # from the decision API's tables); alias those spellings to the same entry.
        op = (fam.operator or "").strip().lower()
        if op:
            catalog.setdefault(f"{op}:{fam.id.lower()}", entry)
            catalog.setdefault(f"{op}:{name.lower()}", entry)
    return catalog


async def _serve(
    request: Request,
    live: Callable[[ClickHouse], Awaitable[Any]],
    fallback: Callable[[], Any],
) -> Any:
    """Serve from ClickHouse when configured; on any failure serve demo. Never 500s."""
    ch = _clickhouse(request)
    if ch is not None:
        try:
            return await live(ch)
        except Exception:
            log.warning("dashboard stats query failed; serving demo payload", exc_info=True)
    try:
        return fallback()
    except Exception:  # pragma: no cover — demo payloads are exception-free by design
        log.exception("demo payload failed")
        return {}


async def _policy_doc(db: AsyncSession, ctx: DashCtx) -> dict:
    """The latest compiled policy, or a compiled baseline (version 0) when none exists."""
    if ctx.site is not None:
        policy = await latest_compiled(db, ctx.site.id)
        if policy is not None and policy.compiled_json:
            return policy.compiled_json
    return demo.policy(ctx.site_id)


# --------------------------------------------------------------------------
# Sites
# --------------------------------------------------------------------------

@router.get("/sites")
async def list_sites(request: Request, db: AsyncSession = Depends(get_db)):
    settings = request.app.state.settings
    if settings.open_dashboard:
        rows = (
            await db.scalars(
                select(Site).where(Site.status == "active").order_by(Site.created_at, Site.id)
            )
        ).all()
    else:
        actor = await get_actor(request, db)
        if actor.mgmt_org_id:
            org_ids = [actor.mgmt_org_id]
        else:
            org_ids = list(
                (
                    await db.scalars(
                        select(Membership.org_id).where(Membership.user_id == actor.user.id)
                    )
                ).all()
            )
        rows = (
            await db.scalars(
                select(Site).where(Site.org_id.in_(org_ids)).order_by(Site.created_at, Site.id)
            )
        ).all()
    if not rows:
        return demo.sites() if settings.open_dashboard else []
    return [
        {"id": s.id, "name": s.name, "domain": (s.domains or [""])[0]} for s in rows
    ]


# --------------------------------------------------------------------------
# Stats
# --------------------------------------------------------------------------

@router.get("/stats/overview")
async def stats_overview(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    return await _serve(
        request,
        lambda ch: stats.overview_stats(ch, ctx.site_id, range_, catalog),
        lambda: demo.overview_stats(range_),
    )


@router.get("/stats/verdicts")
async def stats_verdicts(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    return await _serve(
        request,
        lambda ch: stats.verdict_series(ch, ctx.site_id, range_, catalog),
        lambda: demo.verdict_series(range_),
    )


@router.get("/stats/classification")
async def stats_classification(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    return await _serve(
        request,
        lambda ch: stats.classification_series(ch, ctx.site_id, range_, catalog),
        lambda: demo.classification_series(range_),
    )


@router.get("/stats/http")
async def stats_http(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
):
    return await _serve(
        request,
        lambda ch: stats.http_mix(ch, ctx.site_id, range_),
        lambda: demo.http_mix(range_),
    )


#: Range → days for the most-scraped ranking (sub-day ranges round up to one day).
_SCRAPED_DAYS = {"1h": 1, "24h": 1, "7d": 7, "30d": 30}


def _demo_most_scraped(range_: str) -> dict:
    rows = [
        {"route": "/blog/*", "automatedRequests": 18400, "families": 7,
         "topFamily": "openai:gptbot", "automatedShare": 0.8213},
        {"route": "/docs/*", "automatedRequests": 9600, "families": 5,
         "topFamily": "anthropic:claudebot", "automatedShare": 0.6610},
        {"route": "/pricing", "automatedRequests": 2100, "families": 4,
         "topFamily": "bytedance:bytespider", "automatedShare": 0.4387},
    ]
    scale = {"1h": 1 / 24, "24h": 1.0, "7d": 7.0, "30d": 30.0}[range_]
    for r in rows:
        r["automatedRequests"] = max(1, round(r["automatedRequests"] * scale))
    return {"range": range_, "rows": rows, "demo": True}


@router.get("/stats/most-scraped")
async def stats_most_scraped(
    request: Request,
    range_: RangeKey = Query("7d", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    """Routes ranked by automated (non-human, non-verified-search) requests."""
    catalog = await _catalog(db)

    async def live(ch):
        rows = await most_scraped(
            ch, ctx.site_id, days=_SCRAPED_DAYS[range_], limit=20, catalog=catalog
        )
        return {"range": range_, "rows": rows}

    return await _serve(request, live, lambda: _demo_most_scraped(range_))


@router.get("/stats/routes")
async def stats_routes(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    return await _serve(
        request,
        lambda ch: stats.route_breakdowns(ch, ctx.site_id, range_, catalog),
        lambda: demo.route_breakdowns(range_),
    )


@router.get("/stats/scores")
async def stats_scores(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
):
    return await _serve(
        request,
        lambda ch: stats.score_distribution(ch, ctx.site_id, range_),
        lambda: demo.score_distribution(range_),
    )


@router.get("/stats/group-volumes")
async def stats_group_volumes(
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    return await _serve(
        request,
        lambda ch: stats.group_volumes(ch, ctx.site_id, catalog),
        demo.group_volumes,
    )


@router.get("/stats/geo")
async def stats_geo(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    return await _serve(
        request,
        lambda ch: stats.geo_rows(ch, ctx.site_id, range_, catalog),
        lambda: demo.geo_rows(range_),
    )


@router.get("/stats/asns")
async def stats_asns(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    return await _serve(
        request,
        lambda ch: stats.asn_rows(ch, ctx.site_id, range_, catalog),
        lambda: demo.asn_rows(range_),
    )


@router.get("/stats/ja4")
async def stats_ja4(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
):
    return await _serve(
        request,
        lambda ch: stats.ja4_rows(ch, ctx.site_id, range_),
        lambda: demo.ja4_rows(range_),
    )


# --------------------------------------------------------------------------
# Families / traffic / observed routes
# --------------------------------------------------------------------------

@router.get("/families")
async def families(
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    policy_doc = await _policy_doc(db, ctx)
    return await _serve(
        request,
        lambda ch: stats.families_list(ch, ctx.site_id, catalog, policy_doc),
        demo.families,
    )


@router.get("/families/recent")
async def families_recent(
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    policy_doc = await _policy_doc(db, ctx)
    return await _serve(
        request,
        lambda ch: stats.recent_families(ch, ctx.site_id, catalog, policy_doc),
        demo.recent_families,
    )


@router.get("/traffic")
async def traffic(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    family: str | None = None,
    verdict: str | None = Query(None, description="enforcement action (allow/limit/...)"),
    route: str | None = Query(None, description='exact route, or a trailing "*" prefix'),
    country: str | None = None,
    asn: str | None = Query(None, description="AS14618 or 14618"),
    cls: str | None = Query(None, description="classification class(es), comma-separated"),
    q: str | None = Query(None, description="free text over route, family and ASN"),
    from_: str | None = Query(None, alias="from", description="ISO start within the range"),
    to: str | None = Query(None, description="ISO end (exclusive) within the range"),
    score_min: int | None = Query(None, description="score ≥ this (0–100)"),
    score_max: int | None = Query(None, description="score < this (0–100; 100 = no cap)"),
    sort: str | None = None,
    dir_: str | None = Query(None, alias="dir"),
    cursor: str | None = None,
    limit: int | None = Query(None, description="page size, default 100, capped at 500"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    """One page of matching requests: ``{rows, nextCursor, totalApprox}``.

    Every filter is applied server-side as parameterized SQL; paging is keyset
    (sort key, ts, request_id) via the opaque ``nextCursor``. The demo fallback
    applies the same filters to the demo rows.
    """
    try:
        query = stats.parse_traffic_query(
            range_, family=family, verdict=verdict, route=route, country=country, asn=asn,
            cls=cls, q=q, from_=from_, to=to, score_min=score_min, score_max=score_max,
            sort=sort, dir_=dir_, cursor=cursor, limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    catalog = await _catalog(db)
    policy_doc = await _policy_doc(db, ctx)
    return await _serve(
        request,
        lambda ch: stats.traffic(ch, ctx.site_id, query, catalog, policy_doc),
        lambda: {**stats.traffic_page_from_rows(demo.traffic(range_), query), "demo": True},
    )


@router.get("/routes/observed")
async def routes_observed(request: Request, ctx: DashCtx = Depends(dash_ctx)):
    return await _serve(
        request,
        lambda ch: stats.observed_routes(ch, ctx.site_id),
        demo.observed_routes,
    )


# --------------------------------------------------------------------------
# Policy
# --------------------------------------------------------------------------

class DashboardPolicyIn(BaseModel):
    """The dashboard's PolicyDoc. `site`/`version` are advisory — the server owns both."""

    site: str | None = None
    version: int | None = None
    default_mode: Literal["monitor", "enforce"] = "monitor"
    default_actions: dict[str, Any] = Field(default_factory=dict)
    family_actions: dict[str, Any] = Field(default_factory=dict)
    routes: list[dict[str, Any]] = Field(default_factory=list)
    allowlist: list[dict[str, Any]] = Field(default_factory=list)
    # Pay-per-crawl (beta) pricing; None = keep the current one.
    charge: dict[str, Any] | None = None


@router.get("/policy")
async def get_policy(ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)):
    return await _policy_doc(db, ctx)


@router.put("/policy")
async def put_policy(
    body: DashboardPolicyIn,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    if ctx.site is None:
        raise HTTPException(status_code=404, detail="No site to save a policy for")
    current = await latest_compiled(db, ctx.site.id)
    version = (current.version if current else 0) + 1
    draft = body.model_dump(exclude={"site", "version"})
    if not draft.get("family_actions") and current and current.compiled_json:
        # Dashboard policy editors that don't know about per-family overrides
        # must not silently wipe them on save.
        draft["family_actions"] = current.compiled_json.get("family_actions") or {}
    if draft.get("charge") is None:
        # Same for pay-per-crawl pricing: an editor that does not send it keeps it.
        draft.pop("charge", None)
        if current and current.compiled_json and current.compiled_json.get("charge"):
            draft["charge"] = current.compiled_json["charge"]
    catalog_rows = (await db.scalars(select(BotFamily))).all()
    try:
        compiled = compile_policy(
            ctx.site.id,
            version,
            draft,
            valid_families=family_alias_map(catalog_rows),
            family_purposes=family_purpose_map(catalog_rows),
        )
    except PolicyValidationError as exc:
        raise HTTPException(status_code=422, detail={"errors": exc.errors}) from exc

    policy = Policy(
        site_id=ctx.site.id, version=version, compiled_json=compiled, created_by=ctx.actor_label
    )
    db.add(policy)
    await db.flush()
    for i, route in enumerate(compiled["routes"]):
        db.add(
            RouteRule(
                policy_id=policy.id,
                pattern=route["pattern"],
                order=i,
                actions_json=route["actions"],
                mode=route["mode"],
            )
        )
    audit(
        db,
        ctx.site.org_id,
        ctx.actor_label,
        "policy.compiled",
        ctx.site.id,
        {"version": version, "routes": len(compiled["routes"]), "via": "dashboard"},
    )
    await db.commit()
    return compiled


# --------------------------------------------------------------------------
# SDK
# --------------------------------------------------------------------------

@router.get("/sdk/health")
async def sdk_health(request: Request, ctx: DashCtx = Depends(dash_ctx)):
    return await _serve(
        request,
        lambda ch: stats.sdk_health(ch, ctx.site_id),
        demo.sdk_health,
    )


@router.get("/sdk/status")
async def sdk_status(ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)):
    if ctx.site is None:
        return demo.sdk_status()
    now = utcnow()
    key = await db.scalar(
        select(ApiKey)
        .where(ApiKey.site_id == ctx.site.id)
        .order_by(ApiKey.created_at.desc(), ApiKey.id)
        .limit(1)
    )
    policy = await latest_compiled(db, ctx.site.id)
    if key is None:
        heartbeat, last_seen, site_key = "never", None, ""
    elif key.last_seen_at is None:
        heartbeat, last_seen, site_key = "never", None, f"{key.prefix}…"
    else:
        fresh = now - key.last_seen_at <= timedelta(minutes=10)
        heartbeat = "ok" if fresh else "stale"
        last_seen = key.last_seen_at.isoformat() + "Z"
        site_key = f"{key.prefix}…"
    return {
        "heartbeat": heartbeat,
        "lastSeen": last_seen,
        "sdkVersion": None,
        "fastPathVersion": policy.version if policy else None,
        "siteKey": site_key,
    }


@router.post("/sdk/rotate-key")
async def sdk_rotate_key(
    request: Request, ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)
):
    if ctx.site is None:
        raise HTTPException(status_code=404, detail="No site to rotate a key for")
    now = utcnow()
    old = await db.scalar(
        select(ApiKey)
        .where(ApiKey.site_id == ctx.site.id)
        .order_by(ApiKey.created_at.desc(), ApiKey.id)
        .limit(1)
    )
    key_type = old.type if old else "live"
    secret = new_api_key_secret(key_type)
    new = ApiKey(
        site_id=ctx.site.id,
        prefix=secret[:12],
        hash=sha256_hex(secret),
        type=key_type,
        rotated_from=old.id if old else None,
    )
    if old is not None:
        overlap = request.app.state.settings.key_rotation_overlap_hours
        old.expires_at = now + timedelta(hours=overlap)
    db.add(new)
    await db.flush()
    audit(
        db,
        ctx.site.org_id,
        ctx.actor_label,
        "api_key.rotated",
        old.id if old else new.id,
        {"new_key": new.id, "via": "dashboard"},
    )
    await db.commit()
    return {"siteKey": secret}


# --------------------------------------------------------------------------
# Alerts
# --------------------------------------------------------------------------

@router.get("/alerts/rules")
async def alerts_rules(ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)):
    if ctx.site is None:
        return demo.alert_rules()
    rows = (
        await db.scalars(select(AlertRule).where(AlertRule.site_id == ctx.site.id))
    ).all()
    if not rows:
        return demo.alert_rules()
    return [
        {
            "id": r.id,
            "kind": ALERT_KIND_OUT.get(r.kind, r.kind),
            "label": ALERT_LABELS.get(r.kind, r.kind),
            "threshold": "" if r.threshold is None else str(r.threshold),
            "enabled": r.enabled,
        }
        for r in rows
    ]


@router.get("/alerts/destinations")
async def alerts_destinations(
    ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)
):
    if ctx.site is None:
        return demo.alert_destinations()
    rows = (
        await db.scalars(select(AlertRule).where(AlertRule.site_id == ctx.site.id))
    ).all()
    seen: dict[tuple[str, str], dict] = {}
    for rule in rows:
        for dest in rule.destinations or []:
            kind = str(dest.get("kind", "email"))
            target = str(dest.get("target", ""))
            seen.setdefault(
                (kind, target),
                {"id": f"dst_{len(seen) + 1}", "kind": kind, "target": target, "enabled": True},
            )
    return list(seen.values()) if seen else demo.alert_destinations()


@router.get("/alerts/events")
async def alerts_events(ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)):
    if ctx.site is None:
        return demo.alert_events()
    rows = (
        await db.scalars(
            select(AlertEvent)
            .where(AlertEvent.site_id == ctx.site.id)
            .order_by(AlertEvent.fired_at.desc())
            .limit(50)
        )
    ).all()
    if not rows:
        return demo.alert_events()
    return [
        {
            "id": e.id,
            "ts": e.fired_at.isoformat() + "Z",
            "kind": ALERT_KIND_OUT.get(e.kind, e.kind),
            "message": e.message,
            "delivered": list(e.payload.get("delivered", [])) if e.payload else [],
        }
        for e in rows
    ]


# --------------------------------------------------------------------------
# Billing / org
# --------------------------------------------------------------------------

@router.get("/billing")
async def billing(ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)):
    if ctx.org is None:
        return demo.billing()
    org = ctx.org
    spec = PLANS.get(org.plan, PLANS["free"])
    now = utcnow()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = await db.scalar(
        select(func.coalesce(func.sum(UsageHourly.decisions), 0))
        .select_from(UsageHourly)
        .join(Site, Site.id == UsageHourly.site_id)
        .where(Site.org_id == org.id, UsageHourly.hour >= month_start)
    )
    trial_days = 0
    if org.trial_ends_at and org.trial_ends_at > now:
        trial_days = (org.trial_ends_at - now).days
    return {
        "plan": org.plan.capitalize(),
        "pricePerMonthUsd": spec.price_eur,
        "includedRequests": spec.included_decisions,
        "usedRequests": int(used or 0),
        "spendCapUsd": (org.spend_cap_cents or 25_000) // 100,
        "trialDaysLeft": trial_days,
        "invoices": [],
        "portalUrl": "https://billing.stripe.com/p/session/demo",
    }


@router.get("/org/members")
async def org_members(ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)):
    if ctx.org is None:
        return demo.members()
    rows = (
        await db.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.org_id == ctx.org.id)
        )
    ).all()
    role_out = {"owner": "owner", "admin": "admin", "member": "viewer"}
    return [
        {
            "id": user.id,
            "name": user.email.split("@", 1)[0].replace(".", " ").title(),
            "email": user.email,
            "role": role_out.get(membership.role, "viewer"),
        }
        for membership, user in rows
    ]


@router.get("/org/tokens")
async def org_tokens(ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)):
    if ctx.org is None:
        return demo.api_tokens()
    rows = (
        await db.scalars(select(MgmtToken).where(MgmtToken.org_id == ctx.org.id))
    ).all()
    return [
        {
            "id": t.id,
            "label": t.name,
            "prefix": f"{t.prefix}…",
            "createdAt": t.created_at.date().isoformat(),
            "lastUsed": t.last_used_at.date().isoformat() if t.last_used_at else None,
            "expiresAt": t.expires_at.isoformat() if t.expires_at else None,  # None = never
        }
        for t in rows
    ]


#: Raw event retention, matching the ClickHouse TTL in
#: infra/clickhouse/001_events.sql. Shown to customers, so it must not drift.
EVENT_RETENTION_DAYS = 30


@router.get("/org/settings")
async def org_settings(ctx: DashCtx = Depends(dash_ctx)):
    if ctx.org is None:
        return demo.org_settings()
    return {
        "orgName": ctx.org.name,
        "dataRegion": "eu-central" if ctx.org.region == "eu" else "us-east",
        "retentionDays": EVENT_RETENTION_DAYS,
    }

