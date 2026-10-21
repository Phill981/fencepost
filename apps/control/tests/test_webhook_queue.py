"""The durable alert-webhook queue (services/webhook_queue.py).

Runs on a SQLite file (separate connections, like separate workers): enqueue
in the alert's own transaction, claiming and leases, the retry schedule with
jitter, giving up, reclaiming rows a crashed worker left behind, two workers
never sending one row twice, resuming after a restart, pruning, and the
delivery log's queue states on the dashboard API.
"""

import asyncio
import contextlib
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from fencepost_control.config import Settings
from fencepost_control.db import Base, make_sessionmaker, utcnow
from fencepost_control.models import AlertDestination, AlertRule, UsageHourly, WebhookDelivery
from fencepost_control.models import WebhookOutbox as Row
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import webhook_queue as q
from fencepost_control.services import webhooks
from fencepost_control.services.alerts import AlertNotice, RecordingNotifier, deliver_notice
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.webhooks import WebhookSender, verify_signature

SECRET = "test-secret"


def make_settings(**overrides) -> Settings:
    base = dict(
        _env_file=None, environment="test", database_url="sqlite+aiosqlite://",
        secret_key=SECRET, internal_token="dev-internal-token", auto_create_db=False,
        enable_scheduler=False, resend_api_key=None, stripe_secret_key=None,
        clickhouse_url=None, dashboard_url="https://app.example.com",
    )
    base.update(overrides)
    return Settings(**base)


class Receiver:
    """A MockTransport receiver answering from a script (the last answer repeats)."""

    def __init__(self, *answers: int | Exception, delay: float = 0.0) -> None:
        self.answers = list(answers) or [200]
        self.seen: list[httpx.Request] = []
        self.delay = delay

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if self.delay:
            await asyncio.sleep(self.delay)
        nxt = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(nxt, Exception):
            raise nxt
        return httpx.Response(nxt)

    def sender(self) -> WebhookSender:
        return WebhookSender(make_settings(), transport=httpx.MockTransport(self))


async def _db_at(path: str):
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    return engine, make_sessionmaker(engine)


@pytest.fixture
async def lab(tmp_path):
    path = str(tmp_path / "queue.db")
    engine, maker = await _db_at(path)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with maker() as s:
        await seed_bot_families(s)
        info = await seed_demo(s, "queue-owner@example.com")
        dest = AlertDestination(site_id=info["site"], kind="webhook",
                                target="https://in.example.com/fp")
        secret = webhooks.set_secret(dest, SECRET)
        s.add(dest)
        await s.commit()
    yield {"path": path, "engine": engine, "maker": maker, "site": info["site"],
           "dest": dest.id, "secret": secret}
    await engine.dispose()


def _event(kind: str = "spike") -> dict:
    return webhooks.build_event(
        event_type="alert.fired", kind=kind, site_id="s", site_name="S", title="T",
        summary="x", data={"decisions": 5}, locale="en", dashboard_link=None, fired_at=None,
    )


async def _enqueue(lab, n: int = 1, now=None) -> list[str]:
    async with lab["maker"]() as s:
        dest = await s.get(AlertDestination, lab["dest"])
        ids = [(await q.enqueue(s, dest, _event(), now=now)).id for _ in range(n)]
        await s.commit()
    return ids


async def _row(lab, rid: str) -> Row:
    async with lab["maker"]() as s:
        return await s.get(Row, rid)


async def _log(lab) -> list[WebhookDelivery]:
    async with lab["maker"]() as s:
        return list((await s.scalars(
            select(WebhookDelivery).order_by(WebhookDelivery.attempt)
        )).all())


# --------------------------------------------------------------------------
# Enqueue
# --------------------------------------------------------------------------

async def test_an_alert_enqueues_in_its_own_transaction_and_posts_nothing_inline(lab):
    notifier = RecordingNotifier(make_settings())
    notice = AlertNotice(kind="spike", site_id=lab["site"], site_name="Demo", message="m")
    dest = {"type": "webhook", "destination_id": lab["dest"], "locale": "de"}
    async with lab["maker"]() as s:
        assert await deliver_notice(dest, notice, emailer=ConsoleEmailer(), notifier=notifier,
                                    settings=make_settings(), db=s)
        await s.rollback()  # the alert's transaction fails: no delivery either
    async with lab["maker"]() as s:
        assert (await s.scalars(select(Row))).all() == []
        assert await deliver_notice(dest, notice, emailer=ConsoleEmailer(), notifier=notifier,
                                    settings=make_settings(), db=s)
        await s.commit()
    assert notifier.webhook == []
    async with lab["maker"]() as s:
        row = (await s.scalars(select(Row))).one()
    assert row.status == "pending" and row.attempts == 0 and row.alert_kind == "spike"
    assert row.payload["locale"] == "de" and row.payload["id"] == row.event_id

    report = await q.process(lab["maker"], notifier.webhooks)
    assert report["claimed"] == 1 and report["done"] == 1
    assert notifier.webhook[0].headers["X-Fencepost-Delivery"] == row.event_id


async def test_the_daily_rule_evaluation_enqueues_too(lab):
    now = utcnow().replace(minute=5)
    latest = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    async with lab["maker"]() as s:
        for h in range(1, 25):
            s.add(UsageHourly(site_id=lab["site"], hour=latest - timedelta(hours=h),
                              decisions=10, blocked=0))
        s.add(UsageHourly(site_id=lab["site"], hour=latest, decisions=500,
                          blocked=0))
        s.add(AlertRule(site_id=lab["site"], kind="spike", threshold=3.0, enabled=True,
                        destinations=[{"destination_id": lab["dest"]}]))
        await s.commit()
    from fencepost_control.services.alerts import evaluate_alerts

    notifier = RecordingNotifier(make_settings())
    async with lab["maker"]() as s:
        fired = [e for e in await evaluate_alerts(s, ConsoleEmailer(), notifier, now)
                 if e.kind == "spike"]
        await s.commit()
    assert len(fired) == 1 and fired[0].payload["delivered"] == ["webhook:in.example.com/fp"]
    assert notifier.webhook == []
    await q.process(lab["maker"], notifier.webhooks)
    assert len(notifier.webhook) == 1


async def test_enqueue_is_unique_per_destination_and_event(lab):
    from sqlalchemy.exc import IntegrityError

    event = _event()
    async with lab["maker"]() as s:
        dest = await s.get(AlertDestination, lab["dest"])
        await q.enqueue(s, dest, event)
        with pytest.raises(IntegrityError):
            await q.enqueue(s, dest, event)


# --------------------------------------------------------------------------
# Claim, schedule, give up
# --------------------------------------------------------------------------

async def test_claim_takes_due_rows_only_and_leases_them(lab):
    now = utcnow()
    due, later = await _enqueue(lab, 1, now), await _enqueue(lab, 1, now + timedelta(minutes=1))
    async with lab["maker"]() as s:
        token, ids = await q.claim(s, now)
    assert ids == due
    row = await _row(lab, due[0])
    assert row.status == "sending" and row.lease_token == token
    assert row.lease_until == now + q.LEASE
    async with lab["maker"]() as s:
        assert (await q.claim(s, now))[1] == []  # leased: nobody else gets it
    async with lab["maker"]() as s:
        assert (await q.claim(s, now + timedelta(minutes=1)))[1] == later


async def test_retry_schedule_backoff_with_jitter_and_one_delivery_id(lab):
    now = utcnow()
    (rid,) = await _enqueue(lab, 1, now)
    rx = Receiver(503, httpx.ConnectError("refused"), 200)
    sender = rx.sender()

    await q.process(lab["maker"], sender, now=now, rand=lambda: 1.0)
    row = await _row(lab, rid)
    assert row.status == "retrying" and row.attempts == 1 and row.last_error == "HTTP 503"
    assert row.next_attempt_at == now + timedelta(seconds=q.DELAYS[0] * (1 + q.JITTER))
    assert row.lease_token is None

    # Not due yet: nothing happens.
    assert (await q.process(lab["maker"], sender, now=now + timedelta(seconds=1)))["claimed"] == 0

    t2 = row.next_attempt_at
    await q.process(lab["maker"], sender, now=t2, rand=lambda: 0.0)
    row = await _row(lab, rid)
    assert row.status == "retrying" and row.attempts == 2
    assert row.next_attempt_at == t2 + timedelta(seconds=q.DELAYS[1] * (1 - q.JITTER))

    await q.process(lab["maker"], sender, now=row.next_attempt_at)
    row = await _row(lab, rid)
    assert row.status == "done" and row.attempts == 3 and row.finished_at is not None

    assert len({r.headers["X-Fencepost-Delivery"] for r in rx.seen}) == 1
    for r in rx.seen:
        assert verify_signature(lab["secret"], r.headers["X-Fencepost-Timestamp"], r.content,
                                r.headers["X-Fencepost-Signature"])
    log = await _log(lab)
    assert [(e.attempt, e.ok, e.status_code) for e in log] == [
        (1, False, 503), (2, False, None), (3, True, 200)
    ]
    assert {e.event_id for e in log} == {row.event_id}


def test_delays_start_with_the_in_process_backoff_and_jitter_stays_in_bounds():
    assert q.DELAYS[: len(webhooks.RETRY_DELAYS)] == webhooks.RETRY_DELAYS
    assert list(q.DELAYS) == sorted(q.DELAYS)
    for n in range(1, q.MAX_ATTEMPTS + 2):
        base = q.DELAYS[min(n, len(q.DELAYS)) - 1]
        for r in (0.0, 0.5, 1.0):
            assert base * 0.8 <= q.retry_delay(n, lambda r=r: r) <= base * 1.2
    assert sum(q.DELAYS) * (1 + q.JITTER) < q.MAX_AGE.total_seconds()


async def test_gives_up_after_the_last_attempt(lab):
    now = utcnow()
    (rid,) = await _enqueue(lab, 1, now)
    rx = Receiver(500)
    clock = now
    for _ in range(q.MAX_ATTEMPTS + 3):
        await q.process(lab["maker"], rx.sender(), now=clock, rand=lambda: 0.5)
        row = await _row(lab, rid)
        if row.status == "failed":
            break
        clock = row.next_attempt_at
    assert row.status == "failed" and row.attempts == q.MAX_ATTEMPTS
    assert len(rx.seen) == q.MAX_ATTEMPTS and row.last_error == "HTTP 500"
    assert (await q.process(lab["maker"], rx.sender(), now=clock + timedelta(days=1)))[
        "claimed"] == 0


async def test_final_answers_blocked_targets_and_old_rows_are_not_retried(lab):
    now = utcnow()
    (gone,) = await _enqueue(lab, 1, now)
    await q.process(lab["maker"], Receiver(410).sender(), now=now)
    row = await _row(lab, gone)
    assert row.status == "failed" and row.attempts == 1 and row.last_error == "HTTP 410"

    (old,) = await _enqueue(lab, 1, now - q.MAX_AGE - timedelta(minutes=1))
    rx = Receiver(200)
    await q.process(lab["maker"], rx.sender(), now=now)
    row = await _row(lab, old)
    assert rx.seen == [] and row.status == "failed" and row.last_error.startswith("gave up")

    async with lab["maker"]() as s:
        dest = await s.get(AlertDestination, lab["dest"])
        dest.target = "https://10.0.0.1/x"  # a stored private address is re-checked
        await s.commit()
    (blocked,) = await _enqueue(lab, 1, now)
    await q.process(lab["maker"], rx.sender(), now=now)
    row = await _row(lab, blocked)
    assert rx.seen == [] and row.status == "failed" and row.last_error == "blocked: private"


async def test_a_paused_destination_fails_its_queued_rows(lab):
    (rid,) = await _enqueue(lab)
    async with lab["maker"]() as s:
        (await s.get(AlertDestination, lab["dest"])).enabled = False
        await s.commit()
    rx = Receiver(200)
    await q.process(lab["maker"], rx.sender())
    row = await _row(lab, rid)
    assert rx.seen == [] and row.status == "failed" and row.last_error == "destination paused"


# --------------------------------------------------------------------------
# Crashes, restarts, several workers
# --------------------------------------------------------------------------

async def test_a_crashed_workers_rows_are_reclaimed_after_the_lease(lab):
    now = utcnow()
    (rid,) = await _enqueue(lab, 1, now)
    async with lab["maker"]() as s:
        dead_token, ids = await q.claim(s, now)  # ... and the worker dies here
    assert ids == [rid]
    rx = Receiver(200)
    assert (await q.process(lab["maker"], rx.sender(), now=now + timedelta(minutes=1)))[
        "claimed"] == 0
    report = await q.process(lab["maker"], rx.sender(), now=now + q.LEASE + timedelta(seconds=1))
    assert report["done"] == 1 and len(rx.seen) == 1
    row = await _row(lab, rid)
    assert row.status == "done" and row.attempts == 1

    # The dead worker coming back late cannot overwrite the outcome.
    late = await q._finish(
        lab["maker"], rid, dead_token, utcnow(), dest=None, event={}, attempt=None,
        reason="late", rand=lambda: 0.5,
    )
    assert late == "lost" and (await _row(lab, rid)).status == "done"


async def test_two_workers_never_send_the_same_row(lab):
    rids = await _enqueue(lab, 12)
    _, maker_b = await _db_at(lab["path"])  # a second "replica": its own engine
    rx = Receiver(200, delay=0.02)
    a, b = await asyncio.gather(
        q.process(lab["maker"], rx.sender(), limit=8),
        q.process(maker_b, rx.sender(), limit=8),
    )
    rest = await q.process(lab["maker"], rx.sender())
    assert a["claimed"] + b["claimed"] + rest["claimed"] == 12
    ids = [r.headers["X-Fencepost-Delivery"] for r in rx.seen]
    assert len(ids) == 12 and len(set(ids)) == 12
    for rid in rids:
        assert (await _row(lab, rid)).status == "done"
    assert len(await _log(lab)) == 12


async def test_two_claims_at_once_split_the_rows(lab):
    await _enqueue(lab, 10)
    _, maker_b = await _db_at(lab["path"])

    async def claim(maker):
        async with maker() as s:
            return (await q.claim(s, utcnow(), 10))[1]

    a, b = await asyncio.gather(claim(lab["maker"]), claim(maker_b))
    assert len(a) + len(b) == 10 and not set(a) & set(b)


async def test_queued_rows_survive_a_restart(lab):
    now = utcnow()
    pending = await _enqueue(lab, 2, now)
    async with lab["maker"]() as s:
        await q.claim(s, now, 1)  # one row was in flight when the process died
    await lab["engine"].dispose()

    engine, maker = await _db_at(lab["path"])  # the restarted process
    try:
        rx = Receiver(200)
        first = await q.process(maker, rx.sender(), now=now + timedelta(seconds=1))
        assert first["done"] == 1  # the pending one at once ...
        later = await q.process(maker, rx.sender(), now=now + q.LEASE + timedelta(seconds=1))
        assert later["done"] == 1  # ... the in-flight one once its lease ran out
        async with maker() as s:
            assert {(await s.get(Row, rid)).status for rid in pending} == {"done"}
    finally:
        await engine.dispose()


# --------------------------------------------------------------------------
# Retention
# --------------------------------------------------------------------------

async def test_prune_drops_finished_rows_past_retention_only(lab):
    now = utcnow()
    async with lab["maker"]() as s:
        dest = await s.get(AlertDestination, lab["dest"])
        cases = {
            "old_done": ("done", now - q.KEEP_DONE - timedelta(hours=1)),
            "new_done": ("done", now - timedelta(hours=1)),
            "old_failed": ("failed", now - q.KEEP_FAILED - timedelta(hours=1)),
            "new_failed": ("failed", now - q.KEEP_DONE - timedelta(days=1)),
            "retrying": ("retrying", None),
            "pending": ("pending", None),
        }
        ids = {}
        for name, (status, finished) in cases.items():
            row = await q.enqueue(s, dest, _event(), now=now - timedelta(days=40))
            row.status, row.finished_at = status, finished
            ids[name] = row.id
        await s.commit()
    async with lab["maker"]() as s:
        assert await q.prune(s, now) == 2
    async with lab["maker"]() as s:
        left = set((await s.scalars(select(Row.id))).all())
    assert left == {ids[n] for n in ("new_done", "new_failed", "retrying", "pending")}


# --------------------------------------------------------------------------
# The worker loop
# --------------------------------------------------------------------------

async def test_worker_loop_drains_and_keeps_running_after_errors(lab, monkeypatch):
    await _enqueue(lab, 2)
    rx = Receiver(200)
    calls = {"n": 0}
    real = q.process

    async def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database went away")
        return await real(*args, **kwargs)

    monkeypatch.setattr(q, "process", flaky)
    task = asyncio.create_task(
        q.worker_loop(lab["maker"], rx.sender, SECRET, interval_seconds=0.01)
    )
    try:
        for _ in range(200):
            if len(rx.seen) == 2:
                break
            await asyncio.sleep(0.01)
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    assert len(rx.seen) == 2 and calls["n"] >= 2
