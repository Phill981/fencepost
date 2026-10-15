"""Org CRUD, members (invite by email), management tokens, audit log."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db, require_org
from fencepost_control.db import utcnow
from fencepost_control.models import AuditLog, Membership, MgmtToken, Org, User
from fencepost_control.schemas import (
    MemberInvite,
    MemberOut,
    MgmtTokenCreate,
    MgmtTokenOut,
    OrgCreate,
    OrgOut,
    OrgUpdate,
)
from fencepost_control.services import regions as rg
from fencepost_control.services.security import audit, new_mgmt_token_secret, sha256_hex

router = APIRouter(prefix="/orgs", tags=["orgs"])


@router.get("", response_model=list[OrgOut])
async def list_orgs(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)):
    if actor.mgmt_org_id:
        org = await db.get(Org, actor.mgmt_org_id)
        return [org] if org else []
    q = (
        select(Org)
        .join(Membership, Membership.org_id == Org.id)
        .where(Membership.user_id == actor.user.id)
    )
    return list((await db.scalars(q)).all())


@router.post("", response_model=OrgOut, status_code=201)
async def create_org(
    body: OrgCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    if actor.user is None:
        raise HTTPException(status_code=403, detail="Management tokens cannot create orgs")
    if not rg.is_known(body.region):
        raise HTTPException(status_code=422, detail=f"Unknown data region '{body.region}'")
    org = Org(name=body.name, region=rg.normalize_region(body.region))
    db.add(org)
    await db.flush()
    db.add(Membership(user_id=actor.user.id, org_id=org.id, role="owner"))
    audit(db, org.id, actor.label, "org.created", org.id, {"name": body.name})
    await db.commit()
    return org


@router.get("/{org_id}", response_model=OrgOut)
async def get_org(
    org_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await require_org(db, actor, org_id)
    return await db.get(Org, org_id)


@router.patch("/{org_id}", response_model=OrgOut)
async def update_org(
    org_id: str,
    body: OrgUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="admin")
    org = await db.get(Org, org_id)
    changes = body.model_dump(exclude_none=True)
    if "region" in changes:  # the default for NEW sites only; existing sites keep theirs
        if not rg.is_known(changes["region"]):
            raise HTTPException(
                status_code=422, detail=f"Unknown data region '{changes['region']}'"
            )
        changes["region"] = rg.normalize_region(changes["region"])
    for k, v in changes.items():
        setattr(org, k, v)
    audit(db, org_id, actor.label, "org.updated", org_id, changes)
    await db.commit()
    return org


# --- members ---


@router.get("/{org_id}/members", response_model=list[MemberOut])
async def list_members(
    org_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await require_org(db, actor, org_id)
    rows = (
        await db.execute(
            select(Membership, User.email)
            .join(User, User.id == Membership.user_id)
            .where(Membership.org_id == org_id)
        )
    ).all()
    return [MemberOut(user_id=m.user_id, email=email, role=m.role) for m, email in rows]


@router.post("/{org_id}/members", response_model=MemberOut, status_code=201)
async def invite_member(
    org_id: str,
    body: MemberInvite,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="admin")
    email = body.email.lower()
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email)
        db.add(user)
        await db.flush()
    existing = await db.get(Membership, (user.id, org_id))
    if existing:
        raise HTTPException(status_code=409, detail="Already a member")
    db.add(Membership(user_id=user.id, org_id=org_id, role=body.role))
    audit(db, org_id, actor.label, "member.invited", email, {"role": body.role})
    org = await db.get(Org, org_id)
    settings = request.app.state.settings
    await request.app.state.emailer.send(
        email,
        f"You've been invited to {org.name} on Fencepost",
        f"Sign in with this email at {settings.dashboard_url} to join {org.name}.",
    )
    await db.commit()
    return MemberOut(user_id=user.id, email=email, role=body.role)


@router.delete("/{org_id}/members/{user_id}", status_code=204)
async def remove_member(
    org_id: str,
    user_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="admin")
    membership = await db.get(Membership, (user_id, org_id))
    if membership is None:
        raise HTTPException(status_code=404, detail="Member not found")
    if membership.role == "owner":
        raise HTTPException(status_code=403, detail="Cannot remove an owner")
    await db.delete(membership)
    audit(db, org_id, actor.label, "member.removed", user_id)
    await db.commit()


# --- management tokens ---


@router.get("/{org_id}/tokens", response_model=list[MgmtTokenOut])
async def list_mgmt_tokens(
    org_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await require_org(db, actor, org_id, min_role="admin")
    return list(
        (await db.scalars(select(MgmtToken).where(MgmtToken.org_id == org_id))).all()
    )


@router.post("/{org_id}/tokens", status_code=201)
async def create_mgmt_token(
    org_id: str,
    body: MgmtTokenCreate,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="admin")
    expires_at = _token_expiry(body, request.app.state.settings.mgmt_token_default_days)
    secret = new_mgmt_token_secret()
    token = MgmtToken(
        org_id=org_id,
        name=body.name,
        prefix=secret[:12],
        hash=sha256_hex(secret),
        expires_at=expires_at,
    )
    db.add(token)
    audit(
        db, org_id, actor.label, "mgmt_token.created", body.name,
        {"expires_at": expires_at.isoformat() if expires_at else "never"},
    )
    await db.commit()
    return {
        "id": token.id,
        "name": token.name,
        "prefix": token.prefix,
        "expires_at": expires_at,
        "secret": secret,  # shown exactly once
    }


def _token_expiry(body: MgmtTokenCreate, default_days: int) -> datetime | None:
    """None = never (explicit only); otherwise a naive-UTC future datetime."""
    if body.expires_at is not None and body.expires_in_days is not None:
        raise HTTPException(status_code=422, detail="Give expires_at or expires_in_days, not both")
    if body.expires_at == "never":
        return None
    now = utcnow()
    if body.expires_in_days is not None:
        return now + timedelta(days=body.expires_in_days)
    if body.expires_at is None:
        return now + timedelta(days=default_days)
    at = body.expires_at
    if at.tzinfo is not None:
        at = at.astimezone(UTC).replace(tzinfo=None)
    if at <= now:
        raise HTTPException(status_code=422, detail="expires_at must be in the future")
    return at


@router.delete("/{org_id}/tokens/{token_id}", status_code=204)
async def delete_mgmt_token(
    org_id: str,
    token_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="admin")
    await db.execute(
        delete(MgmtToken).where(MgmtToken.id == token_id, MgmtToken.org_id == org_id)
    )
    audit(db, org_id, actor.label, "mgmt_token.deleted", token_id)
    await db.commit()


# --- audit log ---


@router.get("/{org_id}/audit")
async def list_audit(
    org_id: str,
    limit: int = 100,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="admin")
    rows = (
        await db.scalars(
            select(AuditLog)
            .where(AuditLog.org_id == org_id)
            .order_by(AuditLog.at.desc())
            .limit(min(limit, 500))
        )
    ).all()
    return [
        {
            "id": r.id,
            "actor": r.actor,
            "action": r.action,
            "target": r.target,
            "diff": r.diff_json,
            "at": r.at,
        }
        for r in rows
    ]
