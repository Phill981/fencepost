"""Sites CRUD (plan limits enforced on create)."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import _clickhouses
from fencepost_control.api.deps import (
    Actor,
    get_actor,
    get_db,
    get_site_checked,
    require_feature,
    require_org,
)
from fencepost_control.models import Org, Site
from fencepost_control.schemas import SiteCreate, SiteOut, SiteUpdate
from fencepost_control.services import dataops
from fencepost_control.services import regions as rg
from fencepost_control.services.plans import plan_spec
from fencepost_control.services.security import audit

router = APIRouter(tags=["sites"])


@router.get("/orgs/{org_id}/sites", response_model=list[SiteOut])
async def list_sites(
    org_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await require_org(db, actor, org_id)
    return list((await db.scalars(select(Site).where(Site.org_id == org_id))).all())


@router.post("/orgs/{org_id}/sites", response_model=SiteOut, status_code=201)
async def create_site(
    org_id: str,
    body: SiteCreate,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="admin")
    org = await db.get(Org, org_id)
    if body.default_mode == "enforce":
        require_feature(org, "enforce")
    plan = plan_spec(org.plan)
    if plan.max_sites is not None:
        count = await db.scalar(select(func.count()).select_from(Site).where(Site.org_id == org_id))
        if count >= plan.max_sites:
            raise HTTPException(
                status_code=402,
                detail=f"Plan '{org.plan}' allows {plan.max_sites} site(s). Upgrade to add more.",
            )
    try:
        region = rg.check_target(body.data_region or org.region, _clickhouses(request))
    except rg.RegionError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    site = Site(
        org_id=org_id,
        name=body.name,
        domains=body.domains,
        default_mode=body.default_mode,
        data_region=region,
    )
    db.add(site)
    await db.flush()
    audit(db, org_id, actor.label, "site.created", site.id,
          {"name": body.name, "data_region": region})
    await db.commit()
    return site


@router.get("/sites/{site_id}", response_model=SiteOut)
async def get_site(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    return await get_site_checked(db, actor, site_id)


SITE_STATUS_READONLY = (
    "A site's status follows billing and cannot be changed through the API."
)


@router.patch("/sites/{site_id}", response_model=SiteOut)
async def update_site(
    site_id: str,
    body: SiteUpdate,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    if "status" in body.model_fields_set:
        raise HTTPException(status_code=422, detail=SITE_STATUS_READONLY)
    changes = body.model_dump(exclude_none=True, exclude={"status"})
    if changes.get("default_mode") == "enforce":
        require_feature(await db.get(Org, site.org_id), "enforce")
    region = changes.pop("data_region", None)
    if region is not None:
        before = rg.site_region(site)
        try:
            if await rg.change_site_region(db, site, region, _clickhouses(request)):
                changes["data_region"] = {"from": before, "to": site.data_region}
        except rg.RegionError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    for k, v in changes.items():
        if k == "data_region":
            continue
        setattr(site, k, v)
    audit(db, site.org_id, actor.label, "site.updated", site_id, changes)
    await db.commit()
    return site


@router.delete("/sites/{site_id}", status_code=204)
async def delete_site(
    site_id: str,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    """Delete the site, everything that references it, and its analytics rows.

    Same operation as the confirmed ``POST /sites/{id}/purge`` (services/dataops).
    """
    site = await get_site_checked(db, actor, site_id, min_role="owner")
    audit(db, site.org_id, actor.label, "site.deleted", site_id, {"name": site.name})
    try:
        await dataops.purge_site(db, _clickhouses(request), site, actor.label)
    except dataops.DataOpsError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
