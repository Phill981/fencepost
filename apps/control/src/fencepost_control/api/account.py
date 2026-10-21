"""The signed-in user's own account (Settings → Account): everything but sign-in itself.

* ``GET/PUT /auth/notifications`` — the all-notifications switch (the same
  ``email_suppressions`` row the one-click unsubscribe writes) and one switch
  per kind (services/notify_prefs.py), enforced by every sending code path.
* ``POST /auth/email-change {email}`` → a 15-minute, single-use link to the
  new address (services/email_change.py); ``DELETE`` cancels it;
  ``POST /auth/email-change/confirm {token}`` switches and notifies the old
  address. The request answers the same whether or not the address is free.
* ``POST /auth/sessions/revoke-others`` — every session but this one.
* ``GET /auth/export`` — the account's own data as a JSON download.
* ``GET /auth/account/deletion`` — what deleting the account would do; the
  deletion itself is ``POST /api/v1/account/delete`` (api/admin.py).

Sessions only: a management token gets 403 everywhere here.
"""

import logging
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.auth import _checked_email, _email_rate_limit, login_rate_limit
from fencepost_control.api.deps import Actor, get_actor, get_db
from fencepost_control.api.mfa import second_factor_or_400
from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.emails.messages import (
    email_change_notice_email,
    email_change_taken_email,
    email_change_verify_email,
)
from fencepost_control.models import (
    NOTIFICATION_KINDS,
    AuditLog,
    LegalConsent,
    Membership,
    Org,
    Site,
    User,
    UserSession,
)
from fencepost_control.services import email_change, notify_prefs, sessions
from fencepost_control.services import locale as loc
from fencepost_control.services.email_change import EmailChangeError
from fencepost_control.services.emailer import EmailDeliveryError
from fencepost_control.services.ratelimit import enforce

log = logging.getLogger("fencepost.account")

router = APIRouter(prefix="/auth", tags=["account"])

#: Email-change requests per user per hour (on top of the per-address limit).
EMAIL_CHANGE_PER_USER = 5
EMAIL_CHANGE_WINDOW_S = 3600
#: Audit rows by the user in the export (newest first).
EXPORT_AUDIT_LIMIT = 1000


def _user(actor: Actor) -> User:
    if actor.user is None:
        raise HTTPException(status_code=403, detail="Account settings belong to users, not tokens")
    return actor.user


def _iso(value) -> str | None:
    return value.isoformat() + "Z" if value else None


# --- notifications --------------------------------------------------------------


class NotificationsUpdate(BaseModel):
    #: false = unsubscribed from every notification (one-click's meaning).
    all: bool | None = None
    kinds: dict[str, bool] = Field(default_factory=dict)


async def _notifications_out(db: AsyncSession, user: User) -> dict[str, Any]:
    prefs = await notify_prefs.preferences(db, user.id)
    return {
        "all_enabled": not await notify_prefs.suppressed(db, user.email),
        "kinds": prefs,
        "groups": {name: list(kinds) for name, kinds in notify_prefs.GROUPS.items()},
        "mandatory": list(notify_prefs.MANDATORY),
    }


@router.get("/notifications")
async def get_notifications(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)):
    return await _notifications_out(db, _user(actor))


@router.put("/notifications")
async def put_notifications(
    body: NotificationsUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _user(actor)
    unknown = sorted(k for k in body.kinds if k not in NOTIFICATION_KINDS)
    if unknown:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "unknown_kind",
                "message": f"Unknown notification kind: {', '.join(unknown)}",
                "field": "kinds",
            },
        )
    if body.kinds:
        await notify_prefs.set_preferences(db, user.id, body.kinds)
    if body.all is not None:
        await notify_prefs.set_all(db, user.email, body.all)
    await db.commit()
    return await _notifications_out(db, user)


# --- email change -----------------------------------------------------------------


class EmailChangeRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    # With two-factor on: a current authenticator code (re-authentication).
    code: str | None = Field(default=None, max_length=64)


#: Without two-factor, changing the address needs a sign-in this recent: a
#: copied or forgotten session alone cannot move the account to a new mailbox.
REAUTH_WINDOW = timedelta(minutes=15)


async def _reauthenticate(
    request: Request, db: AsyncSession, actor: Actor, user: User, code: str | None
) -> None:
    if user.totp_enabled_at is not None:
        if not code:
            raise HTTPException(status_code=403, detail={
                "code": "reauth_mfa",
                "message": "Enter a code from your authenticator app to change your email.",
            })
        await second_factor_or_400(request, db, user, code, allow_recovery=False)
        await db.commit()  # the code's step is used up
        return
    if actor.session is None or utcnow() - actor.session.created_at > REAUTH_WINDOW:
        raise HTTPException(status_code=403, detail={
            "code": "reauth_required",
            "message": "Sign in again (we email a link to your current address), "
            "then change your email.",
        })


class EmailChangeConfirm(BaseModel):
    token: str = Field(min_length=1, max_length=200)


def _change_error(exc: EmailChangeError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail={"code": exc.code, "message": exc.message})


def confirm_url(settings: Settings, token: str) -> str:
    return f"{settings.dashboard_url.rstrip('/')}/email-change?token={token}"


async def _send(request: Request, to: str, mail) -> None:
    try:
        await request.app.state.emailer.send(to, mail.subject, mail.text, html=mail.html)
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "email_failed",
                "message": "We could not send the email just now. Try again in a minute.",
            },
        ) from exc


@router.post("/email-change", status_code=202)
async def request_email_change(
    body: EmailChangeRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    """Email a confirmation link to the new address; the old one stays until it is opened.

    The answer is the same when the address already has an account (that
    address gets a note instead), so this reveals nothing the sign-in form
    does not.
    """
    settings: Settings = request.app.state.settings
    user = _user(actor)
    new_email = _checked_email(settings, body.email)
    await _reauthenticate(request, db, actor, user, body.code)
    await enforce(
        request, "email-change-user", user.id, EMAIL_CHANGE_PER_USER, EMAIL_CHANGE_WINDOW_S
    )
    await _email_rate_limit(request, new_email)
    try:
        token = await email_change.request(db, user, new_email)
    except EmailChangeError as exc:
        raise _change_error(exc) from exc
    minutes = int(email_change.TOKEN_TTL.total_seconds() // 60)
    if token is None:
        # That address has its own account: its owner's language, else the requester's.
        lang = await loc.for_email(db, new_email, user.locale)
        await _send(request, new_email, email_change_taken_email(settings, new_email, lang))
    else:
        mail = email_change_verify_email(
            settings,
            user.email,
            new_email,
            confirm_url(settings, token),
            minutes,
            locale=loc.pick(user.locale),
        )
        await _send(request, new_email, mail)
    log.info("email change requested by %s", user.id)
    return {"sent": True, "email": new_email, "expires_in": minutes * 60}


@router.delete("/email-change", status_code=204)
async def cancel_email_change(
    actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await email_change.cancel_open(db, _user(actor).id)
    await db.commit()


@router.post("/email-change/confirm", dependencies=[Depends(login_rate_limit)])
async def confirm_email_change(
    body: EmailChangeConfirm, request: Request, db: AsyncSession = Depends(get_db)
):
    """Opened from the new mailbox, possibly in another browser: the token is the proof."""
    settings: Settings = request.app.state.settings
    try:
        user, old_email = await email_change.confirm(db, body.token)
    except EmailChangeError as exc:
        raise _change_error(exc) from exc
    # Every other session ends: whoever held one signed in to the old address.
    mine = await _own_session_id(request, db, user.id)
    await sessions.revoke_all(db, user.id, keep_id=mine)
    notice = email_change_notice_email(
        settings, old_email, user.email, utcnow(), locale=loc.pick(user.locale)
    )
    try:
        await request.app.state.emailer.send(
            old_email, notice.subject, notice.text, html=notice.html
        )
    except EmailDeliveryError:
        log.warning("email change notice to the old address of %s failed", user.id)
    return {"ok": True, "email": user.email}


async def _own_session_id(request: Request, db: AsyncSession, user_id: str) -> str | None:
    """The confirming browser's session, when it is one of this user's."""
    data = getattr(request.state, "session", None) or {}
    found = await sessions.resolve(db, data.get("sid")) if data.get("sid") else None
    return found[0].id if found and found[1].id == user_id else None


# --- sessions --------------------------------------------------------------------


@router.post("/sessions/revoke-others")
async def revoke_other_sessions(
    actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    user = _user(actor)
    keep = actor.session.id if actor.session else None
    return {"revoked": await sessions.revoke_all(db, user.id, keep_id=keep)}


# --- export -----------------------------------------------------------------------


@router.get("/export")
async def export_account(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)):
    """Everything stored about the signed-in user (no secrets, no hashes) as JSON."""
    user = _user(actor)
    memberships = (
        await db.execute(
            select(Org.id, Org.name, Membership.role)
            .join(Membership, Membership.org_id == Org.id)
            .where(Membership.user_id == user.id)
        )
    ).all()
    consents = (
        await db.scalars(
            select(LegalConsent)
            .where(LegalConsent.user_id == user.id)
            .order_by(LegalConsent.accepted_at)
        )
    ).all()
    session_rows = (
        await db.scalars(
            select(UserSession)
            .where(UserSession.user_id == user.id)
            .order_by(UserSession.created_at.desc())
        )
    ).all()
    # The user's own actions in orgs they belong to: an address alone is not
    # proof (it may have belonged to someone else before an email change).
    audit_rows = (
        await db.scalars(
            select(AuditLog)
            .where(
                AuditLog.actor == user.email,
                AuditLog.org_id.in_([org_id for org_id, _, _ in memberships]),
            )
            .order_by(AuditLog.at.desc())
            .limit(EXPORT_AUDIT_LIMIT)
        )
    ).all()
    pending = await email_change.pending_for(db, user.id)
    now = utcnow()
    data = {
        "format": "fencepost-account-export/1",
        "exported_at": now.isoformat() + "Z",
        "profile": {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "name": user.name,
            "job_role": user.job_role,
            "heard_about": user.heard_about,
            "timezone": user.timezone,
            "locale": getattr(user, "locale", None),
            "email_verified_at": _iso(user.email_verified_at),
            "marketing_opt_in": bool(user.marketing_opt_in),
            "marketing_opt_in_at": _iso(user.marketing_opt_in_at),
            "mfa_enabled": user.totp_enabled_at is not None,
            "created_at": _iso(user.created_at),
        },
        "memberships": [{"org_id": i, "org_name": n, "role": r} for i, n, r in memberships],
        "legal_consents": [
            {
                "document": c.document,
                "version": c.version,
                "accepted_at": _iso(c.accepted_at),
                "ip_prefix": c.ip_prefix,
                "source": c.source,
            }
            for c in consents
        ],
        "notifications": await _notifications_out(db, user),
        "pending_email_change": (
            {"email": pending.new_email, "expires_at": _iso(pending.expires_at)}
            if pending
            else None
        ),
        "sessions": [
            {
                "id": s.id,
                "created_at": _iso(s.created_at),
                "last_seen_at": _iso(s.last_seen_at),
                "expires_at": _iso(s.expires_at),
                "revoked_at": _iso(s.revoked_at),
                "device": sessions.device_text(s.user_agent),
                "ip_prefix": s.ip_prefix,
            }
            for s in session_rows
        ],
        "audit_log": [
            {
                "org_id": a.org_id,
                "action": a.action,
                "target": a.target,
                "diff": a.diff_json,
                "at": _iso(a.at),
            }
            for a in audit_rows
        ],
    }
    stamp = now.date().isoformat()
    return JSONResponse(
        data,
        headers={
            "Content-Disposition": f'attachment; filename="fencepost-account-{stamp}.json"'
        },
    )


# --- deletion preview -------------------------------------------------------------


async def deletion_plan(db: AsyncSession, user: User) -> dict[str, list[dict[str, Any]]]:
    """Sort the user's orgs by what deleting the account would do to them.

    * ``blocking``: the user is the only owner and others are members — the
      deletion is refused until ownership moves to someone else;
    * ``deleted_with_account``: the user is the only member — the org goes too;
    * ``kept``: someone else owns it as well; only the membership ends.
    """
    rows = (
        await db.execute(
            select(Org, Membership.role)
            .join(Membership, Membership.org_id == Org.id)
            .where(Membership.user_id == user.id)
            .order_by(Org.created_at)
        )
    ).all()
    plan: dict[str, list[dict[str, Any]]] = {
        "blocking": [],
        "deleted_with_account": [],
        "kept": [],
    }
    for org, role in rows:
        members = await db.scalar(
            select(func.count()).select_from(Membership).where(Membership.org_id == org.id)
        )
        owners = await db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.org_id == org.id, Membership.role == "owner")
        )
        sites = await db.scalar(
            select(func.count()).select_from(Site).where(Site.org_id == org.id)
        )
        entry = {"id": org.id, "name": org.name, "role": role, "members": members, "sites": sites}
        if role == "owner" and owners == 1:
            plan["blocking" if members > 1 else "deleted_with_account"].append(entry)
        else:
            plan["kept"].append(entry)
    return plan


@router.get("/account/deletion")
async def account_deletion(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)):
    user = _user(actor)
    return {**await deletion_plan(db, user), "mfa_required": user.totp_enabled_at is not None}

