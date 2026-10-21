"""Org-wide "require two-factor authentication".

An owner who has TOTP turns it on with a grace period of 0, 7 or 14 days
(``Org.mfa_required_at`` + ``Org.mfa_grace_days``). Until the deadline nothing
changes except a banner. After it, a member without TOTP is refused on every
org-scoped dashboard call with 403 ``org_mfa_required``; enrolment
(``/auth/mfa/*``), ``/auth/me``, sign-out and the session list stay open, so
the dashboard can show the enrolment screen and nothing else. The deadline is
the same for everybody: somebody who joins (or turns TOTP off) after it is
limited at once.

Enforced in ``api/deps.org_role`` (every ``require_org`` / ``get_site_checked``)
and wherever an endpoint gathers the caller's orgs itself (:func:`usable_org_ids`).
Management tokens are never affected: they are not people and cannot enrol.
"""

from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.db import utcnow
from fencepost_control.models import Membership, Org, User

#: The grace periods an owner can choose (days).
GRACE_DAYS = (0, 7, 14)
#: errors.py code ``org_mfa_required``.
REQUIRED_DETAIL = (
    "Your organisation requires two-factor authentication. Set it up in Settings first."
)


def deadline(org: Org) -> datetime | None:
    if org.mfa_required_at is None:
        return None
    return org.mfa_required_at + timedelta(days=org.mfa_grace_days or 0)


def is_restricted(org: Org, user: User | None, now: datetime | None = None) -> bool:
    """True when ``user`` may not use ``org`` until they enrol TOTP."""
    if user is None or user.totp_enabled_at is not None:
        return False
    due = deadline(org)
    return due is not None and (now or utcnow()) >= due


def refusal() -> HTTPException:
    return HTTPException(status_code=403, detail=REQUIRED_DETAIL)


def check(org: Org | None, user: User | None) -> None:
    if org is not None and is_restricted(org, user):
        raise refusal()


async def usable_org_ids(db: AsyncSession, user: User) -> list[str]:
    """The caller's orgs minus suspended ones and those that lock them out (two-factor);
    403 when that leaves none."""
    orgs = (
        await db.scalars(
            select(Org)
            .join(Membership, Membership.org_id == Org.id)
            .where(Membership.user_id == user.id)
        )
    ).all()
    active = [o for o in orgs if o.suspended_at is None]
    if orgs and not active:
        raise HTTPException(status_code=403, detail="This organisation is suspended")
    now = utcnow()
    usable = [o.id for o in active if not is_restricted(o, user, now)]
    if active and not usable:
        raise refusal()
    return usable


def org_status(org: Org, user: User | None, now: datetime | None = None) -> dict:
    """The ``/auth/me`` org fields: required, deadline, restricted."""
    due = deadline(org)
    return {
        "mfa_required": org.mfa_required_at is not None,
        "mfa_deadline": due.isoformat() + "Z" if due else None,
        "mfa_restricted": is_restricted(org, user, now),
    }
