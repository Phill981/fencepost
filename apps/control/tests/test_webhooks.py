"""Generic webhook destinations and system alerts to every destination kind.

Covers signing (HMAC-SHA256 over ``timestamp.body``, replay window, the
previous secret during a rotation), the SSRF rules (address classes incl.
IPv6 and embedded IPv4, URL checks, connect-time resolution against DNS
rebinding, against a real local socket, redirects never followed), retries
with backoff, the delivery log and its pruning, the dashboard API (secret
shown once, rotate, test send, delivery log, roles), and the system scans
routed to Slack/webhooks in the owner's language while email keeps honouring
the per-user notification preferences.
"""

import asyncio
import json
import time
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base, utcnow
from fencepost_control.main import create_app
from fencepost_control.models import (
    AlertDestination,
    AlertRule,
    User,
    WebhookDelivery,
    WebhookOutbox,
)
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import notify_prefs, webhook_queue, webhooks
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.clickhouse import ClickHouse
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.lowconf import scan_low_confidence
from fencepost_control.services.webhooks import (
    GuardedTransport,
    WebhookSender,
    WebhookUrlError,
    check_url,
    is_public_address,
    sign,
    verify_signature,
)
from tests.conftest import add_member, login

SECRET = "test-secret"
PUBLIC = "93.184.216.34"


def make_settings(**overrides) -> Settings:
    base = dict(
        _env_file=None,
        environment="test",
        database_url="sqlite+aiosqlite://",
        secret_key=SECRET,
        internal_token="dev-internal-token",
        auto_create_db=False,
        enable_scheduler=False,
        resend_api_key=None,
        github_client_id=None,
        github_client_secret=None,
        stripe_secret_key=None,
        clickhouse_url=None,
        dashboard_url="https://app.example.com",
    )
    base.update(overrides)
    return Settings(**base)


def resolver_of(*answers: list[str]):
    """A resolver answering each call with the next list (the last one repeats)."""
    calls: list[str] = []

    async def resolve(host: str, port: int) -> list[str]:
        calls.append(host)
        return answers[min(len(calls), len(answers)) - 1]

    resolve.calls = calls  # type: ignore[attr-defined]
    return resolve


# --------------------------------------------------------------------------
# Signing
# --------------------------------------------------------------------------

def test_signature_round_trip_replay_window_and_tamper():
    body = b'{"schema":"fencepost.alert.v1"}'
    ts = str(int(time.time()))
    header = f"v1={sign('whsec_a', ts, body)}"
    assert verify_signature("whsec_a", ts, body, header)
    assert not verify_signature("whsec_b", ts, body, header)
    assert not verify_signature("whsec_a", ts, body + b" ", header)
    assert not verify_signature("whsec_a", str(int(ts) - 301), body, header)  # replayed
    assert not verify_signature("whsec_a", "nope", body, header)
    assert not verify_signature("whsec_a", ts, body, None)
    # The documented recipe, by hand.
    import hashlib
    import hmac as _hmac

    expected = _hmac.new(b"whsec_a", f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    assert header == f"v1={expected}"


def test_secret_is_encrypted_and_rotation_keeps_the_old_one_for_a_day():
    dest = AlertDestination(site_id="s", kind="webhook", target="https://h.example.com/")
    first = webhooks.set_secret(dest, SECRET)
    assert first.startswith("whsec_") and first not in (dest.secret_enc or "")
    assert webhooks.signing_secrets(dest, SECRET) == [first]
    assert webhooks.signing_secrets(dest, "another-key") == []  # sealed by SECRET_KEY
    now = utcnow()
    second = webhooks.set_secret(dest, SECRET, now)
    assert webhooks.signing_secrets(dest, SECRET, now) == [second, first]
    later = now + webhooks.ROTATE_GRACE + timedelta(seconds=1)
    assert webhooks.signing_secrets(dest, SECRET, later) == [second]
    header = webhooks.signature_header([second, first], "1", b"x")
    assert header.count("v1=") == 2
    assert verify_signature(first, "1", b"x", header, now=1)  # old receivers keep working
    assert verify_signature(second, "1", b"x", header, now=1)


# --------------------------------------------------------------------------
# SSRF: addresses, URLs, connect-time checks, redirects
# --------------------------------------------------------------------------

@pytest.mark.parametrize("addr", [
    "127.0.0.1", "127.1.2.3", "10.0.0.1", "172.16.5.4", "192.168.1.1", "169.254.169.254",
    "100.64.0.1", "0.0.0.0", "224.0.0.1", "255.255.255.255", "198.18.0.1", "192.0.2.1",
    "::1", "::", "fe80::1", "fe80::1%en0", "fc00::1", "fd12:3456::1", "ff02::1",
    "::ffff:127.0.0.1", "::ffff:10.0.0.1", "::ffff:169.254.169.254",
    "64:ff9b::7f00:1", "2002:7f00:1::1", "2001:0:4136:e378:8000:63bf:3fff:fdd2",
    "2001:db8::1", "not-an-ip",
])
def test_non_public_addresses_are_refused(addr):
    assert is_public_address(addr) is False


@pytest.mark.parametrize("addr", [
    "8.8.8.8", "1.1.1.1", PUBLIC, "2606:4700:4700::1111", "2a00:1450:4001:80b::200e",
    "::ffff:8.8.8.8", "64:ff9b::808:808",
])
def test_public_addresses_pass(addr):
    assert is_public_address(addr) is True


@pytest.mark.parametrize("url,reason", [
    ("http://hooks.example.com/x", "scheme"),
    ("ftp://hooks.example.com/x", "scheme"),
    ("https://user:pw@hooks.example.com/x", "credentials"),
    ("https://localhost/x", "private"),
    ("https://api.localhost/x", "private"),
    ("https://printer.local/x", "private"),
    ("https://db.internal/x", "private"),
    ("https://intranet/x", "private"),
    ("https://127.0.0.1/x", "private"),
    ("https://[::1]/x", "private"),
    ("https://[::ffff:10.0.0.1]/x", "private"),
    ("https://169.254.169.254/latest/meta-data", "private"),
    ("https://hooks.example.com:99999/x", "port"),
    ("https://", "host"),
    ("https://hooks.example.com/" + "a" * 600, "long"),
])
def test_url_checks(url, reason):
    with pytest.raises(WebhookUrlError) as exc:
        check_url(url)
    assert exc.value.reason == reason


def test_url_check_normalises_and_the_test_switch_lifts_the_rules():
    assert check_url(" https://hooks.example.com/in?x=1#frag ") == (
        "https://hooks.example.com/in?x=1"
    )
    assert check_url("https://hooks.example.com") == "https://hooks.example.com/"
    assert check_url("https://8.8.8.8:8443/x") == "https://8.8.8.8:8443/x"
    assert check_url("http://127.0.0.1:9000/hook", allow_private=True)
    with pytest.raises(WebhookUrlError):
        check_url("http://127.0.0.1:9000/hook")


async def test_any_private_answer_blocks_the_whole_host():
    with pytest.raises(WebhookUrlError) as exc:
        await webhooks.vetted_addresses(
            "hooks.example.com", 443, resolver_of(["8.8.8.8", "10.0.0.7"])
        )
    assert exc.value.reason == "private"
    with pytest.raises(WebhookUrlError) as exc:
        await webhooks.vetted_addresses("hooks.example.com", 443, resolver_of([]))
    assert exc.value.reason == "unresolvable"
    assert await webhooks.vetted_addresses(
        "hooks.example.com", 443, resolver_of([PUBLIC, "2606:4700::1"])
    ) == [PUBLIC, "2606:4700::1"]


async def test_dns_rebinding_is_caught_at_connect_time():
    """Public when the destination was saved, loopback when the request connects."""
    resolve = resolver_of([PUBLIC], ["127.0.0.1"])
    await webhooks.check_resolves("https://rebind.example.com/hook", resolve)  # passes
    async with httpx.AsyncClient(transport=GuardedTransport(resolve), trust_env=False) as c:
        with pytest.raises(httpx.ConnectError, match="blocked"):
            await c.post("https://rebind.example.com/hook", content=b"{}")
    assert resolve.calls == ["rebind.example.com", "rebind.example.com"]


@asynccontextmanager
async def local_receiver():
    """A real HTTP server on 127.0.0.1 recording every request it gets."""
    seen: list[bytes] = []

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        data = await reader.readuntil(b"\r\n\r\n")
        length = 0
        for line in data.decode().split("\r\n"):
            if line.lower().startswith("content-length:"):
                length = int(line.split(":", 1)[1])
        body = await reader.readexactly(length) if length else b""
        seen.append(data + body)
        writer.write(b"HTTP/1.1 204 No Content\r\nConnection: close\r\n\r\n")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        yield port, seen
    finally:
        server.close()
        await server.wait_closed()


async def test_guard_refuses_a_real_loopback_socket_and_the_switch_allows_it():
    async with local_receiver() as (port, seen):
        url = f"http://hooks.example.test:{port}/hook"
        resolve = resolver_of(["127.0.0.1"])
        async with httpx.AsyncClient(transport=GuardedTransport(resolve), trust_env=False) as c:
            with pytest.raises(httpx.ConnectError):
                await c.post(url, content=b"{}")
        assert seen == []  # never connected
        allowed = GuardedTransport(resolve, allow_private=True)
        async with httpx.AsyncClient(transport=allowed, trust_env=False) as c:
            resp = await c.post(url, content=b'{"a":1}')
        assert resp.status_code == 204 and len(seen) == 1
        assert b"Host: hooks.example.test" in seen[0]  # the name, not the vetted IP


def _dest(url: str = "https://hooks.example.com/in") -> AlertDestination:
    dest = AlertDestination(id="dst_t", site_id="s", kind="webhook", target=url)
    webhooks.set_secret(dest, SECRET)
    return dest


def _event() -> dict:
    return webhooks.build_event(
        event_type="alert.fired", kind="spike", site_id="s", site_name="S", title="T",
        summary="x", data={"decisions": 5}, locale="en", dashboard_link=None, fired_at=None,
    )


def sender_with(answers: list, sleeps: list[float] | None = None) -> tuple[WebhookSender, list]:
    seen: list[httpx.Request] = []
    queue = list(answers)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        nxt = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    async def fake_sleep(s: float) -> None:
        if sleeps is not None:
            sleeps.append(s)

    sender = WebhookSender(
        make_settings(), transport=httpx.MockTransport(handler), sleep=fake_sleep
    )
    return sender, seen


async def test_redirects_are_never_followed():
    sender, seen = sender_with(
        [httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data"})]
    )
    attempts = await sender.deliver(None, _dest(), _event())
    assert len(seen) == 1 and len(attempts) == 1
    assert attempts[0].ok is False and attempts[0].status_code == 302
    assert "redirects are not followed" in attempts[0].error


async def test_retries_with_backoff_on_5xx_429_and_network_errors_only():
    sleeps: list[float] = []
    sender, seen = sender_with(
        [httpx.Response(500), httpx.Response(429), httpx.Response(200)], sleeps
    )
    attempts = await sender.deliver(None, _dest(), _event())
    assert [a.status_code for a in attempts] == [500, 429, 200] and attempts[-1].ok
    assert sleeps == list(webhooks.RETRY_DELAYS)
    ids = {r.headers["X-Fencepost-Delivery"] for r in seen}
    assert len(ids) == 1  # one event id across retries, for receiver-side dedupe

    sleeps.clear()
    sender, seen = sender_with([httpx.Response(400)], sleeps)
    attempts = await sender.deliver(None, _dest(), _event())
    assert len(attempts) == 1 and sleeps == []  # a 4xx is final

    sender, seen = sender_with([httpx.ConnectTimeout("slow")], sleeps)
    attempts = await sender.deliver(None, _dest(), _event())
    assert len(attempts) == 3 and all(a.error == "timeout" for a in attempts)

    sender, seen = sender_with([httpx.Response(503)], sleeps)
    assert len(await sender.deliver(None, _dest(), _event(), retry=False)) == 1


async def test_blocked_targets_are_not_retried():
    resolve = resolver_of(["10.1.2.3"])
    sender = WebhookSender(make_settings(), resolver=resolve, sleep=lambda s: asyncio.sleep(0))
    attempts = await sender.deliver(None, _dest(), _event())
    assert len(attempts) == 1 and attempts[0].error.startswith("blocked")
    stored = await sender.deliver(None, _dest("https://10.0.0.1/x"), _event())
    assert stored[0].error == "blocked: private"  # a stored URL is re-checked too


async def test_request_shape_headers_and_signature():
    sender, seen = sender_with([httpx.Response(204)])
    dest = _dest()
    event = _event()
    await sender.deliver(None, dest, event)
    req = seen[0]
    assert req.method == "POST" and req.headers["Content-Type"] == "application/json"
    assert req.headers["User-Agent"] == webhooks.USER_AGENT
    assert req.headers["X-Fencepost-Event"] == "alert.fired"
    assert req.headers["X-Fencepost-Delivery"] == event["id"]
    secret = webhooks.signing_secrets(dest, SECRET)[0]
    assert verify_signature(
        secret, req.headers["X-Fencepost-Timestamp"], req.content,
        req.headers["X-Fencepost-Signature"],
    )
    body = json.loads(req.content)
    assert body["schema"] == "fencepost.alert.v1" and body["type"] == "alert.fired"
    assert set(body["alert"]) == {
        "kind", "title", "summary", "fired_at", "site", "dashboard_url", "data"
    }
    assert body["alert"]["data"] == {"decisions": 5}


# --------------------------------------------------------------------------
# Dashboard API
# --------------------------------------------------------------------------

@asynccontextmanager
async def user_client(app, email: str):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        await login(c, app, email)
        yield c


@pytest.fixture
async def api(app, client, session_user, site):
    app.state.alert_emailer = ConsoleEmailer()
    app.state.notifier = RecordingNotifier()
    app.state.notifier.webhooks.resolver = resolver_of([PUBLIC])
    return {"q": f"?site={site['id']}", "owner": client, "site": site}


async def add_webhook(api, url="https://hooks.example.com/fencepost?token=abc"):
    resp = await api["owner"].post(f"/api/v1/alerts/destinations{api['q']}",
                                   json={"kind": "webhook", "target": url, "label": "Ops"})
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_webhook_create_shows_the_secret_once_and_masks_the_url(app, api):
    created = await add_webhook(api)
    assert created["secret"].startswith("whsec_")
    assert created["target"] == "hooks.example.com/fencepost?…"  # the query may hold a token
    listed = (await api["owner"].get(f"/api/v1/alerts/destinations{api['q']}")).json()
    assert "secret" not in listed[0] and "abc" not in json.dumps(listed)
    async with app.state.sessionmaker() as s:
        row = await s.get(AlertDestination, created["id"])
        assert created["secret"] not in row.secret_enc

    for url, code in (
        ("http://hooks.example.com/x", "webhook_https"),
        ("https://10.0.0.5/x", "webhook_private"),
        ("https://u:p@hooks.example.com/x", "webhook_credentials"),
    ):
        bad = await api["owner"].post(f"/api/v1/alerts/destinations{api['q']}",
                                      json={"kind": "webhook", "target": url})
        assert bad.status_code == 422 and bad.json()["code"] == code, url

    app.state.notifier.webhooks.resolver = resolver_of(["fd00::5"])
    rebound = await api["owner"].post(f"/api/v1/alerts/destinations{api['q']}",
                                      json={"kind": "webhook", "target": "https://in.example.org/"})
    assert rebound.status_code == 422 and rebound.json()["code"] == "webhook_private"


async def test_test_send_rotate_and_delivery_log(app, api):
    created = await add_webhook(api)
    did, q, owner = created["id"], api["q"], api["owner"]
    sent = await owner.post(f"/api/v1/alerts/destinations/{did}/test{q}")
    assert sent.status_code == 200, sent.text
    assert sent.json()["kind"] == "webhook" and sent.json()["console"] is False
    req = app.state.notifier.webhook[-1]
    assert str(req.url) == "https://hooks.example.com/fencepost?token=abc"
    assert verify_signature(created["secret"], req.headers["X-Fencepost-Timestamp"],
                            req.content, req.headers["X-Fencepost-Signature"])
    body = json.loads(req.content)
    assert body["type"] == "alert.test" and body["alert"]["kind"] == "test"
    assert body["alert"]["site"]["id"] == api["site"]["id"]

    rotated = await owner.post(f"/api/v1/alerts/destinations/{did}/rotate-secret{q}")
    assert rotated.status_code == 200
    new = rotated.json()["secret"]
    assert new != created["secret"] and rotated.json()["previousValidUntil"]
    await owner.post(f"/api/v1/alerts/destinations/{did}/test{q}")
    req = app.state.notifier.webhook[-1]
    for secret in (new, created["secret"]):  # both verify during the grace day
        assert verify_signature(secret, req.headers["X-Fencepost-Timestamp"], req.content,
                                req.headers["X-Fencepost-Signature"])

    log = (await owner.get(f"/api/v1/alerts/destinations/{did}/deliveries{q}")).json()
    assert len(log) == 2 and all(e["ok"] and e["statusCode"] == 200 for e in log)
    assert log[0]["eventType"] == "alert.test" and log[0]["attempt"] == 1

    def refuse(request):
        return httpx.Response(410, text="gone")

    app.state.notifier.webhooks._transport = httpx.MockTransport(refuse)
    failed = await owner.post(f"/api/v1/alerts/destinations/{did}/test{q}")
    assert failed.status_code == 502 and "HTTP 410" in failed.json()["detail"]
    log = (await owner.get(f"/api/v1/alerts/destinations/{did}/deliveries{q}")).json()
    assert log[0]["ok"] is False and log[0]["statusCode"] == 410  # kept despite the 502

    email = await owner.post(f"/api/v1/alerts/destinations{q}",
                             json={"kind": "email", "target": "ops@example.com"})
    nosecret = await owner.post(
        f"/api/v1/alerts/destinations/{email.json()['id']}/rotate-secret{q}"
    )
    assert nosecret.status_code == 422 and nosecret.json()["code"] == "webhook_no_secret"

    assert (await owner.delete(f"/api/v1/alerts/destinations/{did}{q}")).status_code == 204
    async with app.state.sessionmaker() as s:
        assert (await s.scalars(select(WebhookDelivery))).all() == []


async def test_delivery_log_keeps_the_last_attempts_only(app, api):
    created = await add_webhook(api)
    async with app.state.sessionmaker() as s:
        dest = await s.get(AlertDestination, created["id"])
        attempts = [webhooks.Attempt(1, True, 200, None, 1, False)]
        for _ in range(webhooks.LOG_KEEP + 5):
            await webhooks.log_attempts(s, dest, _event(), attempts)
        await s.commit()
        assert len(await webhooks.recent_deliveries(s, dest.id, 1000)) == webhooks.LOG_KEEP


async def test_delivery_log_shows_the_queue_state_of_each_event(app, api):
    created = await add_webhook(api)
    did, q = created["id"], api["q"]
    answers = {"n": 0}

    def flaky(request):
        answers["n"] += 1
        return httpx.Response(503 if answers["n"] == 1 else 200)

    sender = WebhookSender(make_settings(), transport=httpx.MockTransport(flaky))
    gone = WebhookSender(make_settings(), transport=httpx.MockTransport(
        lambda r: httpx.Response(410)))
    now = utcnow()
    async with app.state.sessionmaker() as s:
        dest = await s.get(AlertDestination, did)
        failed = await webhook_queue.enqueue(s, dest, _event(), now=now - timedelta(minutes=3))
        await s.commit()
    await webhook_queue.process(app.state.sessionmaker, gone, now=now - timedelta(minutes=3))
    async with app.state.sessionmaker() as s:
        dest = await s.get(AlertDestination, did)
        retried = await webhook_queue.enqueue(s, dest, _event(), now=now - timedelta(minutes=2))
        await s.commit()
    await webhook_queue.process(app.state.sessionmaker, sender, now=now - timedelta(minutes=2))
    async with app.state.sessionmaker() as s:
        dest = await s.get(AlertDestination, did)
        pending = await webhook_queue.enqueue(s, dest, _event(), now=now + timedelta(minutes=5))
        await s.commit()

    log = (await api["owner"].get(f"/api/v1/alerts/destinations/{did}/deliveries{q}")).json()
    assert [(e["eventId"], e["attempt"], e["state"]) for e in log] == [
        (pending.event_id, 0, "pending"),
        (retried.event_id, 1, "retrying"),
        (failed.event_id, 1, "failed"),
    ]
    by_state = {e["state"]: e for e in log}
    assert by_state["pending"]["eventId"] == pending.event_id
    assert by_state["pending"]["attempt"] == 0 and by_state["pending"]["nextAttemptAt"]
    assert by_state["retrying"]["eventId"] == retried.event_id
    assert by_state["retrying"]["statusCode"] == 503 and by_state["retrying"]["nextAttemptAt"]
    assert by_state["failed"]["eventId"] == failed.event_id
    assert by_state["failed"]["statusCode"] == 410 and by_state["failed"]["nextAttemptAt"] is None

    await webhook_queue.process(app.state.sessionmaker, sender, now=now + timedelta(minutes=1))
    log = (await api["owner"].get(f"/api/v1/alerts/destinations/{did}/deliveries{q}")).json()
    mine = [(e["attempt"], e["state"]) for e in log if e["eventId"] == retried.event_id]
    assert mine == [(2, "delivered"), (1, "retried")]

    sent = await api["owner"].post(f"/api/v1/alerts/destinations/{did}/test{q}")
    assert sent.status_code == 200  # test sends stay synchronous: logged, never queued
    log = (await api["owner"].get(f"/api/v1/alerts/destinations/{did}/deliveries{q}")).json()
    test = next(e for e in log if e["eventType"] == "alert.test")
    assert test["state"] == "delivered" and test["attempt"] == 1
    async with app.state.sessionmaker() as s:
        rows = (await s.scalars(select(WebhookOutbox))).all()
        assert {r.event_type for r in rows} == {"alert.fired"}

    assert (await api["owner"].delete(f"/api/v1/alerts/destinations/{did}{q}")).status_code == 204
    async with app.state.sessionmaker() as s:
        assert (await s.scalars(select(WebhookOutbox))).all() == []


async def test_members_cannot_rotate_or_test(app, api):
    created = await add_webhook(api)
    await add_member(api["owner"], api['site']['org_id'], "viewer@example.com", "member")
    async with user_client(app, "viewer@example.com") as member:
        q = api["q"]
        rot = await member.post(f"/api/v1/alerts/destinations/{created['id']}/rotate-secret{q}")
        assert rot.status_code == 403
        log = await member.get(f"/api/v1/alerts/destinations/{created['id']}/deliveries{q}")
        assert log.status_code == 200  # reading is open to members, like the rest


async def test_webhooks_are_plan_gated_like_other_destinations(app, api):
    from fencepost_control.models import Org

    async with app.state.sessionmaker() as s:
        org = await s.get(Org, api["site"]["org_id"])
        org.plan, org.trial_ends_at = "free", None
        await s.commit()
    resp = await api["owner"].post(f"/api/v1/alerts/destinations{api['q']}",
                                   json={"kind": "webhook", "target": "https://h.example.com/"})
    assert resp.status_code == 402


# --------------------------------------------------------------------------
# System alerts to every destination kind
# --------------------------------------------------------------------------

@pytest.fixture
async def lab():
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=make_settings(), engine=engine)
    application.state.stripe = FakeStripe()
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        info = await seed_demo(session, "lab-owner@example.com")
        await session.commit()
    application.state.demo_site_id = info["site"]
    yield application
    await engine.dispose()


def fake_clickhouse(rows: list[dict]) -> ClickHouse:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": rows}))
    )
    return ClickHouse("http://fencepost:fencepost@ch:8123/?database=fp", client=client)


ROWS = [{"family": "anthropic:claudebot", "route": "/blog/*", "c": 80, "sample": "req_1"}]
HOOK = "https://hooks.slack.com/services/T000/B000/XXXXsecretABCD"


async def route_lowconf(lab, *, owner: bool, locale: str | None = None) -> dict:
    sid = lab.state.demo_site_id
    async with lab.state.sessionmaker() as s:
        if locale:
            user = await s.scalar(select(User).where(User.email == "lab-owner@example.com"))
            user.locale = locale
        slack = AlertDestination(site_id=sid, kind="slack", target=HOOK)
        hook = AlertDestination(site_id=sid, kind="webhook", target="https://in.example.com/fp")
        secret = webhooks.set_secret(hook, SECRET)
        s.add_all([slack, hook])
        await s.flush()
        entries = [{"destination_id": slack.id}, {"destination_id": hook.id}]
        s.add(AlertRule(site_id=sid, kind="low_confidence", threshold=None, enabled=True,
                        destinations=([{"owner": True}] if owner else []) + entries))
        await s.commit()
    return {"secret": secret}


async def test_system_alert_goes_to_slack_and_webhook_in_the_owners_language(lab):
    info = await route_lowconf(lab, owner=False, locale="de")
    emailer, notifier = ConsoleEmailer(), RecordingNotifier(make_settings())
    async with lab.state.sessionmaker() as s:
        fired = await scan_low_confidence(
            s, fake_clickhouse(ROWS), emailer, make_settings(lowconf_min=50), notifier=notifier
        )
        await s.commit()
    assert len(fired) == 1
    assert notifier.webhook == []  # queued with the alert, not posted inline
    await webhook_queue.process(lab.state.sessionmaker, notifier.webhooks)
    assert emailer.sent == []  # the owner is not among this rule's targets
    msg = notifier.slack[0]
    assert msg["url"] == HOOK
    blocks = msg["payload"]["blocks"]
    assert blocks[0]["text"]["text"] == "Fencepost: Unsicherer Traffic"
    assert "Anfragen pro Stunde im unsicheren Bereich" in blocks[1]["text"]["text"]
    buttons = [b["text"]["text"] for b in blocks[-1]["elements"]]
    assert buttons == ["anthropic:claudebot blockieren", "anthropic:claudebot zulassen",
                       "In Fencepost öffnen"]
    assert msg["text"].startswith("[Fencepost] Unsicherer Traffic auf Demo Site:")

    req = notifier.webhook[0]
    assert verify_signature(info["secret"], req.headers["X-Fencepost-Timestamp"], req.content,
                            req.headers["X-Fencepost-Signature"])
    body = json.loads(req.content)
    assert body["locale"] == "de" and body["alert"]["kind"] == "low_confidence"
    assert body["alert"]["data"]["family"] == "anthropic:claudebot"
    assert body["alert"]["data"]["sample_request_id"] == "req_1"
    assert fired[0].payload["delivered"] == [
        "slack:hooks.slack.com/services/…ABCD", "webhook:in.example.com/fp"
    ]


async def test_owner_email_respects_preferences_while_slack_still_fires(lab):
    await route_lowconf(lab, owner=True)
    async with lab.state.sessionmaker() as s:
        owner = await s.scalar(select(User).where(User.email == "lab-owner@example.com"))
        await notify_prefs.set_preferences(s, owner.id, {"low_confidence": False})
        await s.commit()
    from fencepost_control.api.unsubscribe import suppression_check
    from fencepost_control.services.emailer import NotificationEmailer

    inner = ConsoleEmailer()
    emailer = NotificationEmailer(
        inner, lambda e: "https://c.example/u", suppression_check(lab.state.sessionmaker)
    )
    notifier = RecordingNotifier(make_settings())
    async with lab.state.sessionmaker() as s:
        await scan_low_confidence(
            s, fake_clickhouse(ROWS), emailer, make_settings(lowconf_min=50), notifier=notifier
        )
        await s.commit()
    await webhook_queue.process(lab.state.sessionmaker, notifier.webhooks)
    assert inner.sent == []  # the owner switched this kind off
    assert len(notifier.slack) == 1 and len(notifier.webhook) == 1
    assert notifier.slack[0]["payload"]["blocks"][0]["text"]["text"] == "Fencepost: Unsure traffic"


async def test_rules_without_entries_still_email_only_the_owner(lab):
    emailer, notifier = ConsoleEmailer(), RecordingNotifier(make_settings())
    async with lab.state.sessionmaker() as s:
        await scan_low_confidence(
            s, fake_clickhouse(ROWS), emailer, make_settings(lowconf_min=50), notifier=notifier
        )
        await s.commit()
    assert [m["to"] for m in emailer.sent] == ["lab-owner@example.com"]
    assert notifier.slack == [] and notifier.webhook == []


def test_settings_refuse_the_private_switch_outside_test():
    with pytest.raises(RuntimeError, match="FENCEPOST_WEBHOOK_ALLOW_PRIVATE"):
        create_app(settings=make_settings(
            environment="production", webhook_allow_private=True,
            secret_key="x" * 40, internal_token="y" * 40, jwt_secret="z" * 40,
        ))


def test_site_local_ipv6_is_not_public():
    from fencepost_control.services import radar
    from fencepost_control.services.webhooks import is_public_address

    for addr in ("fec0::1", "feff:ffff::1"):
        assert is_public_address(addr) is False
        assert radar.is_public_address(addr) is False
    assert is_public_address("2606:4700::1111") is True
