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
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import (
    ROLE_RANK,
    get_actor,
    get_db,
    get_site_checked,
    org_role,
    require_feature,
)
from fencepost_control.api.policies import latest_compiled
from fencepost_control.db import utcnow
from fencepost_control.models import (
    ApiKey,
    BotFamily,
    Org,
    Policy,
    RouteRule,
    Site,
    User,
)
from fencepost_control.services import dashboard_stats as stats
from fencepost_control.services import demo_dashboard as demo
from fencepost_control.services import org_mfa
from fencepost_control.services.clickhouse import ClickHouse, RegionalClickHouse, clients_for
from fencepost_control.services.dashboard_stats import Catalog, CatalogFamily
from fencepost_control.services.heartbeat import heartbeat_state, last_seen_by_site
from fencepost_control.services.plans import policy_features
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
            org_ids = await org_mfa.usable_org_ids(db, actor.user)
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


@dataclass
class DashActor:
    role: str
    user: User | None
    label: str
    open: bool

    @property
    def is_token(self) -> bool:
        """A management token (no person behind the call)."""
        return self.user is None and not self.open


async def dash_actor(
    request: Request, ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)
) -> DashActor:
    if request.app.state.settings.open_dashboard:
        return DashActor(role="owner", user=None, label="open-dashboard", open=True)
    if ctx.org is None:
        raise HTTPException(status_code=404, detail="No organization for this account")
    actor = await get_actor(request, db)
    role = await org_role(db, actor, ctx.org.id)
    return DashActor(role=role, user=actor.user, label=actor.label, open=False)


def _require(actor: DashActor, minimum: str, what: str) -> None:
    if ROLE_RANK[actor.role] < ROLE_RANK[minimum]:
        who = "owners" if minimum == "owner" else "admins and owners"
        raise HTTPException(status_code=403, detail=f"Only {who} can {what}.")


def dash_role(minimum: str, what: str) -> Callable[..., Awaitable[DashActor]]:
    """Dependency: the caller's DashActor, refused below ``minimum`` in the site's org.

    Every state-changing dashboard route declares one (or checks inline);
    tests/test_route_roles.py fails for a route that does neither.
    """

    async def guard(actor: DashActor = Depends(dash_actor)) -> DashActor:
        _require(actor, minimum, what)
        return actor

    guard.fp_min_role = minimum  # type: ignore[attr-defined]
    return guard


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
            org_ids = await org_mfa.usable_org_ids(db, actor.user)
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
    _actor: DashActor = Depends(dash_role("admin", "change the policy")),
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
    for feature in sorted(policy_features(draft)):
        require_feature(ctx.org, feature)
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
    seen = (await last_seen_by_site(db, [ctx.site])).get(ctx.site.id)
    return {
        "heartbeat": heartbeat_state(seen, now),
        "lastSeen": seen.isoformat() + "Z" if seen else None,
        "sdkVersion": None,
        "fastPathVersion": policy.version if policy else None,
        "siteKey": f"{key.prefix}…" if key else "",
    }


@router.post("/sdk/rotate-key")
async def sdk_rotate_key(
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    _actor: DashActor = Depends(dash_role("admin", "rotate the SDK key")),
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
# Billing
# --------------------------------------------------------------------------

# GET /billing (+ checkout, portal, spend cap) lives in api/billing.py.


#: Raw event retention, matching the ClickHouse TTL in
#: infra/clickhouse/001_events.sql. Shown to customers, so it must not drift.
#: Alerts and org/Settings endpoints: api/dashboard_alerts.py, api/dashboard_org.py.
EVENT_RETENTION_DAYS = 30
