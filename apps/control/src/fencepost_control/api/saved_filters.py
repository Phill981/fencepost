"""Saved Traffic views: GET/POST/DELETE /api/v1/saved-filters.

Site-scoped exactly like the other dashboard endpoints (``?site=`` or the
actor's first site; FENCEPOST_OPEN_DASHBOARD=1 → the lab's first site, no
auth). Every role (owner/admin/member) may list and create; a view can be
deleted by whoever created it or by an owner/admin.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import DashCtx, dash_ctx
from fencepost_control.api.deps import ROLE_RANK, get_actor, get_db, org_role
from fencepost_control.models import SavedFilter
from fencepost_control.services import saved_filters as svc
from fencepost_control.services.security import audit

router = APIRouter(tags=["saved-filters"])


class SavedFilterIn(BaseModel):
    name: str
    query: str = ""


def _need_site(ctx: DashCtx) -> str:
    if ctx.site is None:
        raise HTTPException(status_code=404, detail="No site for this account")
    return ctx.site.id


@router.get("/saved-filters")
async def list_saved_filters(ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)):
    site_id = _need_site(ctx)
    return [svc.to_out(r) for r in await svc.list_for_site(db, site_id)]


@router.post("/saved-filters", status_code=201)
async def create_saved_filter(
    body: SavedFilterIn, ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)
):
    site_id = _need_site(ctx)
    try:
        row = await svc.create(db, site_id, body.name, body.query, ctx.actor_label)
    except svc.SavedFilterError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    audit(db, ctx.site.org_id, ctx.actor_label, "saved_filter.created", row.id,
          {"name": row.name, "query": row.query})
    await db.commit()
    return svc.to_out(row)


@router.delete("/saved-filters/{filter_id}", status_code=204)
async def delete_saved_filter(
    filter_id: str,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    site_id = _need_site(ctx)
    row = await db.get(SavedFilter, filter_id)
    if row is None or row.site_id != site_id:
        raise HTTPException(status_code=404, detail="Saved view not found")
    if not request.app.state.settings.open_dashboard:
        actor = await get_actor(request, db)
        role = await org_role(db, actor, ctx.site.org_id)
        if row.created_by != actor.label and ROLE_RANK[role] < ROLE_RANK["admin"]:
            raise HTTPException(
                status_code=403, detail="Only its creator or an admin can delete this view"
            )
    audit(db, ctx.site.org_id, ctx.actor_label, "saved_filter.deleted", row.id,
          {"name": row.name})
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)
