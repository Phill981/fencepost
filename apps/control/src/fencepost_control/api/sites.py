"""Sites CRUD (plan limits enforced on create)."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import (
    Actor,
    get_actor,
    get_db,
    get_site_checked,
    require_org,
)
from fencepost_control.models import Org, Site
from fencepost_control.schemas import SiteCreate, SiteOut, SiteUpdate
from fencepost_control.services.billing import PLANS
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
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="admin")
    org = await db.get(Org, org_id)
    plan = PLANS[org.plan]
    if plan.max_sites is not None:
        count = await db.scalar(select(func.count()).select_from(Site).where(Site.org_id == org_id))
        if count >= plan.max_sites:
            raise HTTPException(
                status_code=402,
                detail=f"Plan '{org.plan}' allows {plan.max_sites} site(s). Upgrade to add more.",
            )
    site = Site(
        org_id=org_id,
        name=body.name,
        domains=body.domains,
        default_mode=body.default_mode,
        data_region=body.data_region,
    )
    db.add(site)
    await db.flush()
    audit(db, org_id, actor.label, "site.created", site.id, {"name": body.name})
    await db.commit()
    return site


@router.get("/sites/{site_id}", response_model=SiteOut)
async def get_site(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    return await get_site_checked(db, actor, site_id)


@router.patch("/sites/{site_id}", response_model=SiteOut)
async def update_site(
    site_id: str,
    body: SiteUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(site, k, v)
    audit(db, site.org_id, actor.label, "site.updated", site_id, changes)
    await db.commit()
    return site


@router.delete("/sites/{site_id}", status_code=204)
async def delete_site(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    site = await get_site_checked(db, actor, site_id, min_role="owner")
    audit(db, site.org_id, actor.label, "site.deleted", site_id, {"name": site.name})
    await db.delete(site)
    await db.commit()
