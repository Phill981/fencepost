"""Dashboard-compat Settings API: team, invites, management tokens, org, sites, audit.

Part of the flat /api/v1 the SvelteKit dashboard calls (see api/dashboard.py):
same site/org resolution (``dash_ctx``: ``?site=`` or the caller's first site;
FENCEPOST_OPEN_DASHBOARD=1 → the lab's first site with owner rights, no auth),
camelCase shapes mirrored by apps/dashboard/src/lib/api/team.ts. The dashboard
talks to this layer rather than to the session API (api/orgs.py) because it
does not know org ids and must also work in open lab mode; the rules
themselves live in services/team.py, which both layers call.

Roles: reads are open to every member except tokens and the audit log
(admin+); writes need admin+, owner-related changes and site deletion need
owner. ``GET /org/me`` tells the dashboard the caller's role so it can disable
controls with an explanation — the checks here stay the authority.

Accepting an invite (``/invites/{token}…``) is not org-scoped: the token names
the org, and accepting needs a signed-in user whose email matches the invite.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import EVENT_RETENTION_DAYS, DashCtx, _clickhouses, dash_ctx
from fencepost_control.api.deps import ROLE_RANK, get_actor, get_db, org_role
from fencepost_control.db import utcnow
from fencepost_control.emails.messages import member_invite_email, org_mfa_required_email
from fencepost_control.models import (
    AuditLog,
    Membership,
    MgmtToken,
    Org,
    OrgInvite,
    Site,
    User,
)
from fencepost_control.services import accounts, dataops, org_mfa, team
from fencepost_control.services import demo_dashboard as demo
from fencepost_control.services import locale as loc
from fencepost_control.services.ratelimit import client_ip
from fencepost_control.services.regions import site_region
from fencepost_control.services.security import audit

router = APIRouter(tags=["dashboard-settings"])

Role = Literal["owner", "admin", "member"]

@dataclass
class DashActor:
    role: str
    user: User | None
    label: str
    open: bool


def _need_org(ctx: DashCtx) -> Org:
    if ctx.org is None:
        raise HTTPException(status_code=404, detail="No organization for this account")
    return ctx.org


async def dash_actor(
    request: Request, ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)
) -> DashActor:
    if request.app.state.settings.open_dashboard:
        return DashActor(role="owner", user=None, label="open-dashboard", open=True)
    org = _need_org(ctx)
    actor = await get_actor(request, db)
    role = await org_role(db, actor, org.id)
    return DashActor(role=role, user=actor.user, label=actor.label, open=False)


def _require(actor: DashActor, minimum: str, what: str) -> None:
    if ROLE_RANK[actor.role] < ROLE_RANK[minimum]:
        who = "owners" if minimum == "owner" else "admins and owners"
        raise HTTPException(status_code=403, detail=f"Only {who} can {what}.")


def _team_error(exc: team.TeamError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def _day(dt: datetime | None) -> str | None:
    return dt.date().isoformat() if dt else None


# --------------------------------------------------------------------------
# Me
# --------------------------------------------------------------------------

@router.get("/org/me")
async def org_me(ctx: DashCtx = Depends(dash_ctx), actor: DashActor = Depends(dash_actor)):
    return {
        "userId": actor.user.id if actor.user else None,
        "email": actor.user.email if actor.user else None,
        "role": actor.role,
        "open": actor.open,
        "orgId": ctx.org.id if ctx.org else None,
        "orgName": ctx.org.name if ctx.org else "Demo Org",
    }


# --------------------------------------------------------------------------
# Members
# --------------------------------------------------------------------------

def _display_name(email: str) -> str:
    return email.split("@", 1)[0].replace(".", " ").title()


def _member_out(membership: Membership, user: User, actor: DashActor) -> dict:
    return {
        "id": user.id,
        "name": _display_name(user.email),
        "email": user.email,
        "role": membership.role,
        "you": actor.user is not None and actor.user.id == user.id,
        "mfaEnabled": user.totp_enabled_at is not None,
    }


async def _members(db: AsyncSession, org_id: str, actor: DashActor) -> list[dict]:
    rows = (
        await db.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.org_id == org_id)
            .order_by(User.email)
        )
    ).all()
    rank = {"owner": 0, "admin": 1, "member": 2}
    out = [_member_out(m, u, actor) for m, u in rows]
    return sorted(out, key=lambda m: (rank.get(m["role"], 3), m["email"]))


@router.get("/org/members")
async def org_members(
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    if ctx.org is None:
        return demo.members()
    return await _members(db, ctx.org.id, actor)


class RoleIn(BaseModel):
    role: Role


@router.patch("/org/members/{user_id}")
async def change_member_role(
    user_id: str,
    body: RoleIn,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    org = _need_org(ctx)
    before = await db.get(Membership, (user_id, org.id))
    old_role = before.role if before else None
    try:
        membership = await team.change_role(db, org.id, actor.role, user_id, body.role)
    except team.TeamError as exc:
        raise _team_error(exc) from exc
    if old_role != body.role:
        audit(db, org.id, actor.label, "member.role_changed", user_id,
              {"from": old_role, "to": body.role, "via": "dashboard"})
    await db.commit()
    user = await db.get(User, user_id)
    return _member_out(membership, user, actor)


@router.delete("/org/members/{user_id}", status_code=204)
async def remove_member(
    user_id: str,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    org = _need_org(ctx)
    user = await db.get(User, user_id)
    try:
        await team.remove_member(db, org.id, actor.role, user_id)
    except team.TeamError as exc:
        raise _team_error(exc) from exc
    audit(db, org.id, actor.label, "member.removed", user.email if user else user_id,
          {"via": "dashboard"})
    await db.commit()
    return Response(status_code=204)


# --------------------------------------------------------------------------
# Invites
# --------------------------------------------------------------------------

def _invite_out(invite: OrgInvite) -> dict:
    return {
        "id": invite.id,
        "email": invite.email,
        "role": invite.role,
        "invitedBy": invite.invited_by,
        "createdAt": _iso(invite.created_at),
        "sentAt": _iso(invite.sent_at),
        "expiresAt": _iso(invite.expires_at),
        "status": team.invite_state(invite),
    }


async def _send_invite_email(
    request: Request,
    db: AsyncSession,
    org: Org,
    issued: team.IssuedInvite,
    inviter: str,
    locale: str | None = None,
) -> None:
    settings = request.app.state.settings
    link = f"{settings.dashboard_url.rstrip('/')}/invite/{issued.token}"
    language = await loc.for_email(
        db,
        issued.invite.email,
        locale,
        loc.from_accept_language(request.headers.get("accept-language")),
    )
    mail = member_invite_email(
        settings,
        issued.invite.email,
        org.name,
        inviter,
        issued.invite.role,
        accept_url=link,
        locale=language,
    )
    await request.app.state.emailer.send(
        issued.invite.email, mail.subject, mail.text, html=mail.html
    )


@router.get("/org/invites")
async def list_invites(
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    _require(actor, "admin", "see invites")
    if ctx.org is None:
        return []
    org = ctx.org
    rows = (
        await db.scalars(
            select(OrgInvite)
            .where(
                OrgInvite.org_id == org.id,
                OrgInvite.accepted_at.is_(None),
                OrgInvite.revoked_at.is_(None),
            )
            .order_by(OrgInvite.created_at.desc(), OrgInvite.id)
        )
    ).all()
    return [_invite_out(i) for i in rows]


class InviteIn(BaseModel):
    email: str = Field(max_length=320)
    role: Role = "member"
    # The inviter's language, for an invitee without an account.
    locale: str | None = Field(default=None, max_length=16)


class ResendIn(BaseModel):
    locale: str | None = Field(default=None, max_length=16)


@router.post("/org/invites", status_code=201)
async def create_invite(
    body: InviteIn,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    org = _need_org(ctx)
    email = body.email.strip().lower()
    if not team.valid_email(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    try:
        issued = await team.create_invite(db, org.id, actor.role, actor.label, email, body.role)
    except team.TeamError as exc:
        raise _team_error(exc) from exc
    audit(db, org.id, actor.label, "member.invited", email,
          {"role": body.role, "invite": issued.invite.id, "via": "dashboard"})
    await _send_invite_email(request, db, org, issued, actor.label, body.locale)
    await db.commit()
    return _invite_out(issued.invite)


@router.post("/org/invites/{invite_id}/resend")
async def resend_invite(
    invite_id: str,
    request: Request,
    body: ResendIn | None = Body(default=None),  # noqa: B008
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    org = _need_org(ctx)
    try:
        issued = await team.resend_invite(db, org.id, actor.role, invite_id)
    except team.TeamError as exc:
        raise _team_error(exc) from exc
    audit(db, org.id, actor.label, "member.invite_resent", issued.invite.email,
          {"invite": invite_id, "via": "dashboard"})
    await _send_invite_email(
        request, db, org, issued, actor.label, body.locale if body else None
    )
    await db.commit()
    return _invite_out(issued.invite)


@router.delete("/org/invites/{invite_id}", status_code=204)
async def revoke_invite(
    invite_id: str,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    org = _need_org(ctx)
    try:
        invite = await team.revoke_invite(db, org.id, actor.role, invite_id)
    except team.TeamError as exc:
        raise _team_error(exc) from exc
    audit(db, org.id, actor.label, "member.invite_revoked", invite.email,
          {"invite": invite_id, "via": "dashboard"})
    await db.commit()
    return Response(status_code=204)


@router.get("/invites/{token}")
async def invite_preview(token: str, db: AsyncSession = Depends(get_db)):
    """What the accept page shows. The token is the secret; unknown → 404."""
    invite = await team.invite_by_token(db, token)
    if invite is None:
        raise HTTPException(status_code=404, detail="This invite link is not valid.")
    org = await db.get(Org, invite.org_id)
    return {
        "orgName": org.name if org else "",
        "email": invite.email,
        "role": invite.role,
        "invitedBy": invite.invited_by,
        "expiresAt": _iso(invite.expires_at),
        "status": team.invite_state(invite),
    }


@router.post("/invites/{token}/accept")
async def invite_accept(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    actor = await get_actor(request, db)
    if actor.user is None:
        raise HTTPException(
            status_code=403, detail="Invites are accepted by a signed-in user, not a token."
        )
    try:
        invite = await team.accept_invite(db, token, actor.user)
    except team.TeamError as exc:
        raise _team_error(exc) from exc
    # A sign-in link created this account for the invite: the terms are
    # accepted here (sign-up's company step never runs for an invitee).
    # Raising before the commit below leaves the invite unaccepted.
    if not await accounts.has_consent(db, actor.user.id):
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not (isinstance(body, dict) and body.get("accept_terms") is True):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "terms_required",
                    "field": "accept_terms",
                    "message": "Accept the terms and privacy policy",
                },
            )
        await accounts.record_consents(
            db,
            actor.user,
            "signup",
            accounts.consent_meta(client_ip(request), request.headers.get("user-agent")),
        )
    org = await db.get(Org, invite.org_id)
    audit(db, invite.org_id, actor.label, "member.joined", actor.user.email,
          {"role": invite.role, "invite": invite.id})
    await db.commit()
    return {"orgId": invite.org_id, "orgName": org.name if org else "", "role": invite.role}


# --------------------------------------------------------------------------
# Management tokens
# --------------------------------------------------------------------------

def _token_out(t: MgmtToken) -> dict:
    return {
        "id": t.id,
        "label": t.name,
        "prefix": f"{t.prefix}…",
        "createdAt": _day(t.created_at),
        "lastUsed": _day(t.last_used_at),
        "expiresAt": _day(t.expires_at),
    }


@router.get("/org/tokens")
async def org_tokens(
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    _require(actor, "admin", "see management tokens")
    if ctx.org is None:
        return demo.api_tokens()
    org = ctx.org
    rows = (
        await db.scalars(
            select(MgmtToken)
            .where(MgmtToken.org_id == org.id)
            .order_by(MgmtToken.created_at, MgmtToken.id)
        )
    ).all()
    return [_token_out(t) for t in rows]


class TokenIn(BaseModel):
    label: str = Field(max_length=200)
    expiresInDays: int | None = None


@router.post("/org/tokens", status_code=201)
async def create_token(
    body: TokenIn,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    org = _need_org(ctx)
    _require(actor, "admin", "create management tokens")
    try:
        # Omitted → the default lifetime; an explicit null → never.
        if "expiresInDays" in body.model_fields_set:
            expires_at = team.expiry_from_days(body.expiresInDays)
        else:
            days = request.app.state.settings.mgmt_token_default_days
            expires_at = utcnow() + timedelta(days=days)
        token, secret = await team.create_token(db, org.id, body.label, expires_at)
    except team.TeamError as exc:
        raise _team_error(exc) from exc
    audit(db, org.id, actor.label, "mgmt_token.created", token.name,
          {"token": token.id, "expires_at": _iso(token.expires_at), "via": "dashboard"})
    await db.commit()
    return {"token": _token_out(token), "secret": secret}  # the secret is shown exactly once


@router.delete("/org/tokens/{token_id}", status_code=204)
async def revoke_token(
    token_id: str,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    org = _need_org(ctx)
    _require(actor, "admin", "revoke management tokens")
    token = await db.get(MgmtToken, token_id)
    if token is None or token.org_id != org.id:
        raise HTTPException(status_code=404, detail="Token not found")
    audit(db, org.id, actor.label, "mgmt_token.deleted", token.name,
          {"token": token.id, "via": "dashboard"})
    await db.delete(token)
    await db.commit()
    return Response(status_code=204)


# --------------------------------------------------------------------------
# Org settings
# --------------------------------------------------------------------------

def _settings_out(org: Org) -> dict:
    return {
        "orgName": org.name,
        "dataRegion": "eu-central" if org.region == "eu" else "us-east",
        "retentionDays": EVENT_RETENTION_DAYS,
        "mfaRequired": org.mfa_required_at is not None,
        "mfaGraceDays": org.mfa_grace_days or 0,
        "mfaRequiredAt": _iso(org.mfa_required_at),
        "mfaDeadline": _iso(org_mfa.deadline(org)),
    }


@router.get("/org/settings")
async def org_settings(ctx: DashCtx = Depends(dash_ctx)):
    if ctx.org is None:
        return demo.org_settings()
    return _settings_out(ctx.org)


class OrgSettingsIn(BaseModel):
    orgName: str = Field(max_length=200)


@router.patch("/org/settings")
async def update_org_settings(
    body: OrgSettingsIn,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    org = _need_org(ctx)
    _require(actor, "admin", "rename the organization")
    name = " ".join(body.orgName.split())
    if not name:
        raise HTTPException(status_code=422, detail="The organization needs a name.")
    if name != org.name:
        audit(db, org.id, actor.label, "org.updated", org.id,
              {"name": {"from": org.name, "to": name}, "via": "dashboard"})
        org.name = name
        await db.commit()
    return _settings_out(org)


class MfaRequirementIn(BaseModel):
    required: bool
    graceDays: Literal[0, 7, 14] = 0


async def _send_mfa_required_emails(
    request: Request, db: AsyncSession, org: Org, owner: User
) -> int:
    """Tell every member still without TOTP; returns how many were told."""
    settings = request.app.state.settings
    rows = (
        await db.scalars(
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.org_id == org.id,
                User.totp_enabled_at.is_(None),
                User.id != owner.id,
            )
            .order_by(User.email)
        )
    ).all()
    due = org_mfa.deadline(org)
    grace = org.mfa_grace_days or 0
    for user in rows:
        language = loc.pick(user.locale)
        mail = org_mfa_required_email(
            settings, user.email, org.name, owner.email, due if grace else None, language
        )
        await request.app.state.emailer.send(user.email, mail.subject, mail.text, html=mail.html)
    return len(rows)


@router.put("/org/mfa-requirement")
async def set_mfa_requirement(
    body: MfaRequirementIn,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    """Owner-only: require two-factor for every member (services/org_mfa.py)."""
    org = _need_org(ctx)
    _require(actor, "owner", "require two-factor authentication")
    if actor.user is None:
        raise HTTPException(
            status_code=403, detail="Only a signed-in owner can change this setting."
        )
    if body.required and actor.user.totp_enabled_at is None:
        raise HTTPException(
            status_code=409,
            detail="Turn on two-factor authentication for your own account first.",
        )
    was = {"required": org.mfa_required_at is not None, "grace_days": org.mfa_grace_days or 0}
    if body.required:
        newly = org.mfa_required_at is None
        if newly or body.graceDays != (org.mfa_grace_days or 0):
            org.mfa_required_at = utcnow()
            org.mfa_grace_days = body.graceDays
            audit(db, org.id, actor.label, "org.mfa_required", org.id,
                  {"from": was, "grace_days": body.graceDays,
                   "deadline": _iso(org_mfa.deadline(org))})
            await db.commit()
            if newly:
                notified = await _send_mfa_required_emails(request, db, org, actor.user)
                audit(db, org.id, actor.label, "org.mfa_required_notified", org.id,
                      {"members": notified})
                await db.commit()
    elif org.mfa_required_at is not None:
        org.mfa_required_at = None
        org.mfa_grace_days = 0
        audit(db, org.id, actor.label, "org.mfa_not_required", org.id, {"from": was})
        await db.commit()
    return _settings_out(org)


# --------------------------------------------------------------------------
# Sites
# --------------------------------------------------------------------------

def _site_out(site: Site) -> dict:
    return {
        "id": site.id,
        "name": site.name,
        "domain": (site.domains or [""])[0],
        "domains": list(site.domains or []),
        "status": site.status,
        "dataRegion": site_region(site),
        "createdAt": _iso(site.created_at),
    }


async def _org_site(db: AsyncSession, org: Org, site_id: str) -> Site:
    site = await db.get(Site, site_id)
    if site is None or site.org_id != org.id:
        raise HTTPException(status_code=404, detail="Site not found")
    return site


@router.get("/org/sites")
async def org_sites(ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)):
    if ctx.org is None:
        return []
    org = ctx.org
    rows = (
        await db.scalars(
            select(Site).where(Site.org_id == org.id).order_by(Site.created_at, Site.id)
        )
    ).all()
    return [_site_out(s) for s in rows]


class SiteRenameIn(BaseModel):
    name: str = Field(max_length=200)


@router.patch("/org/sites/{site_id}")
async def rename_site(
    site_id: str,
    body: SiteRenameIn,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    org = _need_org(ctx)
    _require(actor, "admin", "rename sites")
    site = await _org_site(db, org, site_id)
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(status_code=422, detail="The site needs a name.")
    if name != site.name:
        audit(db, org.id, actor.label, "site.updated", site.id,
              {"name": {"from": site.name, "to": name}, "via": "dashboard"})
        site.name = name
        await db.commit()
    return _site_out(site)


class SiteDeleteIn(BaseModel):
    confirm: str = ""


@router.delete("/org/sites/{site_id}", status_code=204)
async def delete_site(
    site_id: str,
    request: Request,
    body: Annotated[SiteDeleteIn | None, Body()] = None,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    org = _need_org(ctx)
    _require(actor, "owner", "delete sites")
    site = await _org_site(db, org, site_id)
    if (body.confirm if body else "").strip() != site.name:
        raise HTTPException(
            status_code=422, detail=f'Type the site name "{site.name}" to confirm.'
        )
    audit(db, org.id, actor.label, "site.deleted", site.id, {"name": site.name, "via": "dashboard"})
    # Postgres rows and the site's analytics in its own region (services/dataops).
    try:
        await dataops.purge_site(db, _clickhouses(request), site, actor.label)
    except dataops.DataOpsError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    return Response(status_code=204)


# --------------------------------------------------------------------------
# Audit log
# --------------------------------------------------------------------------

@router.get("/org/audit")
async def org_audit(
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    _require(actor, "admin", "read the audit log")
    if ctx.org is None:
        return {"rows": [], "total": 0, "limit": limit, "offset": offset}
    org = ctx.org
    total = await db.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.org_id == org.id)
    )
    rows = (
        await db.scalars(
            select(AuditLog)
            .where(AuditLog.org_id == org.id)
            .order_by(AuditLog.at.desc(), AuditLog.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return {
        "rows": [
            {
                "id": r.id,
                "at": _iso(r.at),
                "actor": r.actor,
                "action": r.action,
                "target": r.target,
                "diff": r.diff_json or {},
            }
            for r in rows
        ],
        "total": int(total or 0),
        "limit": limit,
        "offset": offset,
    }
