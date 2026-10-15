"""Internal API consumed by the Go decision API. Guarded by X-Internal-Token."""

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import get_db
from fencepost_control.db import utcnow
from fencepost_control.models import ApiKey, Org, Policy, Site
from fencepost_control.schemas import UsageCounterIn
from fencepost_control.services.regions import site_region
from fencepost_control.services.security import sha256_hex
from fencepost_control.services.usage import upsert_usage

router = APIRouter(prefix="/internal/v1", tags=["internal"])


async def check_internal_token(
    request: Request, x_internal_token: str | None = Header(default=None)
) -> None:
    expected = request.app.state.settings.internal_token
    if x_internal_token != expected:
        raise HTTPException(status_code=401, detail="Invalid internal token")


@router.get("/entitlements", dependencies=[Depends(check_internal_token)])
async def entitlements(
    key: str = Query(..., description="full API key secret"),
    host: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    api_key = await db.scalar(select(ApiKey).where(ApiKey.hash == sha256_hex(key)))
    now = utcnow()
    if api_key is None or (api_key.expires_at and api_key.expires_at <= now):
        raise HTTPException(status_code=404, detail="Unknown or expired key")

    api_key.last_seen_at = now
    if host:
        api_key.last_seen_host = host

    site = await db.get(Site, api_key.site_id)
    org = await db.get(Org, site.org_id)
    await db.commit()

    # region: the site's data region. Decide signs it into the license JWT and
    # stores the site's events only in that region (services/regions.py).
    body = {
        "site_id": site.id,
        "plan": org.plan,
        "status": site.status,
        "region": site_region(site),
    }
    if site.status == "suspended":
        return JSONResponse(status_code=402, content=body)
    return body


@router.get("/policies/{site_id}", dependencies=[Depends(check_internal_token)])
async def latest_policy(site_id: str, db: AsyncSession = Depends(get_db)):
    policy = await db.scalar(
        select(Policy)
        .where(Policy.site_id == site_id, Policy.is_draft.is_(False))
        .order_by(Policy.version.desc())
        .limit(1)
    )
    if policy is None:
        raise HTTPException(status_code=404, detail="No compiled policy for site")
    return policy.compiled_json


@router.post("/usage", dependencies=[Depends(check_internal_token)])
async def ingest_usage(
    body: list[UsageCounterIn] | UsageCounterIn, db: AsyncSession = Depends(get_db)
):
    counters = body if isinstance(body, list) else [body]
    site_ids = {c.site_id for c in counters}
    known = set(
        (await db.scalars(select(Site.id).where(Site.id.in_(site_ids)))).all()
    )
    unknown = site_ids - known
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown site ids: {sorted(unknown)}")
    touched = await upsert_usage(db, counters)
    await db.commit()
    return {"upserted": touched}
