"""Org team rules: invites, role changes, removals, management tokens, site deletion.

The one place these rules live — the session API (api/orgs.py, api/sites.py)
and the dashboard-compat API (api/dashboard_org.py) both call in here, so the
server enforces the same thing whichever door a request comes through.

Role rules (``ROLE_RANK``: member < admin < owner):

- inviting, changing roles and removing members needs admin or owner;
- only an owner may grant the owner role, or change / remove an owner;
- an org always keeps at least one owner: the last owner can be neither
  demoted nor removed (also not by themselves);
- mgmt-token callers act as admin (api/deps.py), so they can never touch owners.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import ROLE_RANK
from fencepost_control.db import Base, utcnow
from fencepost_control.models import ROLES, Membership, MgmtToken, OrgInvite, Site, User
from fencepost_control.services.security import new_mgmt_token_secret, random_chars, sha256_hex

INVITE_TTL = timedelta(days=7)
TOKEN_EXPIRY_DAYS = (30, 90, 365)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def valid_email(email: str) -> bool:
    return len(email) <= 320 and bool(_EMAIL.match(email))


class TeamError(Exception):
    """A refused team change; ``status`` is the HTTP status to answer with."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status


def _need(role: str, minimum: str, what: str) -> None:
    if ROLE_RANK[role] < ROLE_RANK[minimum]:
        raise TeamError(403, f"Only {'owners' if minimum == 'owner' else 'admins and owners'} "
                             f"can {what}.")


def _check_role(role: str) -> str:
    if role not in ROLES:
        raise TeamError(422, f"Unknown role '{role}' (use one of {', '.join(ROLES)}).")
    return role


async def owner_count(db: AsyncSession, org_id: str) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.org_id == org_id, Membership.role == "owner")
        )
        or 0
    )


# --------------------------------------------------------------------------
# Members
# --------------------------------------------------------------------------

async def change_role(
    db: AsyncSession, org_id: str, actor_role: str, user_id: str, new_role: str
) -> Membership:
    _check_role(new_role)
    _need(actor_role, "admin", "change roles")
    membership = await db.get(Membership, (user_id, org_id))
    if membership is None:
        raise TeamError(404, "Member not found")
    if membership.role == new_role:
        return membership
    if "owner" in (membership.role, new_role):
        _need(actor_role, "owner", "grant or change the owner role")
    if membership.role == "owner" and await owner_count(db, org_id) <= 1:
        raise TeamError(409, "This is the organization's only owner. Make someone else an "
                             "owner first.")
    membership.role = new_role
    return membership


async def remove_member(db: AsyncSession, org_id: str, actor_role: str, user_id: str) -> None:
    _need(actor_role, "admin", "remove members")
    membership = await db.get(Membership, (user_id, org_id))
    if membership is None:
        raise TeamError(404, "Member not found")
    if membership.role == "owner":
        _need(actor_role, "owner", "remove an owner")
        if await owner_count(db, org_id) <= 1:
            raise TeamError(409, "This is the organization's only owner and cannot be "
                                 "removed. Make someone else an owner first.")
    await db.delete(membership)


# --------------------------------------------------------------------------
# Invites
# --------------------------------------------------------------------------

@dataclass
class IssuedInvite:
    invite: OrgInvite
    token: str  # the link secret: only ever in the (console) email, never stored


def invite_state(invite: OrgInvite, now: datetime | None = None) -> str:
    now = now or utcnow()
    if invite.revoked_at is not None:
        return "revoked"
    if invite.accepted_at is not None:
        return "accepted"
    if invite.expires_at <= now:
        return "expired"
    return "pending"


def _new_token() -> str:
    return f"fpi_{random_chars(40)}"


async def create_invite(
    db: AsyncSession, org_id: str, actor_role: str, actor_label: str, email: str, role: str
) -> IssuedInvite:
    _check_role(role)
    _need(actor_role, "admin", "invite members")
    if role == "owner":
        _need(actor_role, "owner", "invite an owner")
    email = email.strip().lower()
    member = await db.scalar(
        select(Membership)
        .join(User, User.id == Membership.user_id)
        .where(Membership.org_id == org_id, User.email == email)
    )
    if member is not None:
        raise TeamError(409, f"{email} is already a member.")
    now = utcnow()
    open_invites = (
        await db.scalars(
            select(OrgInvite).where(
                OrgInvite.org_id == org_id,
                OrgInvite.email == email,
                OrgInvite.revoked_at.is_(None),
                OrgInvite.accepted_at.is_(None),
            )
        )
    ).all()
    if any(invite_state(i, now) == "pending" for i in open_invites):
        raise TeamError(409, f"{email} already has a pending invite. Resend it instead.")
    token = _new_token()
    invite = OrgInvite(
        org_id=org_id,
        email=email,
        role=role,
        token_hash=sha256_hex(token),
        invited_by=actor_label,
        created_at=now,
        sent_at=now,
        expires_at=now + INVITE_TTL,
    )
    db.add(invite)
    await db.flush()
    return IssuedInvite(invite, token)


async def _org_invite(db: AsyncSession, org_id: str, invite_id: str) -> OrgInvite:
    invite = await db.get(OrgInvite, invite_id)
    if invite is None or invite.org_id != org_id:
        raise TeamError(404, "Invite not found")
    return invite


async def resend_invite(
    db: AsyncSession, org_id: str, actor_role: str, invite_id: str
) -> IssuedInvite:
    _need(actor_role, "admin", "resend invites")
    invite = await _org_invite(db, org_id, invite_id)
    if invite.role == "owner":
        _need(actor_role, "owner", "resend an owner invite")
    if invite_state(invite) in ("revoked", "accepted"):
        raise TeamError(409, f"This invite was {invite_state(invite)}; send a new one.")
    token = _new_token()
    now = utcnow()
    invite.token_hash = sha256_hex(token)
    invite.sent_at = now
    invite.expires_at = now + INVITE_TTL
    return IssuedInvite(invite, token)


async def revoke_invite(
    db: AsyncSession, org_id: str, actor_role: str, invite_id: str
) -> OrgInvite:
    _need(actor_role, "admin", "revoke invites")
    invite = await _org_invite(db, org_id, invite_id)
    if invite.accepted_at is not None:
        raise TeamError(409, "This invite was already accepted; remove the member instead.")
    if invite.revoked_at is None:
        invite.revoked_at = utcnow()
    return invite


async def invite_by_token(db: AsyncSession, token: str) -> OrgInvite | None:
    if not token.startswith("fpi_"):
        return None
    return await db.scalar(select(OrgInvite).where(OrgInvite.token_hash == sha256_hex(token)))


async def accept_invite(db: AsyncSession, token: str, user: User) -> OrgInvite:
    invite = await invite_by_token(db, token)
    if invite is None:
        raise TeamError(404, "This invite link is not valid.")
    state = invite_state(invite)
    if state == "accepted" and invite.accepted_by == user.id:
        return invite
    if state != "pending":
        raise TeamError(410, f"This invite was {state}. Ask an admin to send a new one.")
    if user.email.lower() != invite.email.lower():
        raise TeamError(
            403,
            f"This invite is for {invite.email}, but you are signed in as {user.email}. "
            "Sign in with the invited address to accept it.",
        )
    existing = await db.get(Membership, (user.id, invite.org_id))
    if existing is None:
        db.add(Membership(user_id=user.id, org_id=invite.org_id, role=invite.role))
    invite.accepted_at = utcnow()
    invite.accepted_by = user.id
    return invite


# --------------------------------------------------------------------------
# Management tokens
# --------------------------------------------------------------------------

async def create_token(
    db: AsyncSession, org_id: str, name: str, expires_in_days: int | None
) -> tuple[MgmtToken, str]:
    name = " ".join(name.split())
    if not name:
        raise TeamError(422, "Give the token a name.")
    if len(name) > 200:
        raise TeamError(422, "Token names are limited to 200 characters.")
    if expires_in_days is not None and expires_in_days not in TOKEN_EXPIRY_DAYS:
        allowed = ", ".join(str(d) for d in TOKEN_EXPIRY_DAYS)
        raise TeamError(422, f"Expiry must be one of {allowed} days, or none.")
    taken = await db.scalar(
        select(MgmtToken.id).where(MgmtToken.org_id == org_id, MgmtToken.name == name)
    )
    if taken:
        raise TeamError(409, f'A token named "{name}" already exists.')
    secret = new_mgmt_token_secret()
    now = utcnow()
    token = MgmtToken(
        org_id=org_id,
        name=name,
        prefix=secret[:12],
        hash=sha256_hex(secret),
        created_at=now,
        expires_at=now + timedelta(days=expires_in_days) if expires_in_days else None,
    )
    db.add(token)
    await db.flush()
    return token, secret


# --------------------------------------------------------------------------
# Site deletion
# --------------------------------------------------------------------------

def _children(table) -> list[tuple]:
    """(child table, child FK column, referenced column) for every FK into ``table``."""
    out = []
    for child in Base.metadata.sorted_tables:
        for fk in child.foreign_keys:
            if fk.column.table is table:
                out.append((child, fk.parent, fk.column))
    return out


async def _delete_where(db: AsyncSession, table, clause, depth: int = 0) -> None:
    if depth > 8:  # pragma: no cover — the schema has no FK cycles
        raise RuntimeError("foreign-key chain too deep")
    for child, child_col, parent_col in _children(table):
        await _delete_where(
            db, child, child_col.in_(select(parent_col).where(clause)), depth + 1
        )
    await db.execute(delete(table).where(clause))


async def delete_site(db: AsyncSession, site: Site) -> None:
    """Delete a site and every control-plane row hanging off it (keys, policies, rules…).

    Follows the foreign keys in the metadata, so tables added later are covered.
    Analytics events in ClickHouse are not touched here; they expire with the
    events TTL.
    """
    table = Site.__table__
    await _delete_where(db, table, table.c.id == site.id)
