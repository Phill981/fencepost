"""Internal API consumed by the Go decision API. Guarded by X-Internal-Token."""

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import get_db
from fencepost_control.db import utcnow
from fencepost_control.models import ApiKey, Org, Policy, Site
from fencepost_control.schemas import HeartbeatsIn, UsageCounterIn
from fencepost_control.services.heartbeat import record_heartbeats
from fencepost_control.services.plans import monitor_only, normalize_plan, plan_allows
from fencepost_control.services.regions import site_region
from fencepost_control.services.security import sha256_hex
from fencepost_control.services.usage import upsert_usage

router = APIRouter(prefix="/internal/v1", tags=["internal"])


async def check_internal_token(
    request: Request, x_internal_token: str | None = Header(default=None)
) -> None:
    expected = request.app.state.settings.internal_token
    if not x_internal_token or not hmac.compare_digest(
        x_internal_token.encode(), expected.encode()
    ):
        raise HTTPException(status_code=401, detail="Invalid internal token")


@router.get("/entitlements", dependencies=[Depends(check_internal_token)])
async def entitlements(
    x_fencepost_key: str | None = Header(default=None, description="full API key secret"),
    x_fencepost_key_hash: str | None = Header(
        default=None,
        description="sha256 hex of the key: decide's revocation re-check of a license JWT "
        "(claim kh), which never holds the secret itself",
    ),
    key: str | None = Query(
        default=None,
        deprecated=True,
        description="full API key secret; only for decide builds older than the header",
    ),
    host: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    # The header keeps the secret out of access logs and proxy URLs.
    key = x_fencepost_key or key
    by_hash = (x_fencepost_key_hash or "").strip().lower() if not key else ""
    if not key and not (len(by_hash) == 64 and all(c in "0123456789abcdef" for c in by_hash)):
        raise HTTPException(status_code=422, detail="X-Fencepost-Key header required")
    key_hash = sha256_hex(key) if key else by_hash
    api_key = await db.scalar(select(ApiKey).where(ApiKey.hash == key_hash))
    now = utcnow()
    if api_key is None or (api_key.expires_at and api_key.expires_at <= now):
        raise HTTPException(status_code=404, detail="Unknown or expired key")

    if key:  # a hash re-check is decide's background revalidation, not an SDK sighting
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
        "plan": normalize_plan(org.plan),
        "status": site.status,
        "region": site_region(site),
        # Registered domains: decide signs them into the license and binds Web
        # Bot Auth signatures (@authority) to them.
        "domains": [d for d in (site.domains or []) if isinstance(d, str)][:50],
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
    # Second guard behind the compiler's 402: a policy compiled on a paid plan
    # (or the trial) is served monitor-only once the org is back on free.
    site = await db.get(Site, site_id)
    org = await db.get(Org, site.org_id) if site else None
    if org is not None and not plan_allows(org.plan, "enforce"):
        return monitor_only(policy.compiled_json)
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


@router.post("/heartbeats", dependencies=[Depends(check_internal_token)])
async def ingest_heartbeats(body: HeartbeatsIn, db: AsyncSession = Depends(get_db)):
    """decide's per-site "last authenticated SDK call" times (about once a
    minute). Unknown sites are skipped, not refused: decide would only resend."""
    updated = await record_heartbeats(
        db, [(h.site_id, h.seen_at) for h in body.sites], utcnow()
    )
    await db.commit()
    return {"updated": updated}
