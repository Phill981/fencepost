"""Site allowlist CRUD."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db, get_site_checked
from fencepost_control.models import AllowlistEntry
from fencepost_control.schemas import AllowlistCreate, AllowlistOut
from fencepost_control.services.security import audit

router = APIRouter(tags=["allowlist"])


@router.get("/sites/{site_id}/allowlist", response_model=list[AllowlistOut])
async def list_allowlist(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await get_site_checked(db, actor, site_id)
    return list(
        (await db.scalars(select(AllowlistEntry).where(AllowlistEntry.site_id == site_id))).all()
    )


@router.post("/sites/{site_id}/allowlist", response_model=AllowlistOut, status_code=201)
async def create_allowlist_entry(
    site_id: str,
    body: AllowlistCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    expires = body.expires_at.replace(tzinfo=None) if body.expires_at else None
    entry = AllowlistEntry(
        site_id=site_id, kind=body.kind, value=body.value, note=body.note, expires_at=expires
    )
    db.add(entry)
    await db.flush()
    audit(
        db,
        site.org_id,
        actor.label,
        "allowlist.added",
        entry.id,
        {"kind": body.kind, "value": body.value},
    )
    await db.commit()
    return entry


@router.delete("/sites/{site_id}/allowlist/{entry_id}", status_code=204)
async def delete_allowlist_entry(
    site_id: str,
    entry_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    entry = await db.get(AllowlistEntry, entry_id)
    if entry is None or entry.site_id != site_id:
        raise HTTPException(status_code=404, detail="Entry not found")
    audit(db, site.org_id, actor.label, "allowlist.removed", entry_id, {"value": entry.value})
    await db.delete(entry)
    await db.commit()
