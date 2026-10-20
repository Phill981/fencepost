"""Public bot report: opt-in share links (owner/admin) + the unauthenticated report.

Routes (one router, full paths, mounted without a prefix):

- ``GET    /api/v1/sites/{site_id}/report-share``  → ``{"share": ShareOut | null}``
- ``POST   /api/v1/sites/{site_id}/report-share``  ``{range, showName}`` →
  201 ``{token, url, share}``; revokes any previous share (one active per site).
  The token is returned ONCE — only its sha256 is stored, like API keys.
- ``PATCH  /api/v1/sites/{site_id}/report-share``  ``{range?, showName?}`` →
  ``{"share"}`` — same link, new settings.
- ``DELETE /api/v1/sites/{site_id}/report-share``  → 204; the link 404s at once.
- ``GET    /public/report/{token}``  → the anonymized report (services/report.py
  documents the field contract). No auth, ``Access-Control-Allow-Origin: *``,
  ``Cache-Control: public, max-age=300``. Unknown, malformed and revoked tokens
  all get the same 404 body. ClickHouse absent or failing → 503 (never demo).

Share management needs the admin role in the site's org (owners and mgmt tokens
qualify). With FENCEPOST_OPEN_DASHBOARD=1 (lab mode) it is unauthenticated,
like the rest of the dashboard-compat API.

Revocation is checked against the database on every public request; only the
computed aggregate is cached in-process (keyed by share id + settings, 5 min).
Downstream HTTP caches may still hold a copy for up to max-age.

``GET /r/{token}`` (the link-preview HTML for crawlers) lives in
api/report_render.py and reuses :func:`resolve_share` / :func:`load_report`.
"""

import logging
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import _catalog, _clickhouse
from fencepost_control.api.deps import get_actor, get_db, get_site_checked
from fencepost_control.db import utcnow
from fencepost_control.models import ReportShare, Site
from fencepost_control.services import report as svc
from fencepost_control.services.security import audit, sha256_hex

log = logging.getLogger("fencepost.report")

router = APIRouter(tags=["report"])

ReportRange = Literal["7d", "30d"]
CACHE_TTL_S = 300
_NOT_FOUND = {"detail": "Not Found"}  # identical to the framework 404


class ShareCreate(BaseModel):
    range: ReportRange = "7d"
    showName: bool = True  # dashboard camelCase contract


class ShareUpdate(BaseModel):
    range: ReportRange | None = None
    showName: bool | None = None


def _share_out(share: ReportShare) -> dict:
    return {
        "id": share.id,
        "prefix": f"{share.prefix}…",
        "range": share.range,
        "showName": share.show_name,
        "createdAt": share.created_at.replace(microsecond=0).isoformat() + "Z",
    }


async def _managed_site(request: Request, db: AsyncSession, site_id: str) -> tuple[Site, str]:
    """The site plus the actor label; admin role required outside lab mode."""
    if request.app.state.settings.open_dashboard:
        site = await db.get(Site, site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found")
        return site, "open-dashboard"
    actor = await get_actor(request, db)
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    return site, actor.label


async def _active_share(db: AsyncSession, site_id: str) -> ReportShare | None:
    return await db.scalar(
        select(ReportShare)
        .where(ReportShare.site_id == site_id, ReportShare.revoked_at.is_(None))
        .order_by(ReportShare.created_at.desc(), ReportShare.id)
        .limit(1)
    )


def _report_url(request: Request, token: str) -> str:
    # Public reports are website pages (fencepost.dev/r/…), not product screens.
    return f"{request.app.state.settings.public_site_url}/r/{token}"


# --------------------------------------------------------------------------
# Share management (owner/admin)
# --------------------------------------------------------------------------

@router.get("/api/v1/sites/{site_id}/report-share")
async def get_share(site_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    site, _ = await _managed_site(request, db, site_id)
    share = await _active_share(db, site.id)
    return {"share": _share_out(share) if share else None}


@router.post("/api/v1/sites/{site_id}/report-share", status_code=201)
async def create_share(
    site_id: str, body: ShareCreate, request: Request, db: AsyncSession = Depends(get_db)
):
    site, actor_label = await _managed_site(request, db, site_id)
    now = utcnow()
    previous = (
        await db.scalars(
            select(ReportShare).where(
                ReportShare.site_id == site.id, ReportShare.revoked_at.is_(None)
            )
        )
    ).all()
    for old in previous:
        old.revoked_at = now
    token = svc.new_share_token()
    share = ReportShare(
        site_id=site.id,
        token_hash=sha256_hex(token),
        prefix=token[:6],
        range=body.range,
        show_name=body.showName,
        created_by=actor_label,
        created_at=now,
    )
    db.add(share)
    await db.flush()
    audit(
        db, site.org_id, actor_label, "report_share.created", share.id,
        {"site": site.id, "range": body.range, "showName": body.showName,
         "replaced": [s.id for s in previous]},
    )
    await db.commit()
    return {"token": token, "url": _report_url(request, token), "share": _share_out(share)}


@router.patch("/api/v1/sites/{site_id}/report-share")
async def update_share(
    site_id: str, body: ShareUpdate, request: Request, db: AsyncSession = Depends(get_db)
):
    site, actor_label = await _managed_site(request, db, site_id)
    share = await _active_share(db, site.id)
    if share is None:
        raise HTTPException(status_code=404, detail="No active report share")
    changes = body.model_dump(exclude_none=True)
    if "range" in changes:
        share.range = changes["range"]
    if "showName" in changes:
        share.show_name = changes["showName"]
    audit(db, site.org_id, actor_label, "report_share.updated", share.id, changes)
    await db.commit()
    return {"share": _share_out(share)}


@router.delete("/api/v1/sites/{site_id}/report-share", status_code=204)
async def revoke_share(site_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    site, actor_label = await _managed_site(request, db, site_id)
    share = await _active_share(db, site.id)
    if share is None:
        raise HTTPException(status_code=404, detail="No active report share")
    share.revoked_at = utcnow()
    audit(db, site.org_id, actor_label, "report_share.revoked", share.id, {"site": site.id})
    await db.commit()
    return Response(status_code=204)


# --------------------------------------------------------------------------
# Public report (no auth)
# --------------------------------------------------------------------------

_PUBLIC_HEADERS = {"Access-Control-Allow-Origin": "*", "X-Content-Type-Options": "nosniff"}


def _not_found() -> JSONResponse:
    return JSONResponse(
        _NOT_FOUND, status_code=404, headers={**_PUBLIC_HEADERS, "Cache-Control": "no-store"}
    )


def _cache(request: Request) -> dict:
    cache = getattr(request.app.state, "report_cache", None)
    if cache is None:
        cache = {}
        request.app.state.report_cache = cache
    return cache


async def resolve_share(db: AsyncSession, token: str) -> tuple[ReportShare, Site] | None:
    """The active share + its active site for a token, else None (→ the one 404).

    Shared by the JSON endpoint and the link-preview renderer (api/report_render.py)
    so both apply exactly the same not-found rules.
    """
    if not svc.looks_like_token(token):
        return None
    share = await db.scalar(
        select(ReportShare).where(
            ReportShare.token_hash == sha256_hex(token), ReportShare.revoked_at.is_(None)
        )
    )
    site = await db.get(Site, share.site_id) if share else None
    if share is None or site is None or site.status != "active":
        return None
    return share, site


async def load_report(
    request: Request, db: AsyncSession, share: ReportShare, site: Site
) -> dict | None:
    """The public payload (5-min in-process cache), or None when ClickHouse is
    absent or failing (callers answer 503 — never demo data)."""
    key = (share.id, share.range, share.show_name)
    cache = _cache(request)
    hit = cache.get(key)
    now = time.monotonic()
    if hit and hit[0] > now:
        return hit[1]
    ch = _clickhouse(request, site.data_region)  # public: no dash_ctx, so name the region
    if ch is None:
        return None
    try:
        payload = await svc.public_report(
            ch,
            site.id,
            await _catalog(db),
            range_key=share.range,
            site=svc.site_label(site.name, site.domains, share.show_name),
            site_hidden=not share.show_name,
        )
    except Exception:
        log.warning("public report query failed", exc_info=True)
        return None
    if len(cache) > 1024:
        cache.clear()
    cache[key] = (now + CACHE_TTL_S, payload)
    return payload


@router.get("/public/report/{token}")
async def public_report(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    found = await resolve_share(db, token)
    if found is None:
        return _not_found()
    payload = await load_report(request, db, *found)
    if payload is None:
        return _unavailable()
    return JSONResponse(
        payload,
        headers={**_PUBLIC_HEADERS, "Cache-Control": f"public, max-age={CACHE_TTL_S}"},
    )


def _unavailable() -> JSONResponse:
    return JSONResponse(
        {"detail": "Report temporarily unavailable"},
        status_code=503,
        headers={**_PUBLIC_HEADERS, "Cache-Control": "no-store", "Retry-After": "60"},
    )
