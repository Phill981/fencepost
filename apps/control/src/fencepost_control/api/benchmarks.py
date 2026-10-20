"""Benchmarks vs similar sites, policy recommendations, and the opt-in toggle.

Dashboard-compat style (mounted under /api/v1, open-dashboard aware, ``?site=``):

- ``GET /benchmarks?range=7d|30d`` → the site's shares vs the consenting
  cohort (median / p25 / p75 / percentile rank), or
  ``{"available": false, "reason": ...}``.
- ``GET /recommendations`` → "88% of similar sites block Bytespider (you:
  allow)" cards. Applying one is the existing ``POST /blocked/action`` — there
  is deliberately no write endpoint here.
- ``GET /benchmarks/consent`` / ``PUT /benchmarks/consent {shareBenchmarks}``
  → the org's opt-in flag. Changing it needs the admin role (owners and mgmt
  tokens qualify); lab mode is unauthenticated like the rest of the dashboard.

The privacy rules (consent, k-anonymity, what is shared) live in
services/benchmarks.py. These endpoints never serve demo data: no consent,
too few consenting sites, or no ClickHouse all answer ``available: false``.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import (
    DashCtx,
    _catalog,
    _clickhouse,
    _policy_doc,
    _regional_clickhouse,
    dash_ctx,
)
from fencepost_control.api.deps import get_actor, get_db, require_feature, require_org
from fencepost_control.services import benchmarks as svc
from fencepost_control.services.security import audit

router = APIRouter(tags=["benchmarks"])

BenchRange = Literal["7d", "30d"]

#: Plain-language consent copy, served so the Settings panel and API agree.
SHARED = [
    "Per-site shares of your traffic: automated, verified AI crawlers, unverified "
    "automation, blocked, and AI-assistant referrals (percentages, not counts)",
    "The action your current policy takes per family group and per bot family "
    "(block / limit / allow)",
    "Your plan tier, to compare like with like",
]
NEVER_SHARED = [
    "Routes or page paths",
    "IP addresses, ASNs, countries, fingerprints or user agents",
    "Request counts of any kind",
    "Site names, domains, org names or ids",
]


def _require_site(ctx: DashCtx) -> None:
    if ctx.site is None or ctx.org is None:
        raise HTTPException(status_code=404, detail="No site for benchmarks")


@router.get("/benchmarks")
async def get_benchmarks(
    request: Request,
    range_: BenchRange = Query("7d", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    _require_site(ctx)
    require_feature(ctx.org, "benchmarks")
    catalog = await _catalog(db)
    # The cohort may span data regions: each region's store reports per-site
    # aggregates of its own sites only; nothing row-level crosses regions.
    ch = _regional_clickhouse(request, db)
    return await svc.benchmarks(ch, db, ctx.site, ctx.org, range_, catalog)


@router.get("/recommendations")
async def get_recommendations(
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    _require_site(ctx)
    require_feature(ctx.org, "benchmarks")
    catalog = await _catalog(db)
    policy_doc = await _policy_doc(db, ctx)
    return await svc.recommendations(
        _clickhouse(request), db, ctx.site, ctx.org, policy_doc, catalog
    )


def _consent_out(share: bool) -> dict:
    return {
        "shareBenchmarks": share,
        "minSites": svc.K_SITES,
        "minOrgs": svc.K_ORGS,
        "shared": SHARED,
        "neverShared": NEVER_SHARED,
    }


@router.get("/benchmarks/consent")
async def get_consent(ctx: DashCtx = Depends(dash_ctx)):
    _require_site(ctx)
    return _consent_out(bool(ctx.org.share_benchmarks))


class ConsentIn(BaseModel):
    shareBenchmarks: bool  # dashboard camelCase contract


@router.put("/benchmarks/consent")
async def put_consent(
    body: ConsentIn,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    _require_site(ctx)
    if not request.app.state.settings.open_dashboard:
        actor = await get_actor(request, db)
        await require_org(db, actor, ctx.org.id, min_role="admin")
    org = ctx.org
    before = bool(org.share_benchmarks)
    org.share_benchmarks = body.shareBenchmarks
    audit(db, org.id, ctx.actor_label, "org.share_benchmarks", org.id,
          {"from": before, "to": body.shareBenchmarks})
    await db.commit()
    return _consent_out(body.shareBenchmarks)
