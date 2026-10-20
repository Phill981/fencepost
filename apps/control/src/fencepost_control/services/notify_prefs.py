"""Per-user notification preferences (Settings → Notifications).

Two layers, both checked by every sending code path:

* ``email_suppressions`` — the address unsubscribed from ALL notifications
  (one-click ``List-Unsubscribe`` or the master switch in Settings);
* ``notification_preferences`` — single kinds switched off by a user. No row
  means the kind is on, so new kinds start enabled.

Addresses that belong to no user (an alert destination such as a team inbox)
only have the first layer. Sign-in, security, invites and billing mail are
not notifications and never pass through here, except ``trial_ending``, the
one billing reminder a user may turn off.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.db import utcnow
from fencepost_control.models import (
    NOTIFICATION_KINDS,
    EmailSuppression,
    NotificationPreference,
    User,
)

#: How Settings groups the kinds (and the order it shows them in).
GROUPS: dict[str, tuple[str, ...]] = {
    "alerts": ("new_family", "spike", "block_rate"),
    "scans": ("low_confidence", "anomaly", "content_theft"),
    "reports": ("weekly_digest",),
    "billing": ("trial_ending",),
}
#: Shown as always-on in Settings; nothing here can be switched off.
MANDATORY = ("sign_in", "security", "invites", "payment_failed", "invoice_paid")


def is_kind(kind: str | None) -> bool:
    return kind in NOTIFICATION_KINDS


async def preferences(db: AsyncSession, user_id: str) -> dict[str, bool]:
    rows = (
        await db.scalars(
            select(NotificationPreference).where(NotificationPreference.user_id == user_id)
        )
    ).all()
    out = dict.fromkeys(NOTIFICATION_KINDS, True)
    for row in rows:
        if row.kind in out:
            out[row.kind] = bool(row.enabled)
    return out


async def set_preferences(db: AsyncSession, user_id: str, changes: dict[str, bool]) -> None:
    """Upsert the given kinds (unknown kinds must be refused by the caller)."""
    existing = {
        r.kind: r
        for r in (
            await db.scalars(
                select(NotificationPreference).where(NotificationPreference.user_id == user_id)
            )
        ).all()
    }
    now = utcnow()
    for kind, enabled in changes.items():
        row = existing.get(kind)
        if row is None:
            db.add(
                NotificationPreference(
                    user_id=user_id, kind=kind, enabled=bool(enabled), updated_at=now
                )
            )
        else:
            row.enabled = bool(enabled)
            row.updated_at = now


async def suppressed(db: AsyncSession, email: str) -> bool:
    return await db.get(EmailSuppression, email.strip().lower()) is not None


async def set_all(db: AsyncSession, email: str, enabled: bool) -> None:
    """The master switch: the same row the one-click unsubscribe writes."""
    email = email.strip().lower()
    row = await db.get(EmailSuppression, email)
    if enabled and row is not None:
        await db.delete(row)
    elif not enabled and row is None:
        db.add(EmailSuppression(email=email))


async def allowed(db: AsyncSession, email: str, kind: str | None) -> bool:
    """Whether a notification of ``kind`` may go to ``email`` right now."""
    email = email.strip().lower()
    if await suppressed(db, email):
        return False
    if not is_kind(kind):
        return True
    user_id = await db.scalar(select(User.id).where(User.email == email))
    if user_id is None:
        return True
    row = await db.get(NotificationPreference, (user_id, kind))
    return row is None or bool(row.enabled)
