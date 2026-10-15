"""Dashboard data-region API: GET/PUT /api/v1/site/region, PUT /api/v1/org/region.

The site's region decides which analytics store its events are written to
(decide, via the license JWT) and read from (this app). It is editable only
while nothing has been stored under it (services/regions.py); the GET tells
the dashboard whether the control is editable and why not, in plain words.

The org region is only the default for sites created later; changing it never
moves an existing site.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import DashCtx, _clickhouses, dash_ctx
from fencepost_control.api.deps import get_actor, get_db, require_org
from fencepost_control.services import regions as rg
from fencepost_control.services.security import audit

router = APIRouter(tags=["regions"])


class RegionIn(BaseModel):
    region: str


def _regions_out(clients: dict) -> list[dict]:
    return [
        {
            "id": info.id,
            "label": info.label,
            "location": info.location,
            # No store configured anywhere (dev/demo) → nothing is stored, all selectable.
            "available": not clients or info.id in clients,
        }
        for info in rg.REGION_INFO.values()
    ]


async def _view(db: AsyncSession, ctx: DashCtx, clients: dict) -> dict:
    if ctx.site is None:  # demo: no real site behind the dashboard
        return {
            "siteId": ctx.site_id, "siteName": "Demo site", "region": rg.DEFAULT_REGION,
            "editable": False, "lockedReason": "Demo data: there is no real site to configure.",
            "orgDefault": rg.DEFAULT_REGION, "regions": _regions_out(clients), "demo": True,
        }
    reason = await rg.region_lock_reason(db, ctx.site, clients)
    return {
        "siteId": ctx.site.id,
        "siteName": ctx.site.name,
        "region": rg.site_region(ctx.site),
        "editable": reason is None,
        "lockedReason": reason,
        "orgDefault": rg.normalize_region(ctx.org.region if ctx.org else None),
        "regions": _regions_out(clients),
    }


async def _require_admin(request: Request, db: AsyncSession, ctx: DashCtx) -> None:
    if ctx.site is None or ctx.org is None:
        raise HTTPException(status_code=404, detail="No site for this account")
    if not request.app.state.settings.open_dashboard:
        actor = await get_actor(request, db)
        await require_org(db, actor, ctx.org.id, min_role="admin")


@router.get("/site/region")
async def get_site_region(
    request: Request, ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)
):
    return await _view(db, ctx, _clickhouses(request))


@router.put("/site/region")
async def put_site_region(
    body: RegionIn,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    await _require_admin(request, db, ctx)
    clients = _clickhouses(request)
    before = rg.site_region(ctx.site)
    try:
        changed = await rg.change_site_region(db, ctx.site, body.region, clients)
    except rg.RegionError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    if changed:
        audit(db, ctx.org.id, ctx.actor_label, "site.data_region", ctx.site.id,
              {"from": before, "to": ctx.site.data_region})
        await db.commit()
    return await _view(db, ctx, clients)


@router.put("/org/region")
async def put_org_region(
    body: RegionIn,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    """The default region for NEW sites of the org (existing sites keep theirs)."""
    await _require_admin(request, db, ctx)
    try:
        target = rg.check_target(body.region, _clickhouses(request))
    except rg.RegionError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    before = rg.normalize_region(ctx.org.region)
    if target != before:
        ctx.org.region = target
        audit(db, ctx.org.id, ctx.actor_label, "org.region", ctx.org.id,
              {"from": before, "to": target})
        await db.commit()
    return {"orgDefault": target}
