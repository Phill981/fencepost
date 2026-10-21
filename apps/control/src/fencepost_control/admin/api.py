"""Admin API (``/admin/v1``), the public legal endpoints and the re-acceptance flow.

Access (admin/access.py): every ``/admin/v1`` route except ``GET /session``
and ``POST /session/step-up`` needs an admin whose session passed TOTP within
FENCEPOST_ADMIN_SESSION_MAX_AGE (8 h). Every write records an ``admin_audit``
row (who, what, before/after) in the same transaction.

* ``POST /admin/auth/magic-link {email}`` — a sign-in link to the admin host
  (``<admin>/admin/login/verify?token=…``), only for admins; the answer is the
  same for anyone. The link is redeemed with the normal ``POST /auth/verify``
  (+ ``/auth/mfa/verify``).
* ``GET  /admin/v1/session`` · ``POST /admin/v1/session/step-up {code}``
* ``GET  /admin/v1/kpis/{overview|funnel|revenue|usage|system}``
* ``GET  /admin/v1/users`` · ``/users/{id}`` · ``POST /users/{id}/{suspend|unsuspend|
  revoke-sessions|resend-link|admin|delete}``
* ``GET  /admin/v1/orgs`` · ``/orgs/{id}`` · ``POST /orgs/{id}/{suspend|unsuspend|plan|
  trial|delete}`` · ``POST /orgs/{id}/ip-prefix/{search|delete}`` (data-subject
  requests, services/dsr.py; same bodies as the owner API in api/admin.py)
* ``GET  /admin/v1/legal`` · ``/legal/{doc}`` · ``PUT|DELETE /legal/{doc}/draft/{locale}`` ·
  ``POST /legal/{doc}/publish`` · ``GET|PUT /admin/v1/company``
* ``GET  /admin/v1/broadcasts`` · ``/broadcasts/{id}`` · ``POST /broadcasts/{id}/{retry|pause|
  resume}``
* ``GET  /admin/v1/audit``

Public: ``GET /public/legal/{document}?locale=de|en`` (cache headers + ETag),
``GET /public/company``. Signed-in users: ``GET /auth/legal/pending``,
``POST /auth/legal/accept {document, version}``.
"""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.admin import kpis
from fencepost_control.admin.access import (
    Admin,
    admin_count,
    admin_expires_at,
    admin_origin_only,
    dev_admin_login,
    is_admin,
    mfa_fresh,
    record,
    require_admin,
    signed_in_admin,
)
from fencepost_control.api.admin import IpPrefixRequest, ip_prefix_request
from fencepost_control.api.auth import _email_rate_limit, login_rate_limit, session_json
from fencepost_control.api.dashboard import _clickhouses
from fencepost_control.api.deps import Actor, get_actor, get_db
from fencepost_control.api.mfa import second_factor_or_400
from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.emails.messages import magic_link_email
from fencepost_control.models import (
    CONSENT_DOCUMENTS,
    LEGAL_LOCALES,
    AdminAudit,
    ApiKey,
    AuditLog,
    FakeStripeObject,
    LegalBroadcast,
    LegalBroadcastRecipient,
    LegalConsent,
    Membership,
    Org,
    Site,
    UsageHourly,
    User,
    UserSession,
)
from fencepost_control.schemas import MfaCode
from fencepost_control.services import accounts, broadcast, dataops, legal, sessions
from fencepost_control.services import locale as loc
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.dataops import CONFIRM_MAX_AGE_S, DataOpsError
from fencepost_control.services.jobs import set_sites_status
from fencepost_control.services.plans import PLANS, TRIAL_PLAN, normalize_plan
from fencepost_control.services.ratelimit import client_ip
from fencepost_control.services.security import csrf_token_for
from fencepost_control.services.stripe_objects import from_ts

router = APIRouter(
    prefix="/admin/v1", tags=["admin"], dependencies=[Depends(admin_origin_only)]
)
auth_router = APIRouter(
    prefix="/admin/auth", tags=["admin"], dependencies=[Depends(admin_origin_only)]
)
public_router = APIRouter(tags=["public"])
consent_router = APIRouter(prefix="/auth/legal", tags=["auth"])

LIST_LIMIT = 5000


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() + "Z" if value else None


def _legal_http(exc: legal.LegalError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


# --- sign-in and session ------------------------------------------------------------


class AdminLinkRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


@auth_router.post("/magic-link", dependencies=[Depends(login_rate_limit)])
async def admin_magic_link(
    body: AdminLinkRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    settings: Settings = request.app.state.settings
    email = body.email.strip().lower()
    await _email_rate_limit(request, email)  # one address must not be flooded
    user = await db.scalar(select(User).where(User.email == email))
    out: dict[str, Any] = {"sent": True}
    if user is None or user.suspended_at is not None or not is_admin(user, settings):
        return out
    token = accounts.issue_link_token(settings, email, "/admin")
    link = f"{settings.admin_origin}/admin/login/verify?token={token}"
    mail = magic_link_email(settings, email, link, locale=loc.pick(user.locale))
    await request.app.state.emailer.send(email, mail.subject, mail.text, html=mail.html)
    if accounts.dev_links_enabled(settings):
        out["dev_link"] = link
    return out


@auth_router.post("/dev-login", dependencies=[Depends(login_rate_limit)])
async def admin_dev_login(
    body: AdminLinkRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    """Local dev only: a FENCEPOST_ADMIN_EMAILS address is signed in at once.

    404 everywhere else (see ``access.dev_admin_login``), so the panel falls
    back to the sign-in link.
    """
    settings: Settings = request.app.state.settings
    email = body.email.strip().lower()
    if not dev_admin_login(email, settings):
        raise HTTPException(status_code=404, detail="Not found")
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, is_admin=True, email_verified_at=utcnow())
        db.add(user)
        await db.flush()
    elif user.suspended_at is not None:
        raise HTTPException(status_code=404, detail="Not found")
    return await session_json(request, db, user, {"ok": True}, mfa_verified=True)


@router.get("/session")
async def admin_session(request: Request, admin: Admin = Depends(signed_in_admin)):
    settings: Settings = request.app.state.settings
    dev = dev_admin_login(admin.user.email, settings)
    return {
        "user": {"id": admin.user.id, "email": admin.user.email, "name": admin.user.name},
        "mfa_enrolled": dev or admin.user.totp_enabled_at is not None,
        "mfa_fresh": dev or mfa_fresh(admin.session, settings),
        "dev_login": dev,
        "expires_at": _iso(admin_expires_at(admin.session, settings)),
        "app_url": settings.dashboard_url.rstrip("/"),
        "test_mode": isinstance(request.app.state.stripe, FakeStripe),
        # The admin host is another origin than the control plane: it cannot
        # read the fp_csrf cookie, so it gets the session's token here.
        "csrf_token": csrf_token_for(settings.secret_key, request.state.session["sid"]),
    }


@router.post("/session/step-up")
async def step_up(
    body: MfaCode,
    request: Request,
    admin: Admin = Depends(signed_in_admin),
    db: AsyncSession = Depends(get_db),
):
    """A fresh TOTP code (no recovery code) confirms this session for the admin API."""
    settings: Settings = request.app.state.settings
    user = await db.get(User, admin.user.id)
    if user.totp_enabled_at is None:
        raise HTTPException(status_code=409, detail="Enrol two-factor authentication first")
    await second_factor_or_400(request, db, user, body.code, allow_recovery=False)
    sess = await db.get(UserSession, admin.session.id)
    sess.mfa_verified_at = utcnow()
    record(db, admin, "admin.step_up", "session", sess.id)
    await db.commit()
    return {"mfa_fresh": True, "expires_at": _iso(admin_expires_at(sess, settings))}


# --- KPIs ------------------------------------------------------------------------


@router.get("/kpis/overview")
async def kpi_overview(_: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await kpis.overview(db, utcnow())


@router.get("/kpis/funnel")
async def kpi_funnel(_: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await kpis.funnel(db, utcnow())


@router.get("/kpis/revenue")
async def kpi_revenue(
    request: Request, _: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    return await kpis.revenue(
        db, utcnow(), isinstance(request.app.state.stripe, FakeStripe), _clickhouses(request)
    )


@router.get("/kpis/usage")
async def kpi_usage(
    request: Request, _: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    return await kpis.usage(db, utcnow(), _clickhouses(request))


@router.get("/kpis/system")
async def kpi_system(
    request: Request, _: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    settings: Settings = request.app.state.settings
    return await kpis.system(
        db,
        utcnow(),
        _clickhouses(request),
        settings.decide_url,
        settings.enable_scheduler,
        http=getattr(request.app.state, "admin_http", None),
    )


# --- users ----------------------------------------------------------------------------


def _user_row(user: User, settings: Settings) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "created_at": _iso(user.created_at),
        "is_admin": is_admin(user, settings),
        "mfa_enabled": user.totp_enabled_at is not None,
        "suspended": user.suspended_at is not None,
        "suspended_at": _iso(user.suspended_at),
        "email_verified_at": _iso(user.email_verified_at),
        "heard_about": user.heard_about,
        "marketing_opt_in": getattr(user, "marketing_opt_in", None),
    }


@router.get("/users")
async def list_users(
    request: Request, _: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    settings: Settings = request.app.state.settings
    users = list(
        (await db.scalars(select(User).order_by(User.created_at.desc()).limit(LIST_LIMIT))).all()
    )
    last_seen = dict(
        (
            await db.execute(
                select(UserSession.user_id, func.max(UserSession.last_seen_at)).group_by(
                    UserSession.user_id
                )
            )
        ).all()
    )
    orgs: dict[str, list[dict[str, str]]] = {}
    for uid, oid, name, plan, role in (
        await db.execute(
            select(Membership.user_id, Org.id, Org.name, Org.plan, Membership.role).join(
                Org, Org.id == Membership.org_id
            )
        )
    ).all():
        orgs.setdefault(uid, []).append(
            {"id": oid, "name": name, "plan": normalize_plan(plan), "role": role}
        )
    return {
        "rows": [
            {
                **_user_row(u, settings),
                "last_seen_at": _iso(last_seen.get(u.id)),
                "orgs": orgs.get(u.id, []),
            }
            for u in users
        ],
        "truncated": len(users) == LIST_LIMIT,
    }


async def _get_user(db: AsyncSession, user_id: str) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


async def _target_audit(db: AsyncSession, target_type: str, target_id: str) -> list[dict]:
    rows = (
        await db.scalars(
            select(AdminAudit)
            .where(AdminAudit.target_type == target_type, AdminAudit.target_id == target_id)
            .order_by(AdminAudit.at.desc())
            .limit(200)
        )
    ).all()
    return [_audit_row(r) for r in rows]


def _audit_row(r: AdminAudit) -> dict[str, Any]:
    return {
        "id": r.id,
        "at": _iso(r.at),
        "actor": r.actor_email,
        "action": r.action,
        "target_type": r.target_type,
        "target_id": r.target_id,
        "before": r.before_json,
        "after": r.after_json,
        "note": r.note,
    }


@router.get("/users/{user_id}")
async def user_detail(
    user_id: str,
    request: Request,
    _: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    settings: Settings = request.app.state.settings
    user = await _get_user(db, user_id)
    memberships = (
        await db.execute(
            select(Org, Membership.role)
            .join(Membership, Membership.org_id == Org.id)
            .where(Membership.user_id == user.id)
        )
    ).all()
    sess = (
        await db.scalars(
            select(UserSession)
            .where(UserSession.user_id == user.id)
            .order_by(UserSession.last_seen_at.desc())
            .limit(50)
        )
    ).all()
    now = utcnow()
    consents = (
        await db.scalars(
            select(LegalConsent)
            .where(LegalConsent.user_id == user.id)
            .order_by(LegalConsent.accepted_at.desc())
        )
    ).all()
    org_audit = (
        await db.scalars(
            select(AuditLog)
            .where(AuditLog.actor == user.email)
            .order_by(AuditLog.at.desc())
            .limit(100)
        )
    ).all()
    return {
        **_user_row(user, settings),
        "first_name": getattr(user, "first_name", None),
        "last_name": getattr(user, "last_name", None),
        "tour_completed_at": _iso(user.tour_completed_at),
        "orgs": [
            {
                "id": o.id,
                "name": o.name,
                "plan": normalize_plan(o.plan),
                "role": role,
                "suspended": o.suspended_at is not None,
            }
            for o, role in memberships
        ],
        "sessions": [
            {
                "id": s.id,
                "created_at": _iso(s.created_at),
                "last_seen_at": _iso(s.last_seen_at),
                "expires_at": _iso(s.expires_at),
                "user_agent": sessions.device_text(s.user_agent),
                "mfa_verified_at": _iso(s.mfa_verified_at),
                "live": s.revoked_at is None and s.expires_at > now,
            }
            for s in sess
        ],
        "consents": [
            {
                "document": c.document,
                "version": c.version,
                "accepted_at": _iso(c.accepted_at),
                "source": c.source,
                "ip_prefix": c.ip_prefix,
            }
            for c in consents
        ],
        "pending_reaccept": await legal.needs_reaccept(db, user),
        "audit": await _target_audit(db, "user", user.id),
        "activity": [
            {"at": _iso(a.at), "org_id": a.org_id, "action": a.action, "target": a.target}
            for a in org_audit
        ],
    }


class NoteBody(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


def _not_self(admin: Admin, user: User, what: str) -> None:
    if admin.user.id == user.id:
        raise HTTPException(status_code=409, detail=f"You cannot {what} your own account here")


@router.post("/users/{user_id}/suspend")
async def suspend_user(
    user_id: str,
    body: NoteBody | None = None,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user(db, user_id)
    _not_self(admin, user, "suspend")
    before = {"suspended_at": _iso(user.suspended_at)}
    if user.suspended_at is None:
        user.suspended_at = utcnow()
    record(
        db,
        admin,
        "user.suspend",
        "user",
        user.id,
        before,
        {"suspended_at": _iso(user.suspended_at)},
        body.note if body else None,
    )
    await db.commit()
    revoked = await sessions.revoke_all(db, user.id)
    return {"suspended": True, "sessions_revoked": revoked}


@router.post("/users/{user_id}/unsuspend")
async def unsuspend_user(
    user_id: str,
    body: NoteBody | None = None,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user(db, user_id)
    before = {"suspended_at": _iso(user.suspended_at)}
    user.suspended_at = None
    record(
        db,
        admin,
        "user.unsuspend",
        "user",
        user.id,
        before,
        {"suspended_at": None},
        body.note if body else None,
    )
    await db.commit()
    return {"suspended": False}


@router.post("/users/{user_id}/revoke-sessions")
async def revoke_user_sessions(
    user_id: str, admin: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    user = await _get_user(db, user_id)
    keep = admin.session.id if admin.user.id == user.id else None
    revoked = await sessions.revoke_all(db, user.id, keep_id=keep)
    record(db, admin, "user.revoke_sessions", "user", user.id, None, {"revoked": revoked})
    await db.commit()
    return {"revoked": revoked}


@router.post("/users/{user_id}/resend-link")
async def resend_link(
    user_id: str,
    request: Request,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    settings: Settings = request.app.state.settings
    user = await _get_user(db, user_id)
    if user.suspended_at is not None:
        raise HTTPException(status_code=409, detail="The user is suspended")
    token = accounts.issue_link_token(settings, user.email)
    mail = magic_link_email(
        settings, user.email, accounts.link_url(settings, token), locale=loc.pick(user.locale)
    )
    await request.app.state.emailer.send(user.email, mail.subject, mail.text, html=mail.html)
    record(db, admin, "user.resend_link", "user", user.id, None, {"sent_to": user.email})
    await db.commit()
    return {"sent": True}


class AdminFlag(BaseModel):
    is_admin: bool


@router.post("/users/{user_id}/admin")
async def set_admin(
    user_id: str,
    body: AdminFlag,
    request: Request,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    settings: Settings = request.app.state.settings
    user = await _get_user(db, user_id)
    before = {"is_admin": is_admin(user, settings)}
    if not body.is_admin:
        if user.email.lower() in settings.admin_email_list:
            raise HTTPException(
                status_code=409,
                detail="This address is listed in FENCEPOST_ADMIN_EMAILS; remove it there",
            )
        if before["is_admin"] and await admin_count(db, settings) <= 1:
            raise HTTPException(status_code=409, detail="The last admin cannot be removed")
    user.is_admin = body.is_admin
    record(db, admin, "user.set_admin", "user", user.id, before, {"is_admin": body.is_admin})
    await db.commit()
    return {"is_admin": is_admin(user, settings)}


class DeleteBody(BaseModel):
    confirm: str | None = Field(default=None, max_length=1000)
    delete_owned_orgs: bool = False


def _confirm_preview(request: Request, action: str, target: str, admin: Admin, summary: dict):
    token = dataops.issue_confirmation(
        request.app.state.settings.secret_key, action, target, admin.user.id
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
    request: Request, db: AsyncSession, body: DeleteBody, action: str, target: str, admin: Admin
):
    if not await dataops.consume_confirmation(
        db, request.app.state.settings.secret_key, body.confirm or "", action, target,
        admin.user.id,
    ):
        raise HTTPException(status_code=409, detail="Confirmation expired or invalid; start again")


@router.post("/users/{user_id}/delete")
async def delete_user(
    user_id: str,
    body: DeleteBody,
    request: Request,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user(db, user_id)
    _not_self(admin, user, "delete")
    if body.confirm is None:
        summary = await dataops.cascade(db, User.__table__, User.__table__.c.id == user.id, True)
        owned = await dataops.sole_owner_orgs(db, user)
        preview = _confirm_preview(request, "admin.user.delete", user.id, admin, summary)
        preview["sole_owner_of"] = [{"id": o.id, "name": o.name} for o in owned]
        return preview
    await _confirmed(request, db, body, "admin.user.delete", user.id, admin)
    before = {"email": user.email, "name": user.name}
    actor = admin.user.email
    try:
        receipt = await dataops.delete_user(
            db,
            _clickhouses(request),
            request.app.state.stripe,
            user,
            actor,
            delete_owned_orgs=body.delete_owned_orgs,
        )
    except DataOpsError as exc:
        await dataops.release_confirmation(
            db, request.app.state.settings.secret_key, body.confirm
        )
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    record(db, admin, "user.delete", "user", user_id, before, receipt)
    await db.commit()
    return receipt


# --- orgs --------------------------------------------------------------------------------


def _org_row(org: Org) -> dict[str, Any]:
    return {
        "id": org.id,
        "name": org.name,
        "plan": normalize_plan(org.plan),
        "created_at": _iso(org.created_at),
        "trial_ends_at": _iso(org.trial_ends_at),
        "subscription_status": org.subscription_status,
        "cancel_at_period_end": org.cancel_at_period_end,
        "current_period_end": _iso(org.current_period_end),
        "grace_until": _iso(org.grace_until),
        "suspended": org.suspended_at is not None,
        "suspended_at": _iso(org.suspended_at),
        "plan_override_at": _iso(org.plan_override_at),
        "region": org.region,
        "country": org.country,
        "company_size": org.company_size,
        "vat_id": org.vat_id,
        "website": org.website,
        "primary_goals": org.primary_goals,
    }


@router.get("/orgs")
async def list_orgs(_: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    orgs = list(
        (await db.scalars(select(Org).order_by(Org.created_at.desc()).limit(LIST_LIMIT))).all()
    )
    members = dict(
        (
            await db.execute(select(Membership.org_id, func.count()).group_by(Membership.org_id))
        ).all()
    )
    sites = dict((await db.execute(select(Site.org_id, func.count()).group_by(Site.org_id))).all())
    owners: dict[str, str] = {}
    for oid, email in (
        await db.execute(
            select(Membership.org_id, User.email)
            .join(User, User.id == Membership.user_id)
            .where(Membership.role == "owner")
        )
    ).all():
        owners.setdefault(oid, email)
    since = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    usage = dict(
        (
            await db.execute(
                select(Site.org_id, func.sum(UsageHourly.decisions))
                .join(Site, Site.id == UsageHourly.site_id)
                .where(UsageHourly.hour >= since)
                .group_by(Site.org_id)
            )
        ).all()
    )
    return {
        "rows": [
            {
                **_org_row(o),
                "members": int(members.get(o.id, 0)),
                "sites": int(sites.get(o.id, 0)),
                "owner": owners.get(o.id),
                "decisions_month": int(usage.get(o.id) or 0),
            }
            for o in orgs
        ],
        "truncated": len(orgs) == LIST_LIMIT,
    }


async def _get_org(db: AsyncSession, org_id: str) -> Org:
    org = await db.get(Org, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Org not found")
    return org


@router.get("/orgs/{org_id}")
async def org_detail(
    org_id: str,
    request: Request,
    _: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    settings: Settings = request.app.state.settings
    org = await _get_org(db, org_id)
    members = (
        await db.execute(
            select(User, Membership.role)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.org_id == org.id)
        )
    ).all()
    site_rows = (await db.scalars(select(Site).where(Site.org_id == org.id))).all()
    keys = (
        await db.execute(
            select(ApiKey.site_id, func.count(), func.max(ApiKey.last_seen_at))
            .where(ApiKey.site_id.in_([s.id for s in site_rows]))
            .group_by(ApiKey.site_id)
        )
    ).all()
    key_info = {sid: (n, seen) for sid, n, seen in keys}
    invoices: list[dict[str, Any]] | None = None
    if isinstance(request.app.state.stripe, FakeStripe) and org.stripe_customer_id:
        rows = (
            await db.scalars(
                select(FakeStripeObject.data).where(
                    FakeStripeObject.object == "invoice",
                    FakeStripeObject.customer == org.stripe_customer_id,
                )
            )
        ).all()
        invoices = [
            {
                "id": inv.get("id"),
                "number": inv.get("number"),
                "status": kpis._invoice_bucket(inv),
                "total_cents": inv.get("total"),
                "created": _iso(from_ts(inv.get("created"))),
                "reason": inv.get("billing_reason"),
            }
            for inv in sorted(rows, key=lambda i: -(i.get("created") or 0))
        ]
    elif org.stripe_customer_id:
        try:
            invoices = await request.app.state.stripe.list_invoices(org.stripe_customer_id)
        except Exception:
            invoices = None
    org_audit = (
        await db.scalars(
            select(AuditLog)
            .where(AuditLog.org_id == org.id)
            .order_by(AuditLog.at.desc())
            .limit(100)
        )
    ).all()
    return {
        **_org_row(org),
        "stripe_customer_id": org.stripe_customer_id,
        "stripe_subscription_id": org.stripe_subscription_id,
        "spend_cap_cents": org.spend_cap_cents,
        "intended_plan": org.intended_plan,
        "test_mode": isinstance(request.app.state.stripe, FakeStripe),
        "members": [
            {
                "id": u.id,
                "email": u.email,
                "name": u.name,
                "role": role,
                "is_admin": is_admin(u, settings),
            }
            for u, role in members
        ],
        "sites": [
            {
                "id": s.id,
                "name": s.name,
                "domains": s.domains,
                "status": s.status,
                "data_region": s.data_region,
                "created_at": _iso(s.created_at),
                "keys": key_info.get(s.id, (0, None))[0],
                "last_seen_at": _iso(key_info.get(s.id, (0, None))[1]),
            }
            for s in site_rows
        ],
        "invoices": invoices,
        "audit": await _target_audit(db, "org", org.id),
        "activity": [
            {
                "at": _iso(a.at),
                "actor": a.actor,
                "action": a.action,
                "target": a.target,
                "diff": a.diff_json,
            }
            for a in org_audit
        ],
    }


@router.post("/orgs/{org_id}/suspend")
async def suspend_org(
    org_id: str,
    body: NoteBody | None = None,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    org = await _get_org(db, org_id)
    before = {"suspended_at": _iso(org.suspended_at)}
    if org.suspended_at is None:
        org.suspended_at = utcnow()
    await set_sites_status(db, org.id, "suspended")
    record(
        db,
        admin,
        "org.suspend",
        "org",
        org.id,
        before,
        {"suspended_at": _iso(org.suspended_at), "sites": "suspended"},
        body.note if body else None,
    )
    await db.commit()
    return {"suspended": True}


@router.post("/orgs/{org_id}/unsuspend")
async def unsuspend_org(
    org_id: str,
    body: NoteBody | None = None,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    org = await _get_org(db, org_id)
    before = {"suspended_at": _iso(org.suspended_at)}
    org.suspended_at = None
    # A lapsed payment grace keeps its own suspension (jobs.py lifts it on payment).
    lapsed = org.grace_until is not None and org.grace_until <= utcnow()
    if not lapsed:
        await set_sites_status(db, org.id, "active")
    record(
        db,
        admin,
        "org.unsuspend",
        "org",
        org.id,
        before,
        {"suspended_at": None, "sites": "suspended (payment grace over)" if lapsed else "active"},
        body.note if body else None,
    )
    await db.commit()
    return {"suspended": False, "sites_active": not lapsed}


class PlanBody(BaseModel):
    plan: str
    note: str | None = Field(default=None, max_length=1000)


@router.post("/orgs/{org_id}/plan")
async def override_plan(
    org_id: str,
    body: PlanBody,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Set the org's plan in the database only. Stripe is NOT touched: an existing
    subscription keeps billing its own plan, and its next webhook may set it back."""
    if body.plan not in PLANS:
        raise HTTPException(status_code=422, detail=f"plan must be one of {', '.join(PLANS)}")
    org = await _get_org(db, org_id)
    before = {"plan": normalize_plan(org.plan)}
    org.plan = body.plan
    org.plan_override_at = utcnow()
    record(
        db,
        admin,
        "org.plan_override",
        "org",
        org.id,
        before,
        {"plan": body.plan, "stripe": "not changed"},
        body.note,
    )
    await db.commit()
    return {"plan": body.plan, "stripe_changed": False, "subscription": org.stripe_subscription_id}


class TrialBody(BaseModel):
    days: int = Field(ge=1, le=90)
    note: str | None = Field(default=None, max_length=1000)


@router.post("/orgs/{org_id}/trial")
async def extend_trial(
    org_id: str,
    body: TrialBody,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    org = await _get_org(db, org_id)
    if org.stripe_subscription_id:
        raise HTTPException(
            status_code=409, detail="The org has a subscription; no trial to extend"
        )
    now = utcnow()
    before = {"trial_ends_at": _iso(org.trial_ends_at), "plan": normalize_plan(org.plan)}
    base = org.trial_ends_at if org.trial_ends_at and org.trial_ends_at > now else now
    org.trial_ends_at = base + timedelta(days=body.days)
    if normalize_plan(org.plan) == "free":
        org.plan = TRIAL_PLAN
    record(
        db,
        admin,
        "org.extend_trial",
        "org",
        org.id,
        before,
        {"trial_ends_at": _iso(org.trial_ends_at), "plan": normalize_plan(org.plan)},
        body.note,
    )
    await db.commit()
    return {"trial_ends_at": _iso(org.trial_ends_at), "plan": normalize_plan(org.plan)}


@router.post("/orgs/{org_id}/delete")
async def delete_org(
    org_id: str,
    body: DeleteBody,
    request: Request,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    org = await _get_org(db, org_id)
    if body.confirm is None:
        summary = await dataops.org_summary(db, org)
        return _confirm_preview(request, "admin.org.delete", org.id, admin, summary)
    await _confirmed(request, db, body, "admin.org.delete", org.id, admin)
    before = {"name": org.name, "plan": normalize_plan(org.plan)}
    try:
        receipt = await dataops.delete_org(
            db, _clickhouses(request), request.app.state.stripe, org, admin.user.email
        )
    except DataOpsError as exc:
        await dataops.release_confirmation(
            db, request.app.state.settings.secret_key, body.confirm
        )
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    record(db, admin, "org.delete", "org", org_id, before, receipt)
    await db.commit()
    return receipt


@router.post("/orgs/{org_id}/ip-prefix/search")
async def ip_prefix_search(
    org_id: str,
    body: IpPrefixRequest,
    request: Request,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    org = await _get_org(db, org_id)
    return await ip_prefix_request(request, db, org, body, admin.user, delete=False)


@router.post("/orgs/{org_id}/ip-prefix/delete")
async def ip_prefix_delete(
    org_id: str,
    body: IpPrefixRequest,
    request: Request,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    org = await _get_org(db, org_id)
    receipt = await ip_prefix_request(request, db, org, body, admin.user, delete=True)
    record(db, admin, "org.ip_prefix_deleted", "org", org_id, None,
           {"receipt_id": receipt["receipt_id"], "prefix": receipt["prefix"],
            "totals": receipt["totals"], "site_id": body.site_id})
    await db.commit()
    return receipt


# --- audit ----------------------------------------------------------------------------


@router.get("/audit")
async def audit_list(
    _: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    target_type: str | None = None,
    target_id: str | None = None,
):
    q = select(AdminAudit).order_by(AdminAudit.at.desc()).limit(LIST_LIMIT)
    if target_type:
        q = q.where(AdminAudit.target_type == target_type)
    if target_id:
        q = q.where(AdminAudit.target_id == target_id)
    return {"rows": [_audit_row(r) for r in (await db.scalars(q)).all()]}


# --- legal documents ------------------------------------------------------------------


def _doc_row(r) -> dict[str, Any]:
    return {
        "id": r.id,
        "document": r.document,
        "locale": r.locale,
        "version": r.version,
        "status": r.status,
        "body": r.body,
        "summary_of_changes": r.summary_of_changes,
        "material_change": r.material_change,
        "effective_at": _iso(r.effective_at),
        "published_at": _iso(r.published_at),
        "published_by": r.published_by,
        "updated_at": _iso(r.updated_at),
        "updated_by": r.updated_by,
    }


@router.get("/legal")
async def legal_overview(_: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await legal.ensure_seeded(db)
    out = []
    for document in ("imprint", "terms", "privacy"):
        latest = await legal.latest_published(db, document)
        drafts = [loc for loc in LEGAL_LOCALES if await legal.draft(db, document, loc)]
        out.append(
            {
                "document": document,
                "version": latest.version if latest else None,
                "published_at": _iso(latest.published_at) if latest else None,
                "material_change": latest.material_change if latest else False,
                "drafts": drafts,
                "consents": await legal.consent_count(db, document, latest.version)
                if latest and document in CONSENT_DOCUMENTS
                else None,
            }
        )
    return {"documents": out}


@router.get("/legal/{document}")
async def legal_document(
    document: str, _: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    try:
        legal.validate_document(document)
    except legal.LegalError as exc:
        raise _legal_http(exc) from exc
    await legal.ensure_seeded(db)
    published = {
        loc: _doc_row(r) if (r := await legal.latest_published(db, document, loc)) else None
        for loc in LEGAL_LOCALES
    }
    drafts = {
        loc: _doc_row(r) if (r := await legal.draft(db, document, loc)) else None
        for loc in LEGAL_LOCALES
    }
    history = await legal.published_versions(db, document)
    versions: dict[str, dict[str, Any]] = {}
    for r in history:
        v = versions.setdefault(
            r.version,
            {
                "version": r.version,
                "published_at": _iso(r.published_at),
                "effective_at": _iso(r.effective_at),
                "material_change": r.material_change,
                "published_by": r.published_by,
                "summary": {},
                "bodies": {},
            },
        )
        v["summary"][r.locale] = r.summary_of_changes
        v["bodies"][r.locale] = r.body
    return {
        "document": document,
        "published": published,
        "drafts": drafts,
        "history": list(versions.values()),
        "company": await legal.company(db),
        "broadcastable": document in CONSENT_DOCUMENTS,
    }


class DraftBody(BaseModel):
    body: dict[str, Any]


@router.put("/legal/{document}/draft/{locale}")
async def save_draft(
    document: str,
    locale: str,
    payload: DraftBody,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        legal.validate_document(document)
        legal.validate_locale(locale)
        before = await legal.draft(db, document, locale)
        had = before is not None
        row = await legal.save_draft(db, document, locale, payload.body, admin.user.email)
    except legal.LegalError as exc:
        raise _legal_http(exc) from exc
    # The draft body itself is in legal_documents; the audit keeps who saved when.
    record(
        db,
        admin,
        "legal.draft_saved",
        "legal",
        f"{document}:{locale}",
        {"draft": had},
        {"draft": True, "sections": len(row.body["sections"])},
    )
    await db.commit()
    return _doc_row(row)


@router.delete("/legal/{document}/draft/{locale}", status_code=204)
async def discard_draft(
    document: str,
    locale: str,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        legal.validate_document(document)
        legal.validate_locale(locale)
    except legal.LegalError as exc:
        raise _legal_http(exc) from exc
    if await legal.discard_draft(db, document, locale):
        record(db, admin, "legal.draft_discarded", "legal", f"{document}:{locale}")
        await db.commit()


class PublishBody(BaseModel):
    summary: dict[Literal["de", "en"], str]
    material_change: bool = False
    effective_at: datetime | None = None
    #: Who is told about a material terms/privacy change; None = nobody.
    audience: Literal["all", "owners"] | None = "all"


@router.post("/legal/{document}/publish")
async def publish(
    document: str,
    payload: PublishBody,
    request: Request,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        legal.validate_document(document)
        before = await legal.latest_published(db, document)
        effective = payload.effective_at
        if effective is not None and effective.tzinfo is not None:
            effective = effective.astimezone(UTC).replace(tzinfo=None)
        version = await legal.publish(
            db,
            document,
            summary=dict(payload.summary),
            material_change=payload.material_change,
            effective_at=effective,
            actor_id=admin.user.id,
        )
    except legal.LegalError as exc:
        raise _legal_http(exc) from exc
    record(
        db,
        admin,
        "legal.publish",
        "legal",
        document,
        {"version": before.version if before else None},
        {
            "version": version,
            "material_change": payload.material_change,
            "effective_at": _iso(effective),
            "summary": dict(payload.summary),
            "audience": payload.audience,
        },
    )
    queued = None
    if payload.material_change and document in CONSENT_DOCUMENTS and payload.audience:
        try:
            queued = await broadcast.queue(
                db, document, version, payload.audience, admin.user.email
            )
        except broadcast.BroadcastError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        record(
            db,
            admin,
            "legal.broadcast_queued",
            "broadcast",
            queued.id,
            None,
            {
                "document": document,
                "version": version,
                "audience": payload.audience,
                "recipients": queued.total,
            },
        )
    await db.commit()
    if queued is not None and queued.status != "done":
        broadcast.start(request.app.state, queued.id)
    return {
        "document": document,
        "version": version,
        "broadcast": _broadcast_row(queued) if queued else None,
    }


@router.get("/company")
async def get_company(_: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return {
        "stored": await legal.load_company(db),
        "defaults": legal.company_defaults(),
        "keys": list(legal.COMPANY_KEYS),
    }


class CompanyBody(BaseModel):
    data: dict[str, str]


@router.put("/company")
async def put_company(
    payload: CompanyBody, admin: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    before = await legal.load_company(db)
    try:
        after = await legal.save_company(db, payload.data, admin.user.email)
    except legal.LegalError as exc:
        raise _legal_http(exc) from exc
    record(db, admin, "company.update", "company", "default", before, after)
    await db.commit()
    return {"stored": after}


# --- broadcasts ------------------------------------------------------------------------


def _broadcast_row(b: LegalBroadcast, counts: dict[str, int] | None = None) -> dict[str, Any]:
    return {
        "id": b.id,
        "document": b.document,
        "version": b.version,
        "audience": b.audience,
        "status": b.status,
        "total": b.total,
        "created_by": b.created_by,
        "created_at": _iso(b.created_at),
        "started_at": _iso(b.started_at),
        "finished_at": _iso(b.finished_at),
        "counts": counts,
    }


@router.get("/broadcasts")
async def list_broadcasts(_: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.scalars(select(LegalBroadcast).order_by(LegalBroadcast.created_at.desc()))
    ).all()
    return {"rows": [_broadcast_row(b, await broadcast.progress(db, b.id)) for b in rows]}


async def _get_broadcast(db: AsyncSession, broadcast_id: str) -> LegalBroadcast:
    b = await db.get(LegalBroadcast, broadcast_id)
    if b is None:
        raise HTTPException(status_code=404, detail="Broadcast not found")
    return b


@router.get("/broadcasts/{broadcast_id}")
async def broadcast_detail(
    broadcast_id: str, _: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    b = await _get_broadcast(db, broadcast_id)
    recipients = (
        await db.scalars(
            select(LegalBroadcastRecipient)
            .where(LegalBroadcastRecipient.broadcast_id == b.id)
            .order_by(LegalBroadcastRecipient.id)
            .limit(LIST_LIMIT)
        )
    ).all()
    return {
        **_broadcast_row(b, await broadcast.progress(db, b.id)),
        "recipients": [
            {
                "id": r.id,
                "user_id": r.user_id,
                "email": r.email,
                "locale": r.locale,
                "status": r.status,
                "attempts": r.attempts,
                "error": r.error,
                "sent_at": _iso(r.sent_at),
            }
            for r in recipients
        ],
    }


@router.post("/broadcasts/{broadcast_id}/{action}")
async def broadcast_action(
    broadcast_id: str,
    action: Literal["retry", "pause", "resume"],
    request: Request,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    b = await _get_broadcast(db, broadcast_id)
    before = {"status": b.status}
    if action == "retry":
        n = await broadcast.retry_failed(db, b.id)
        after: dict[str, Any] = {"status": b.status, "reset": n}
    elif action == "pause":
        if b.status in ("queued", "running"):
            b.status = "paused"
        after = {"status": b.status}
    else:
        if b.status == "paused":
            b.status = "queued"
        after = {"status": b.status}
    record(db, admin, f"broadcast.{action}", "broadcast", b.id, before, after)
    await db.commit()
    if b.status == "queued":
        broadcast.start(request.app.state, b.id)
    return _broadcast_row(b, await broadcast.progress(db, b.id))


# --- public legal ----------------------------------------------------------------------


def _cached_json(request: Request, payload: dict[str, Any], max_age: int = 300) -> Response:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    etag = '"' + hashlib.sha256(raw.encode()).hexdigest()[:32] + '"'
    headers = {
        "Cache-Control": f"public, max-age={max_age}, stale-while-revalidate=86400",
        "ETag": etag,
        "Vary": "Origin",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(raw, media_type="application/json", headers=headers)


@public_router.get("/public/legal/{document}")
async def public_legal(
    document: str,
    request: Request,
    locale: str = Query("de"),
    db: AsyncSession = Depends(get_db),
):
    try:
        legal.validate_document(document)
        legal.validate_locale(locale)
        payload = await legal.public_document(db, document, locale)
    except legal.LegalError as exc:
        raise _legal_http(exc) from exc
    return _cached_json(request, payload)


@public_router.get("/public/company")
async def public_company(request: Request, db: AsyncSession = Depends(get_db)):
    return _cached_json(request, {"company": await legal.company(db)})


# --- re-acceptance ---------------------------------------------------------------------


def _signed_in(actor: Actor) -> User:
    if actor.user is None:
        raise HTTPException(status_code=403, detail="Consents belong to users, not tokens")
    return actor.user


@consent_router.get("/pending")
async def pending(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)):
    user = _signed_in(actor)
    out = []
    for document in await legal.needs_reaccept(db, user):
        material = await legal.latest_material(db, document)
        current = await legal.latest_published(db, document)
        rows = (
            await db.scalars(
                select(legal.LegalDocument).where(
                    legal.LegalDocument.document == document,
                    legal.LegalDocument.version == current.version,
                    legal.LegalDocument.status == "published",
                )
            )
        ).all()
        out.append(
            {
                "document": document,
                "version": current.version,
                "material_version": material.version,
                "effective_at": _iso(current.effective_at),
                "summary": {r.locale: r.summary_of_changes for r in rows},
                "title": {r.locale: (r.body or {}).get("title") for r in rows},
            }
        )
    return {"pending": out}


class AcceptBody(BaseModel):
    document: Literal["terms", "privacy"]
    version: str = Field(min_length=1, max_length=40)


@consent_router.post("/accept")
async def accept(
    body: AcceptBody,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _signed_in(actor)
    try:
        row = await legal.record_consent(
            db,
            user,
            body.document,
            body.version,
            source="reaccept",
            ip=client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except legal.LegalError as exc:
        raise _legal_http(exc) from exc
    await db.commit()
    return {
        "document": row.document,
        "version": row.version,
        "accepted_at": _iso(row.accepted_at),
        "pending": await legal.needs_reaccept(db, user),
    }
