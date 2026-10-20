"""The informational email about a material change to the terms or the privacy policy.

Queued by the admin panel's publish (admin/api.py): :func:`queue` snapshots
the recipients into ``legal_broadcast_recipients`` — every user (``all``) or
every org owner (``owners``), skipping suspended users and anyone who already
has a row for that (document, version), so nobody is told twice about one
version (the table's unique key enforces it too). Only users whose address is
proven are included: every account here signs in through an emailed link or
GitHub's verified address; once ``users.email_verified_at`` exists it is
required as well.

:func:`run` delivers in batches through the normal emailer (Resend when
configured, the console emailer otherwise) at ``broadcast_per_second``.
Each recipient is claimed (``pending`` → ``sending``) before the send and
marked ``sent``/``failed`` after; a crash between the two leaves ``sending``,
which a later run marks ``failed`` ("interrupted") instead of sending again
— better a visible gap than a duplicate. A failed send is retried up to
:data:`MAX_ATTEMPTS` times within a run; "Retry failed" in the panel resets
failed rows to pending. :func:`resume_all` restarts unfinished broadcasts
at startup.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.emails.messages import legal_update_email
from fencepost_control.models import (
    CONSENT_DOCUMENTS,
    LegalBroadcast,
    LegalBroadcastRecipient,
    LegalDocument,
    Membership,
    User,
)
from fencepost_control.services.emailer import EmailSender

log = logging.getLogger("fencepost.broadcast")

AUDIENCES = ("all", "owners")
MAX_ATTEMPTS = 3
#: A ``sending`` row older than this was interrupted (crash, restart).
STALE_CLAIM = timedelta(minutes=10)

Sleep = Callable[[float], Awaitable[None]]


class BroadcastError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _locale_of(user: User) -> str:
    loc = getattr(user, "locale", None)
    return loc if loc in ("de", "en") else "both"


async def queue(
    db: AsyncSession, document: str, version: str, audience: str, actor: str
) -> LegalBroadcast:
    if document not in CONSENT_DOCUMENTS:
        raise BroadcastError("Only terms and privacy changes are broadcast")
    if audience not in AUDIENCES:
        raise BroadcastError("audience must be 'all' or 'owners'")
    published = await db.scalar(
        select(LegalDocument.id)
        .where(
            LegalDocument.document == document,
            LegalDocument.version == version,
            LegalDocument.status == "published",
        )
        .limit(1)
    )
    if published is None:
        raise BroadcastError("That version is not published", 404)
    q = select(User).where(User.suspended_at.is_(None))
    verified = getattr(User, "email_verified_at", None)
    if verified is not None:
        q = q.where(verified.is_not(None))
    if audience == "owners":
        q = q.where(User.id.in_(select(Membership.user_id).where(Membership.role == "owner")))
    told = select(LegalBroadcastRecipient.user_id).where(
        LegalBroadcastRecipient.document == document, LegalBroadcastRecipient.version == version
    )
    users = list((await db.scalars(q.where(User.id.not_in(told)).order_by(User.created_at))).all())
    broadcast = LegalBroadcast(
        document=document,
        version=version,
        audience=audience,
        status="queued",
        total=len(users),
        created_by=actor,
    )
    db.add(broadcast)
    await db.flush()
    for user in users:
        db.add(
            LegalBroadcastRecipient(
                broadcast_id=broadcast.id,
                user_id=user.id,
                email=user.email,
                locale=_locale_of(user),
                document=document,
                version=version,
            )
        )
    try:
        await db.flush()
    except IntegrityError as exc:  # a concurrent queue for the same version
        await db.rollback()
        raise BroadcastError("A broadcast for this version is being queued already", 409) from exc
    if not users:
        broadcast.status = "done"
        broadcast.finished_at = utcnow()
    return broadcast


async def progress(db: AsyncSession, broadcast_id: str) -> dict[str, int]:
    rows = (
        await db.execute(
            select(LegalBroadcastRecipient.status, func.count())
            .where(LegalBroadcastRecipient.broadcast_id == broadcast_id)
            .group_by(LegalBroadcastRecipient.status)
        )
    ).all()
    counts = {"pending": 0, "sending": 0, "sent": 0, "failed": 0}
    counts.update({status: int(n) for status, n in rows})
    return counts


async def _document_texts(db: AsyncSession, document: str, version: str) -> dict[str, Any]:
    rows = (
        await db.scalars(
            select(LegalDocument).where(
                LegalDocument.document == document,
                LegalDocument.version == version,
                LegalDocument.status == "published",
            )
        )
    ).all()
    by_locale = {r.locale: r for r in rows}
    any_row = rows[0]
    return {
        "summaries": {loc: r.summary_of_changes or "" for loc, r in by_locale.items()},
        "effective_at": any_row.effective_at,
        "titles": {loc: (r.body or {}).get("title", document) for loc, r in by_locale.items()},
    }


async def _fail_interrupted(db: AsyncSession, broadcast_id: str, now: datetime) -> None:
    await db.execute(
        update(LegalBroadcastRecipient)
        .where(
            LegalBroadcastRecipient.broadcast_id == broadcast_id,
            LegalBroadcastRecipient.status == "sending",
            LegalBroadcastRecipient.claimed_at < now - STALE_CLAIM,
        )
        .values(status="failed", error="interrupted while sending; not resent automatically")
    )


async def run(
    sessionmaker: async_sessionmaker[AsyncSession],
    emailer: EmailSender,
    settings: Settings,
    broadcast_id: str,
    sleep: Sleep = asyncio.sleep,
    now: Callable[[], datetime] = utcnow,
) -> dict[str, int]:
    """Deliver every pending recipient of one broadcast; returns the final counts."""
    interval = 1.0 / settings.broadcast_per_second if settings.broadcast_per_second > 0 else 0.0
    async with sessionmaker() as db:
        broadcast = await db.get(LegalBroadcast, broadcast_id)
        if broadcast is None or broadcast.status in ("done", "paused"):
            return await progress(db, broadcast_id)
        await _fail_interrupted(db, broadcast_id, now())
        broadcast.status = "running"
        broadcast.started_at = broadcast.started_at or now()
        texts = await _document_texts(db, broadcast.document, broadcast.version)
        document, version = broadcast.document, broadcast.version
        await db.commit()

    first = True
    while True:
        async with sessionmaker() as db:
            if (await db.get(LegalBroadcast, broadcast_id)).status == "paused":
                return await progress(db, broadcast_id)
            batch = list(
                (
                    await db.scalars(
                        select(LegalBroadcastRecipient)
                        .where(
                            LegalBroadcastRecipient.broadcast_id == broadcast_id,
                            LegalBroadcastRecipient.status == "pending",
                        )
                        .order_by(LegalBroadcastRecipient.id)
                        .limit(settings.broadcast_batch_size)
                    )
                ).all()
            )
            if not batch:
                break
            for rec in batch:
                claimed = await db.execute(
                    update(LegalBroadcastRecipient)
                    .where(
                        LegalBroadcastRecipient.id == rec.id,
                        LegalBroadcastRecipient.status == "pending",
                    )
                    .values(
                        status="sending",
                        claimed_at=now(),
                        attempts=LegalBroadcastRecipient.attempts + 1,
                    )
                )
                await db.commit()
                if not claimed.rowcount:
                    continue  # another worker has it
                if not first and interval:
                    await sleep(interval)
                first = False
                mail = legal_update_email(
                    settings,
                    document=document,
                    version=version,
                    locale=rec.locale,
                    summaries=texts["summaries"],
                    effective_at=texts["effective_at"],
                    titles=texts["titles"],
                )
                try:
                    await emailer.send(rec.email, mail.subject, mail.text, html=mail.html)
                except Exception as exc:  # any provider error: retry, then give up
                    await db.refresh(rec)
                    retry = rec.attempts < MAX_ATTEMPTS
                    rec.status = "pending" if retry else "failed"
                    rec.error = str(exc)[:500]
                    log.warning("broadcast %s to %s failed: %s", broadcast_id, rec.email, exc)
                else:
                    await db.refresh(rec)
                    rec.status = "sent"
                    rec.sent_at = now()
                    rec.error = None
                await db.commit()

    async with sessionmaker() as db:
        counts = await progress(db, broadcast_id)
        broadcast = await db.get(LegalBroadcast, broadcast_id)
        if counts["pending"] == 0 and counts["sending"] == 0 and broadcast.status == "running":
            broadcast.status = "done"
            broadcast.finished_at = now()
        await db.commit()
        log.info("broadcast %s finished: %s", broadcast_id, counts)
        return counts


async def retry_failed(db: AsyncSession, broadcast_id: str) -> int:
    result = await db.execute(
        update(LegalBroadcastRecipient)
        .where(
            LegalBroadcastRecipient.broadcast_id == broadcast_id,
            LegalBroadcastRecipient.status == "failed",
        )
        .values(status="pending", attempts=0, error=None)
    )
    broadcast = await db.get(LegalBroadcast, broadcast_id)
    if result.rowcount and broadcast is not None:
        broadcast.status = "queued"
        broadcast.finished_at = None
    return result.rowcount or 0


_tasks: set[asyncio.Task] = set()


def start(app_state: Any, broadcast_id: str) -> asyncio.Task | None:
    """Run one broadcast in the background of this process (FENCEPOST_BROADCAST_WORKER)."""
    settings: Settings = app_state.settings
    if not settings.broadcast_worker:
        return None

    async def go() -> None:
        try:
            await run(app_state.sessionmaker, app_state.emailer, settings, broadcast_id)
        except Exception:
            log.exception("broadcast %s stopped", broadcast_id)

    task = asyncio.create_task(go())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return task


async def resume_all(app_state: Any) -> list[str]:
    """Start every queued or running broadcast again (process start)."""
    async with app_state.sessionmaker() as db:
        ids = list(
            (
                await db.scalars(
                    select(LegalBroadcast.id).where(
                        LegalBroadcast.status.in_(("queued", "running"))
                    )
                )
            ).all()
        )
    for bid in ids:
        start(app_state, bid)
    return ids
