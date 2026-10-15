"""DPA data operations: purge a site, delete an org or the own account, export an org.

Owner-only, and only for a signed-in user (management tokens act as admin and
are refused). Every destructive call is two-step:

1. call it without ``confirm`` → ``{"confirm_required": true, "confirm_token",
   "expires_in": 600, "will_delete": {table: rows}}``; nothing changes;
2. call it again with ``{"confirm": "<confirm_token>"}`` within 10 minutes →
   the receipt. The token is bound to the action, the target and the caller.

* ``POST /api/v1/sites/{id}/purge {scope: "all"|"analytics", confirm?}`` —
  ClickHouse rows in the site's own region (+ the site and everything under it
  in Postgres for ``all``). Audit: ``site.purged`` / ``site.analytics_purged``.
* ``POST /api/v1/orgs/{id}/delete {confirm?}`` — every site's analytics, the
  Stripe subscription (cancelled), the org and all its rows incl. its audit
  log; the receipt is logged on ``fencepost.dataops``.
* ``POST /api/v1/account/delete {confirm?, delete_owned_orgs?, code?}`` — the
  caller's own user; ``code`` (TOTP or recovery code) is required when MFA is
  on. Orgs the caller alone owns block it unless ``delete_owned_orgs``.
* ``GET /api/v1/orgs/{id}/export?format=json|zip&analytics=0|1`` — all of the
  org's Postgres records (secret hashes left out) and optionally daily
  per-family/verdict counts per site. Audit: ``org.exported``.

Operators use the same service from the CLI: ``fencepost-control admin …``.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.auth import clear_auth_cookies
from fencepost_control.api.dashboard import _clickhouses
from fencepost_control.api.deps import Actor, get_actor, get_db, get_site_checked, require_org
from fencepost_control.api.mfa import check_second_factor
from fencepost_control.models import Org, User
from fencepost_control.services import dataops
from fencepost_control.services.dataops import CONFIRM_MAX_AGE_S, DataOpsError
from fencepost_control.services.security import audit

router = APIRouter(tags=["data"])


class PurgeRequest(BaseModel):
    scope: Literal["all", "analytics"] = "all"
    confirm: str | None = Field(default=None, max_length=1000)


class ConfirmRequest(BaseModel):
    confirm: str | None = Field(default=None, max_length=1000)


class AccountDeleteRequest(BaseModel):
    confirm: str | None = Field(default=None, max_length=1000)
    delete_owned_orgs: bool = False
    code: str | None = Field(default=None, max_length=32)


def _human(actor: Actor) -> User:
    if actor.user is None:
        raise HTTPException(
            status_code=403, detail="Data deletion and export need a signed-in owner"
        )
    return actor.user


def _preview(request: Request, action: str, target: str, user: User, summary: dict) -> dict:
    token = dataops.issue_confirmation(
        request.app.state.settings.secret_key, action, target, user.id
    )
    return {
        "confirm_required": True,
        "confirm_token": token,
        "expires_in": CONFIRM_MAX_AGE_S,
        "action": action,
        "target": target,
        "will_delete": summary,
    }


def _confirmed(request: Request, token: str, action: str, target: str, user: User) -> None:
    secret = request.app.state.settings.secret_key
    if not dataops.check_confirmation(secret, token, action, target, user.id):
        raise HTTPException(
            status_code=400, detail="Confirmation token invalid or expired; request a new one"
        )


def _http(exc: DataOpsError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


@router.post("/sites/{site_id}/purge")
async def purge_site(
    site_id: str,
    body: PurgeRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _human(actor)
    site = await get_site_checked(db, actor, site_id, min_role="owner")
    action = f"purge_site:{body.scope}"
    if not body.confirm:
        summary = {} if body.scope == "analytics" else await dataops.site_summary(db, site)
        summary["clickhouse"] = list(dataops.ANALYTICS_TABLES)
        return _preview(request, action, site.id, user, summary)
    _confirmed(request, body.confirm, action, site.id, user)
    try:
        return await dataops.purge_site(
            db, _clickhouses(request), site, user.email, analytics_only=body.scope == "analytics"
        )
    except DataOpsError as exc:
        raise _http(exc) from exc


@router.post("/orgs/{org_id}/delete")
async def delete_org(
    org_id: str,
    body: ConfirmRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _human(actor)
    await require_org(db, actor, org_id, min_role="owner")
    org = await db.get(Org, org_id)
    if not body.confirm:
        return _preview(request, "delete_org", org_id, user, await dataops.org_summary(db, org))
    _confirmed(request, body.confirm, "delete_org", org_id, user)
    try:
        return await dataops.delete_org(
            db, _clickhouses(request), request.app.state.stripe, org, user.email
        )
    except DataOpsError as exc:
        raise _http(exc) from exc


@router.post("/account/delete")
async def delete_account(
    body: AccountDeleteRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _human(actor)
    owned = await dataops.sole_owner_orgs(db, user)
    if owned and not body.delete_owned_orgs:
        raise _http(
            DataOpsError(
                "You are the only owner of: "
                + ", ".join(f"{o.name} ({o.id})" for o in owned)
                + ". Transfer ownership, or delete those organisations too (delete_owned_orgs)."
            )
        )
    action = f"delete_user:{int(body.delete_owned_orgs)}"
    if not body.confirm:
        summary = {"orgs_deleted_with_account": [o.id for o in owned]}
        return _preview(request, action, user.id, user, summary)
    _confirmed(request, body.confirm, action, user.id, user)
    if user.totp_enabled_at is not None:
        settings = request.app.state.settings
        if not body.code or not await check_second_factor(db, settings, user, body.code):
            raise HTTPException(status_code=400, detail="Two-factor code required")
    try:
        receipt = await dataops.delete_user(
            db,
            _clickhouses(request),
            request.app.state.stripe,
            user,
            user.email,
            delete_owned_orgs=body.delete_owned_orgs,
        )
    except DataOpsError as exc:
        raise _http(exc) from exc
    response = JSONResponse(receipt)
    clear_auth_cookies(response, request.app.state.settings)
    return response


@router.get("/orgs/{org_id}/export")
async def export_org(
    org_id: str,
    request: Request,
    format: Literal["json", "zip"] = "json",
    analytics: bool = False,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _human(actor)
    await require_org(db, actor, org_id, min_role="owner")
    org = await db.get(Org, org_id)
    try:
        data = await dataops.export_org(db, _clickhouses(request), org, analytics)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Analytics store unavailable") from exc
    audit(db, org_id, user.email, "org.exported", org_id,
          {"format": format, "analytics": analytics})
    await db.commit()
    stamp = data["exported_at"][:10]
    if format == "zip":
        return Response(
            dataops.export_zip(data),
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="fencepost-{org_id}-{stamp}.zip"'
            },
        )
    return JSONResponse(
        data,
        headers={"Content-Disposition": f'attachment; filename="fencepost-{org_id}-{stamp}.json"'},
    )
