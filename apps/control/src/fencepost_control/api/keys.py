"""API keys: create (secret shown once), rotate with overlap window, masked list."""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db, get_site_checked
from fencepost_control.db import utcnow
from fencepost_control.models import ApiKey
from fencepost_control.schemas import ApiKeyCreate, ApiKeyOut, ApiKeyWithSecret
from fencepost_control.services.security import audit, new_api_key_secret, sha256_hex

router = APIRouter(tags=["api-keys"])


def _with_secret(key: ApiKey, secret: str) -> ApiKeyWithSecret:
    return ApiKeyWithSecret(**ApiKeyOut.model_validate(key).model_dump(), secret=secret)


@router.get("/sites/{site_id}/keys", response_model=list[ApiKeyOut])
async def list_keys(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await get_site_checked(db, actor, site_id)
    keys = (await db.scalars(select(ApiKey).where(ApiKey.site_id == site_id))).all()
    return list(keys)  # ApiKeyOut masks: only the 12-char prefix is exposed


@router.post("/sites/{site_id}/keys", response_model=ApiKeyWithSecret, status_code=201)
async def create_key(
    site_id: str,
    body: ApiKeyCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    secret = new_api_key_secret(body.type)
    key = ApiKey(site_id=site_id, prefix=secret[:12], hash=sha256_hex(secret), type=body.type)
    db.add(key)
    await db.flush()
    audit(db, site.org_id, actor.label, "api_key.created", key.id, {"type": body.type})
    await db.commit()
    return _with_secret(key, secret)


@router.post("/sites/{site_id}/keys/{key_id}/rotate", response_model=ApiKeyWithSecret)
async def rotate_key(
    site_id: str,
    key_id: str,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    old = await db.get(ApiKey, key_id)
    if old is None or old.site_id != site_id:
        raise HTTPException(status_code=404, detail="Key not found")
    overlap_hours = request.app.state.settings.key_rotation_overlap_hours
    old.expires_at = utcnow() + timedelta(hours=overlap_hours)

    secret = new_api_key_secret(old.type)
    new = ApiKey(
        site_id=site_id,
        prefix=secret[:12],
        hash=sha256_hex(secret),
        type=old.type,
        rotated_from=old.id,
    )
    db.add(new)
    await db.flush()
    audit(
        db,
        site.org_id,
        actor.label,
        "api_key.rotated",
        old.id,
        {"new_key": new.id, "old_expires_at": old.expires_at.isoformat()},
    )
    await db.commit()
    return _with_secret(new, secret)


@router.delete("/sites/{site_id}/keys/{key_id}", status_code=204)
async def revoke_key(
    site_id: str,
    key_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    key = await db.get(ApiKey, key_id)
    if key is None or key.site_id != site_id:
        raise HTTPException(status_code=404, detail="Key not found")
    key.expires_at = utcnow()
    audit(db, site.org_id, actor.label, "api_key.revoked", key_id)
    await db.commit()
