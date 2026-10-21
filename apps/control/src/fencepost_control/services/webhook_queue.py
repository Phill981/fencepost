"""Durable delivery queue for alert webhooks (the outbox).

Firing an alert writes one ``webhook_outbox`` row per webhook destination in
the same session (and so the same commit) as the alert event itself
(:func:`enqueue`, called from services/alerts.py); nothing is posted inline.
The worker (:func:`worker_loop`, started with the scheduler tasks on every
replica unless ``FENCEPOST_WEBHOOK_WORKER=false``) then:

1. claims due rows — pending or retrying rows whose ``next_attempt_at`` has
   passed, and ``sending`` rows whose lease ran out because the worker that
   claimed them died — by setting ``status=sending`` + a lease token with a
   conditional UPDATE, so two workers can never hold the same row. On
   Postgres the candidate SELECT also uses ``FOR UPDATE SKIP LOCKED``, so
   replicas do not wait on each other's rows;
2. sends one attempt per row with the signed, SSRF-guarded
   :class:`~fencepost_control.services.webhooks.WebhookSender`, concurrently
   and outside any database transaction; the payload (and so
   ``X-Fencepost-Delivery``) is the stored one on every attempt, the
   signature and timestamp are fresh;
3. records each attempt in the delivery log (``webhook_deliveries``) and
   closes the row (``done``/``failed``) or reschedules it after
   :data:`DELAYS` ± :data:`JITTER` — only while it still holds the lease.

A retryable failure (network error, timeout, 408, 429, 5xx) is retried up to
:data:`MAX_ATTEMPTS` attempts and :data:`MAX_AGE` after the alert fired; any
other answer, a blocked address, a paused or deleted destination is final.
Delivery is at least once: a worker that dies after the POST but before
recording it leaves the row to be sent again after :data:`LEASE`, with the
same delivery id, which receivers should deduplicate on.

Finished rows are pruned after :data:`KEEP_DONE` / :data:`KEEP_FAILED`.
"""

import asyncio
import logging
import random
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fencepost_control.db import new_id, utcnow
from fencepost_control.models import AlertDestination, WebhookOutbox
from fencepost_control.services.webhooks import (
    LOG_KEEP,
    RETRY_DELAYS,
    Attempt,
    WebhookSender,
    log_attempts,
)

log = logging.getLogger("fencepost.webhooks")

#: Wait before attempt n+1 after attempt n failed (the in-process backoff, then longer).
DELAYS: tuple[float, ...] = (*RETRY_DELAYS, 60.0, 300.0, 1800.0, 7200.0, 21600.0)
MAX_ATTEMPTS = len(DELAYS) + 1
MAX_AGE = timedelta(hours=24)
JITTER = 0.2
#: How long a claimed row belongs to its worker; longer than a batch of sends.
LEASE = timedelta(minutes=5)
BATCH = 20
KEEP_DONE = timedelta(days=3)
KEEP_FAILED = timedelta(days=30)
PRUNE_EVERY = timedelta(hours=1)

PENDING, RETRYING, SENDING, DONE, FAILED = "pending", "retrying", "sending", "done", "failed"
OPEN = (PENDING, RETRYING, SENDING)


def retry_delay(attempts: int, rand: Callable[[], float] = random.random) -> float:
    """Seconds to wait after the ``attempts``-th failed attempt, with ± JITTER."""
    base = DELAYS[min(max(attempts, 1), len(DELAYS)) - 1]
    return base * (1 + JITTER * (2 * rand() - 1))


async def enqueue(
    db: AsyncSession, dest: AlertDestination, event: dict[str, Any], now: datetime | None = None
) -> WebhookOutbox:
    """Queue ``event`` for ``dest`` in the caller's transaction (sent once it commits)."""
    now = now or utcnow()
    row = WebhookOutbox(
        destination_id=dest.id,
        event_id=str(event.get("id", ""))[:40],
        event_type=str(event.get("type", ""))[:30],
        alert_kind=str((event.get("alert") or {}).get("kind", ""))[:20],
        payload=event,
        status=PENDING,
        attempts=0,
        next_attempt_at=now,
        created_at=now,
    )
    db.add(row)
    await db.flush()
    return row


def _due(now: datetime):
    return or_(
        and_(WebhookOutbox.status.in_((PENDING, RETRYING)), WebhookOutbox.next_attempt_at <= now),
        and_(WebhookOutbox.status == SENDING, WebhookOutbox.lease_until < now),
    )


async def claim(
    db: AsyncSession, now: datetime | None = None, limit: int = BATCH
) -> tuple[str, list[str]]:
    """Lease up to ``limit`` due rows to a new token and commit; returns (token, ids)."""
    now = now or utcnow()
    token = new_id("lse")
    candidates = (
        select(WebhookOutbox.id)
        .where(_due(now))
        .order_by(WebhookOutbox.next_attempt_at)
        .limit(limit)
    )
    if (await db.connection()).dialect.name == "postgresql":
        candidates = candidates.with_for_update(skip_locked=True)
    ids = list((await db.scalars(candidates)).all())
    if not ids:
        await db.rollback()
        return token, []
    # Re-checks "due" in the UPDATE itself: a row another worker leased in
    # the meantime no longer matches and stays theirs.
    await db.execute(
        update(WebhookOutbox)
        .where(WebhookOutbox.id.in_(ids), _due(now))
        .values(status=SENDING, lease_token=token, lease_until=now + LEASE)
        .execution_options(synchronize_session=False)
    )
    claimed = list(
        (await db.scalars(select(WebhookOutbox.id).where(WebhookOutbox.lease_token == token))).all()
    )
    await db.commit()
    return token, claimed


async def _finish(
    sessionmaker: async_sessionmaker[AsyncSession],
    row_id: str,
    token: str,
    now: datetime,
    *,
    dest: AlertDestination | None,
    event: dict[str, Any],
    attempt: Attempt | None,
    reason: str | None,
    rand: Callable[[], float],
) -> str:
    """Record the outcome while the lease still holds; returns done/retrying/failed/lost."""
    async with sessionmaker() as db:
        row = await db.get(WebhookOutbox, row_id)
        if row is None or row.lease_token != token:
            return "lost"
        values: dict[str, Any] = {"lease_token": None, "lease_until": None}
        if attempt is None:
            values.update(status=FAILED, finished_at=now, last_error=reason)
        else:
            n = row.attempts + 1
            attempt = replace(attempt, attempt=n)
            values.update(attempts=n, last_error=None if attempt.ok else attempt.error)
            nxt = now + timedelta(seconds=retry_delay(n, rand))
            if attempt.ok:
                values.update(status=DONE, finished_at=now)
            elif attempt.retryable and n < MAX_ATTEMPTS and nxt - row.created_at <= MAX_AGE:
                values.update(status=RETRYING, next_attempt_at=nxt)
            else:
                values.update(status=FAILED, finished_at=now)
        result = await db.execute(
            update(WebhookOutbox)
            .where(WebhookOutbox.id == row_id, WebhookOutbox.lease_token == token)
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            await db.rollback()
            return "lost"
        if attempt is not None and dest is not None:
            await log_attempts(db, dest, event, [attempt])
        await db.commit()
        return str(values["status"])


async def process(
    sessionmaker: async_sessionmaker[AsyncSession],
    sender: WebhookSender,
    *,
    secret_key: str | None = None,
    now: datetime | None = None,
    limit: int = BATCH,
    rand: Callable[[], float] = random.random,
) -> dict[str, int]:
    """One worker pass: claim due rows, send one attempt each, record the outcomes."""
    clock = now or utcnow()
    report = {"claimed": 0, DONE: 0, RETRYING: 0, FAILED: 0, "lost": 0}
    async with sessionmaker() as db:
        token, ids = await claim(db, clock, limit)
        if not ids:
            return report
        rows = list(
            (await db.scalars(select(WebhookOutbox).where(WebhookOutbox.id.in_(ids)))).all()
        )
        dests = {
            d.id: d
            for d in (
                await db.scalars(
                    select(AlertDestination).where(
                        AlertDestination.id.in_({r.destination_id for r in rows})
                    )
                )
            ).all()
        }
    report["claimed"] = len(rows)

    async def send(row: WebhookOutbox) -> tuple[Attempt | None, str | None]:
        dest = dests.get(row.destination_id)
        if dest is None or dest.kind != "webhook" or not dest.secret_enc:
            return None, "destination removed"
        if not dest.enabled:
            return None, "destination paused"
        if clock - row.created_at > MAX_AGE:
            return None, "gave up: older than 24 hours"
        try:
            return await sender.send_once(
                dest, row.payload, row.attempts + 1, secret_key=secret_key
            ), None
        except Exception as exc:  # never lose the row to an unexpected error
            log.exception("webhook send failed unexpectedly (%s)", row.id)
            return Attempt(row.attempts + 1, False, None, str(exc)[:300] or "error", 0, True), None

    # Sends run concurrently; outcomes are recorded one after another (SQLite
    # has a single writer, and a shared test connection must not interleave).
    results = await asyncio.gather(*(send(row) for row in rows))
    for row, (attempt, reason) in zip(rows, results, strict=True):
        outcome = await _finish(
            sessionmaker, row.id, token, now or utcnow(), dest=dests.get(row.destination_id),
            event=row.payload, attempt=attempt, reason=reason, rand=rand,
        )
        report[outcome] += 1
    return report


async def prune(db: AsyncSession, now: datetime | None = None) -> int:
    """Delete finished rows past their retention; returns how many."""
    now = now or utcnow()
    result = await db.execute(
        delete(WebhookOutbox).where(
            or_(
                and_(WebhookOutbox.status == DONE, WebhookOutbox.finished_at < now - KEEP_DONE),
                and_(
                    WebhookOutbox.status == FAILED, WebhookOutbox.finished_at < now - KEEP_FAILED
                ),
            )
        )
    )
    await db.commit()
    return int(result.rowcount or 0)


async def recent_rows(
    db: AsyncSession, dest_id: str, limit: int = LOG_KEEP
) -> list[WebhookOutbox]:
    return list(
        (
            await db.scalars(
                select(WebhookOutbox)
                .where(WebhookOutbox.destination_id == dest_id)
                .order_by(WebhookOutbox.created_at.desc())
                .limit(limit)
            )
        ).all()
    )


async def worker_loop(
    sessionmaker: async_sessionmaker[AsyncSession],
    sender_of: Callable[[], WebhookSender],
    secret_key: str,
    interval_seconds: float = 5.0,
) -> None:
    """Drain the queue forever: a full batch goes straight on, otherwise wait."""
    last_prune: datetime | None = None
    while True:
        busy = False
        try:
            report = await process(sessionmaker, sender_of(), secret_key=secret_key)
            busy = report["claimed"] >= BATCH
            if report["claimed"]:
                log.info("webhook queue: %s", report)
            now = utcnow()
            if last_prune is None or now - last_prune >= PRUNE_EVERY:
                last_prune = now
                async with sessionmaker() as db:
                    if pruned := await prune(db, now):
                        log.info("webhook queue: pruned %d finished rows", pruned)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("webhook queue pass failed")
        if not busy:
            await asyncio.sleep(interval_seconds)
