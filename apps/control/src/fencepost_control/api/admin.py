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
* ``POST /api/v1/account/delete {confirm?, confirm_email?, delete_owned_orgs?,
  code?}`` — the caller's own user; the confirm step also needs the typed
  email address and, with MFA on, ``code`` (TOTP or recovery code). Refused
  (409 ``last_owner``) while the caller is the only owner of an org with other
  members — ownership moves first; orgs only the caller belongs to are
  deleted with the account once ``delete_owned_orgs`` acknowledges it (409
  ``owned_orgs`` otherwise). ``GET /auth/account/deletion`` previews both.
* ``GET /api/v1/orgs/{id}/export?format=json|zip&analytics=0|1`` — all of the
  org's Postgres records (secret hashes left out) and optionally daily
  per-family/verdict counts per site. Audit: ``org.exported``.
* ``POST /api/v1/orgs/{id}/ip-prefix/search {prefix, site_id?}`` — data-subject
  requests (services/dsr.py): the rows a /24 or /48 has in each site's own
  region, with ``confirm_token`` and the ``confirm_text`` to type;
  ``POST /api/v1/orgs/{id}/ip-prefix/delete {prefix, site_id?, confirm,
  confirm_text}`` deletes them and returns the receipt (downloadable
  confirmation). Audit: ``data.ip_prefix_deleted`` (the receipt).

Operators use the same service from the CLI: ``fencepost-control admin …``.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.account import deletion_plan
from fencepost_control.api.auth import clear_auth_cookies
from fencepost_control.api.dashboard import _clickhouses
from fencepost_control.api.deps import Actor, get_actor, get_db, get_site_checked, require_org
from fencepost_control.api.mfa import second_factor_or_400
from fencepost_control.models import Org, User
from fencepost_control.services import dataops, dsr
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
    # The typed confirmation: the account's own email address (confirm step).
    confirm_email: str | None = Field(default=None, max_length=320)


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


async def _confirmed(
    request: Request, db: AsyncSession, token: str, action: str, target: str, user: User
) -> None:
    secret = request.app.state.settings.secret_key
    if not await dataops.consume_confirmation(db, secret, token, action, target, user.id):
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
    await _confirmed(request, db, body.confirm, action, site.id, user)
    try:
        return await dataops.purge_site(
            db, _clickhouses(request), site, user.email, analytics_only=body.scope == "analytics"
        )
    except DataOpsError as exc:
        await dataops.release_confirmation(
            db, request.app.state.settings.secret_key, body.confirm
        )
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
    await _confirmed(request, db, body.confirm, "delete_org", org_id, user)
    try:
        return await dataops.delete_org(
            db, _clickhouses(request), request.app.state.stripe, org, user.email
        )
    except DataOpsError as exc:
        await dataops.release_confirmation(
            db, request.app.state.settings.secret_key, body.confirm
        )
        raise _http(exc) from exc


def _org_refusal(code: str, message: str, orgs: list[dict]) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "code": code,
            "message": message,
            "orgs": [{"id": o["id"], "name": o["name"], "members": o["members"]} for o in orgs],
        },
    )


@router.post("/account/delete")
async def delete_account(
    body: AccountDeleteRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _human(actor)
    plan = await deletion_plan(db, user)
    if plan["blocking"]:
        names = ", ".join(f"{o['name']} ({o['id']})" for o in plan["blocking"])
        raise _org_refusal(
            "last_owner",
            f"You are the only owner of: {names}, which other people belong to. "
            "Make one of them an owner first.",
            plan["blocking"],
        )
    solo = plan["deleted_with_account"]
    if solo and not body.delete_owned_orgs:
        names = ", ".join(f"{o['name']} ({o['id']})" for o in solo)
        raise _org_refusal(
            "owned_orgs",
            f"Deleting your account also deletes {names}, which only you belong to. "
            "Confirm that too (delete_owned_orgs).",
            solo,
        )
    action = f"delete_user:{int(body.delete_owned_orgs)}"
    if not body.confirm:
        summary = {"orgs_deleted_with_account": [o["id"] for o in solo]}
        return _preview(request, action, user.id, user, summary)
    if (body.confirm_email or "").strip().lower() != user.email:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "confirm_email",
                "message": "Type your email address to confirm.",
                "field": "confirm_email",
            },
        )
    if user.totp_enabled_at is not None:
        if not body.code:
            raise HTTPException(status_code=400, detail="Two-factor code required")
        await second_factor_or_400(request, db, user, body.code)
    await _confirmed(request, db, body.confirm, action, user.id, user)
    try:
        receipt = await dataops.delete_user(
            db,
            _clickhouses(request),
            request.app.state.stripe,
            user,
            user.email,
            delete_owned_orgs=bool(solo),
        )
    except DataOpsError as exc:
        await dataops.release_confirmation(
            db, request.app.state.settings.secret_key, body.confirm
        )
        raise _http(exc) from exc
    response = JSONResponse(receipt)
    clear_auth_cookies(response, request.app.state.settings)
    return response


class IpPrefixRequest(BaseModel):
    prefix: str = Field(max_length=100)
    site_id: str | None = Field(default=None, max_length=40)
    confirm: str | None = Field(default=None, max_length=1000)
    # The typed confirmation: the normalised prefix the search answered with.
    confirm_text: str | None = Field(default=None, max_length=100)


def _prefix(body: IpPrefixRequest) -> str:
    try:
        return dsr.normalize_prefix(body.prefix)
    except dsr.PrefixError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _dsr_action(prefix: str, site_id: str | None) -> str:
    return f"ip_prefix_delete:{prefix}:{site_id or '*'}"


async def ip_prefix_request(
    request: Request,
    db: AsyncSession,
    org: Org,
    body: IpPrefixRequest,
    user: User,
    delete: bool,
) -> dict:
    """Search (with a confirmation token) or delete; shared with the admin panel."""
    prefix = _prefix(body)
    clients = _clickhouses(request)
    try:
        sites = await dsr.scope_sites(db, org, body.site_id)
        if not delete:
            found = await dsr.search(clients, sites, prefix)
            token = dataops.issue_confirmation(
                request.app.state.settings.secret_key, _dsr_action(prefix, body.site_id),
                org.id, user.id,
            )
            return {**found, "confirm_token": token, "expires_in": CONFIRM_MAX_AGE_S,
                    "confirm_text": prefix}
        if (body.confirm_text or "").strip().lower() != prefix.lower():
            raise HTTPException(status_code=400, detail="Type the network to confirm.")
        action = _dsr_action(prefix, body.site_id)
        await _confirmed(request, db, body.confirm or "", action, org.id, user)
        if not any(dsr.site_region(s) in clients for s in sites):
            raise HTTPException(
                status_code=409,
                detail="No analytics store is configured for these sites' region; "
                "there is nothing to delete.",
            )
        receipt = await dsr.delete(clients, org, sites, prefix, user.email, body.site_id)
    except DataOpsError as exc:
        await dataops.release_confirmation(
            db, request.app.state.settings.secret_key, body.confirm
        )
        raise _http(exc) from exc
    audit(db, org.id, user.email, "data.ip_prefix_deleted", body.site_id or org.id, receipt)
    await db.commit()
    return receipt


@router.post("/orgs/{org_id}/ip-prefix/search")
async def ip_prefix_search(
    org_id: str,
    body: IpPrefixRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _human(actor)
    await require_org(db, actor, org_id, min_role="owner")
    org = await db.get(Org, org_id)
    return await ip_prefix_request(request, db, org, body, user, delete=False)


@router.post("/orgs/{org_id}/ip-prefix/delete")
async def ip_prefix_delete(
    org_id: str,
    body: IpPrefixRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _human(actor)
    await require_org(db, actor, org_id, min_role="owner")
    org = await db.get(Org, org_id)
    return await ip_prefix_request(request, db, org, body, user, delete=True)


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
