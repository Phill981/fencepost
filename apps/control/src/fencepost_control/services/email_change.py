"""Changing a user's email address: request → link to the new address → switch.

* ``request`` replaces any open request of the user. When the new address is
  free, it stores sha256(token) with a 15-minute expiry and returns the token
  for the link. When the address already has an account, nothing is stored
  and the caller emails that address a "not possible" note instead; the API
  answers the same either way, so the request reveals no more than the
  sign-in form does (nothing).
* ``confirm`` burns the token (single use), re-checks the address is still
  free, switches ``users.email``, moves the all-notifications suppression to
  the new address and returns the old one, which the caller notifies.
"""

import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.db import utcnow
from fencepost_control.models import (
    EmailSuppression,
    Membership,
    PendingEmailChange,
    User,
)
from fencepost_control.services.security import audit, sha256_hex

TOKEN_TTL = timedelta(minutes=15)


class EmailChangeError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


async def pending_for(db: AsyncSession, user_id: str) -> PendingEmailChange | None:
    """The user's open request (not used, cancelled or expired), if any."""
    return await db.scalar(
        select(PendingEmailChange)
        .where(
            PendingEmailChange.user_id == user_id,
            PendingEmailChange.used_at.is_(None),
            PendingEmailChange.cancelled_at.is_(None),
            PendingEmailChange.expires_at > utcnow(),
        )
        .order_by(PendingEmailChange.created_at.desc())
    )


async def cancel_open(db: AsyncSession, user_id: str) -> int:
    result = await db.execute(
        update(PendingEmailChange)
        .where(
            PendingEmailChange.user_id == user_id,
            PendingEmailChange.used_at.is_(None),
            PendingEmailChange.cancelled_at.is_(None),
        )
        .values(cancelled_at=utcnow())
    )
    return result.rowcount or 0


async def address_taken(db: AsyncSession, email: str) -> bool:
    return await db.scalar(select(User.id).where(User.email == email)) is not None


async def request(db: AsyncSession, user: User, new_email: str) -> str | None:
    """Open a change to ``new_email`` (already normalised). Commits.

    Returns the link token, or None when the address belongs to an account.
    """
    if new_email == user.email:
        raise EmailChangeError("same_email", "That is already your email address.", 422)
    await cancel_open(db, user.id)
    if await address_taken(db, new_email):
        await db.commit()
        return None
    token = secrets.token_urlsafe(32)
    now = utcnow()
    db.add(
        PendingEmailChange(
            user_id=user.id,
            new_email=new_email,
            token_hash=sha256_hex(token),
            created_at=now,
            expires_at=now + TOKEN_TTL,
        )
    )
    await db.commit()
    return token


async def confirm(db: AsyncSession, token: str) -> tuple[User, str]:
    """Redeem a link. Returns (user with the new address, the old address). Commits."""
    invalid = EmailChangeError("invalid", "This confirmation link is not valid.")
    if not token:
        raise invalid
    row = await db.scalar(
        select(PendingEmailChange).where(PendingEmailChange.token_hash == sha256_hex(token))
    )
    if row is None or row.cancelled_at is not None:
        raise invalid
    if row.used_at is not None:
        raise EmailChangeError("used", "This confirmation link has already been used.")
    now = utcnow()
    if row.expires_at <= now:
        raise EmailChangeError("expired", "This confirmation link has expired.")
    # Burn it first, atomically: two clicks never both switch.
    burned = await db.execute(
        update(PendingEmailChange)
        .where(PendingEmailChange.id == row.id, PendingEmailChange.used_at.is_(None))
        .values(used_at=now)
    )
    if not burned.rowcount:
        await db.rollback()
        raise EmailChangeError("used", "This confirmation link has already been used.")
    user = await db.get(User, row.user_id)
    if user is None or user.suspended_at is not None:
        await db.commit()
        raise invalid
    new_email = row.new_email
    if await address_taken(db, new_email):
        await db.commit()
        raise EmailChangeError(
            "email_taken", "This address already belongs to another account.", 409
        )
    old_email = user.email
    user.email = new_email
    user.email_verified_at = now
    old_row = await db.get(EmailSuppression, old_email)
    if old_row is not None:
        if await db.get(EmailSuppression, new_email) is None:
            db.add(EmailSuppression(email=new_email))
        await db.delete(old_row)
    org_ids = (
        await db.scalars(select(Membership.org_id).where(Membership.user_id == user.id))
    ).all()
    for org_id in org_ids:
        audit(db, org_id, new_email, "user.email_changed", user.id, {"from": old_email})
    await db.commit()
    return user, old_email
