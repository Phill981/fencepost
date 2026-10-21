"""Low-confidence flow: band query, threshold gating, tokens, action links, alerts.

Email delivery is asserted via the capturing ConsoleEmailer — no real mail is
ever sent in tests (or in dev: FENCEPOST_RESEND_API_KEY / FENCEPOST_ALERT_FROM
stay empty, which selects the console path).
"""

from urllib.parse import urlencode

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.api.unsubscribe import suppression_check
from fencepost_control.config import Settings
from fencepost_control.db import Base, utcnow
from fencepost_control.main import create_app
from fencepost_control.models import AlertEvent, AlertRule, AuditLog, User
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import notify_prefs
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.clickhouse import ClickHouse
from fencepost_control.services.emailer import (
    ConsoleEmailer,
    NotificationEmailer,
    ResendEmailer,
    make_alert_emailer,
)
from fencepost_control.services.jobs import run_hourly_tasks
from fencepost_control.services.lowconf import (
    UNSURE_MAX,
    UNSURE_MIN,
    read_action_token,
    scan_low_confidence,
    sign_action_token,
    unsure_band_groups,
)

from .conftest import INTERNAL

SECRET = "test-secret"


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
        open_dashboard=True,
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
async def app():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=make_settings(), engine=engine)
    application.state.emailer = ConsoleEmailer()
    application.state.alert_emailer = ConsoleEmailer()
    application.state.stripe = FakeStripe()
    application.state.notifier = RecordingNotifier()
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        demo_info = await seed_demo(session, "lab-owner@example.com")
        await session.commit()
    application.state.demo_site_id = demo_info["site"]
    yield application
    await engine.dispose()


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def fake_clickhouse(rows: list[dict], captured: list[httpx.Request] | None = None) -> ClickHouse:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        return httpx.Response(200, json={"data": rows})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ClickHouse("http://fencepost:fencepost@ch:8123/?database=fp", client=client)


# --------------------------------------------------------------------------
# Tokens: sign / verify / expiry / tamper
# --------------------------------------------------------------------------

def test_token_round_trip():
    token = sign_action_token(SECRET, "site_1", "openai:gptbot", "block")
    payload = read_action_token(SECRET, token)
    assert payload == {"site": "site_1", "family": "openai:gptbot", "action": "block"}


def test_token_expiry():
    token = sign_action_token(SECRET, "site_1", "openai:gptbot", "block")
    assert read_action_token(SECRET, token, max_age=-1) is None  # older than allowed


def test_token_tamper_and_wrong_secret():
    token = sign_action_token(SECRET, "site_1", "openai:gptbot", "block")
    flipped = token[:-2] + ("aa" if not token.endswith("aa") else "bb")
    assert read_action_token(SECRET, flipped) is None
    assert read_action_token("other-secret", token) is None
    assert read_action_token(SECRET, "garbage") is None


# --------------------------------------------------------------------------
# Band query windowing
# --------------------------------------------------------------------------

async def test_unsure_band_query_windows_the_last_hour():
    captured: list[httpx.Request] = []
    ch = fake_clickhouse(
        [{"family": "anthropic:claudebot", "route": "/blog/*", "c": 80, "sample": "req_1"}],
        captured,
    )
    now = utcnow().replace(microsecond=0)
    groups = await unsure_band_groups(ch, "site_x", now)

    assert len(captured) == 1
    req = captured[0]
    sql = req.content.decode()
    assert f"score >= {UNSURE_MIN} AND score < {UNSURE_MAX}" in sql
    assert "mode = 'enforce'" in sql
    assert "GROUP BY family, route" in sql
    assert req.url.params["param_site"] == "site_x"
    frm = req.url.params["param_from"]
    to = req.url.params["param_to"]
    assert to == now.strftime("%Y-%m-%d %H:%M:%S")
    assert frm == (now.replace(microsecond=0) - __import__("datetime").timedelta(hours=1)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    assert groups == [
        {"family": "anthropic:claudebot", "route": "/blog/*", "count": 80, "sample": "req_1"}
    ]


# --------------------------------------------------------------------------
# Scan: threshold gating, email capture, alert_events
# --------------------------------------------------------------------------

async def test_scan_threshold_gating_and_email_capture(app):
    rows = [
        {"family": "anthropic:claudebot", "route": "/blog/*", "c": 80, "sample": "req_123"},
        {"family": "openai:gptbot", "route": "/docs/*", "c": 49, "sample": "req_456"},  # below
        {"family": "spoofed:openai:gptbot", "route": "/", "c": 500, "sample": "req_789"},  # spoofed
        {"family": "unknown", "route": "/", "c": 400, "sample": "req_000"},  # not overridable
    ]
    emailer = ConsoleEmailer()
    settings = make_settings(lowconf_min=50)
    async with app.state.sessionmaker() as session:
        fired = await scan_low_confidence(session, fake_clickhouse(rows), emailer, settings)
        await session.commit()

    # Only the claudebot group qualifies: >= threshold and overridable.
    assert len(fired) == 1
    assert len(emailer.sent) == 1
    msg = emailer.sent[0]
    assert msg["to"] == "lab-owner@example.com"  # the seeded org owner
    assert msg["kind"] == "low_confidence"  # what notification preferences filter on
    assert "anthropic:claudebot" in msg["subject"]
    body = msg["body"]
    assert "80" in body and "/blog/*" in body and "req_123" in body
    assert body.count("/actions/low-confidence?token=") == 2  # block + allow links
    assert "Block anthropic:claudebot site-wide:" in body
    assert "Allow anthropic:claudebot site-wide:" in body

    # Both links verify and carry the right payloads.
    tokens = [
        line.strip().split("token=", 1)[1]
        for line in body.splitlines()
        if "token=" in line
    ]
    payloads = [read_action_token(SECRET, t) for t in tokens]
    assert {p["action"] for p in payloads} == {"block", "allow"}
    assert all(p["family"] == "anthropic:claudebot" for p in payloads)

    # alert_events row (kind low_confidence) hangs off the per-site system rule.
    async with app.state.sessionmaker() as session:
        events = (
            await session.scalars(select(AlertEvent).where(AlertEvent.kind == "low_confidence"))
        ).all()
        assert len(events) == 1
        event = events[0]
        assert event.payload["family"] == "anthropic:claudebot"
        assert event.payload["count"] == 80
        assert event.payload["sample_request_id"] == "req_123"
        rule = await session.get(AlertRule, event.rule_id)
        assert rule.kind == "low_confidence"
        assert rule.enabled is True  # on; evaluate_alerts skips system kinds


async def test_scan_without_clickhouse_is_a_noop(app):
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as session:
        fired = await scan_low_confidence(session, None, emailer, make_settings())
    assert fired == []
    assert emailer.sent == []


async def test_run_hourly_tasks_reports_fired_count(app):
    rows = [{"family": "anthropic:claudebot", "route": "/blog/*", "c": 99, "sample": "r"}]
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as session:
        report = await run_hourly_tasks(
            session, fake_clickhouse(rows), emailer, make_settings(lowconf_min=50)
        )
    assert report["low_confidence_alerts"] == 1
    assert len(emailer.sent) == 1


async def test_lowconf_threshold_env_default():
    assert make_settings().lowconf_min == 50


def test_alert_emailer_stays_console_until_both_envs_set():
    # Default (both empty) → console path, nothing can ever be sent.
    assert isinstance(make_alert_emailer(make_settings()), ConsoleEmailer)
    # Resend key alone is NOT enough — alert_from must be set too.
    assert isinstance(
        make_alert_emailer(make_settings(resend_api_key="re_123")), ConsoleEmailer
    )
    assert isinstance(
        make_alert_emailer(make_settings(alert_from="alerts@example.com")), ConsoleEmailer
    )
    emailer = make_alert_emailer(
        make_settings(resend_api_key="re_123", alert_from="alerts@example.com")
    )
    assert isinstance(emailer, ResendEmailer)
    assert emailer.email_from == "alerts@example.com"


# --------------------------------------------------------------------------
# Action links: GET /actions/low-confidence (confirm) + POST (apply)
# --------------------------------------------------------------------------


async def _apply(client, token: str):
    return await client.post(
        "/actions/low-confidence", content=urlencode({"token": token}),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )


async def test_opening_the_link_only_asks(app, client):
    """Mail scanners and link previews GET every link: that must change nothing."""
    site_id = app.state.demo_site_id
    token = sign_action_token(SECRET, site_id, "openai:gptbot", "block")
    for _ in range(2):
        resp = await client.get("/actions/low-confidence", params={"token": token})
        assert resp.status_code == 200
        assert "<form method='post' action='/actions/low-confidence'>" in resp.text
        assert "Block openai:gptbot?" in resp.text
    doc = (await client.get(f"/internal/v1/policies/{site_id}", headers=INTERNAL)).json()
    assert doc["family_actions"] == {}


async def test_action_link_applies_override_and_audits(app, client):
    site_id = app.state.demo_site_id
    token = sign_action_token(SECRET, site_id, "openai:gptbot", "block")

    resp = await _apply(client, token)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    page = resp.text
    assert "openai:gptbot" in page and "blocked" in page
    assert "<script" not in page and "http" not in page.split("</title>")[1].split("href")[0]

    # The override reached the compiled policy the decision API fetches.
    doc = (await client.get(f"/internal/v1/policies/{site_id}", headers=INTERNAL)).json()
    assert doc["family_actions"] == {"openai:gptbot": "block"}
    assert doc["version"] == 2

    async with app.state.sessionmaker() as session:
        rows = (
            await session.scalars(
                select(AuditLog).where(AuditLog.action == "policy.family_override")
            )
        ).all()
    assert len(rows) == 1
    assert rows[0].diff_json == {
        "family": "openai:gptbot", "action": "block", "version": 2, "via": "email-link",
    }
    assert rows[0].actor == "low-confidence-link"


async def test_action_link_allow(app, client):
    site_id = app.state.demo_site_id
    token = sign_action_token(SECRET, site_id, "anthropic:claudebot", "allow")
    resp = await _apply(client, token)
    assert resp.status_code == 200
    assert "allowed" in resp.text
    doc = (await client.get(f"/internal/v1/policies/{site_id}", headers=INTERNAL)).json()
    assert doc["family_actions"] == {"anthropic:claudebot": "allow"}


async def test_action_link_rejects_tampered_token(app, client):
    token = sign_action_token(SECRET, app.state.demo_site_id, "openai:gptbot", "block")
    resp = await _apply(client, token + "x")
    assert resp.status_code == 400
    assert "no longer valid" in resp.text
    # Nothing was applied.
    doc = await client.get(
        f"/internal/v1/policies/{app.state.demo_site_id}", headers=INTERNAL
    )
    assert doc.json()["family_actions"] == {}


async def test_action_link_unknown_site_is_404(client):
    token = sign_action_token(SECRET, "site_gone", "openai:gptbot", "block")
    resp = await client.get("/actions/low-confidence", params={"token": token})
    assert resp.status_code == 404


async def test_action_link_unknown_family_is_422(app, client):
    token = sign_action_token(SECRET, app.state.demo_site_id, "martianbot", "block")
    resp = await _apply(client, token)
    assert resp.status_code == 422


async def test_paused_rule_skips_the_scan_and_threshold_overrides_the_default(app, client):
    rows = [{"family": "anthropic:claudebot", "route": "/blog/*", "c": 80, "sample": "r"}]
    settings = make_settings(lowconf_min=50)

    # Paused from the dashboard (the virtual system rule id creates the row).
    resp = await client.patch("/api/v1/alerts/rules/sys_low_confidence", json={"enabled": False})
    assert resp.status_code == 200, resp.text
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as session:
        assert await scan_low_confidence(session, fake_clickhouse(rows), emailer, settings) == []
    assert emailer.sent == []

    # Back on with a per-site threshold above the 80 requests/hour: still quiet.
    resp = await client.patch(
        "/api/v1/alerts/rules/sys_low_confidence", json={"enabled": True, "threshold": 100}
    )
    assert resp.json()["thresholdValue"] == 100
    async with app.state.sessionmaker() as session:
        assert await scan_low_confidence(session, fake_clickhouse(rows), emailer, settings) == []

    # Threshold below the count fires, and the event records the effective threshold.
    await client.patch("/api/v1/alerts/rules/sys_low_confidence", json={"threshold": 60})
    async with app.state.sessionmaker() as session:
        fired = await scan_low_confidence(session, fake_clickhouse(rows), emailer, settings)
        await session.commit()
    assert len(fired) == 1 and fired[0].payload["threshold"] == 60
    assert len(emailer.sent) == 1


async def test_a_kind_the_owner_turned_off_is_not_sent(app):
    rows = [{"family": "anthropic:claudebot", "route": "/blog/*", "c": 80, "sample": "req_123"}]
    inner = ConsoleEmailer()
    emailer = NotificationEmailer(
        inner, lambda e: "https://c.example/u", suppression_check(app.state.sessionmaker)
    )
    async with app.state.sessionmaker() as session:
        owner = await session.scalar(select(User).where(User.email == "lab-owner@example.com"))
        await notify_prefs.set_preferences(session, owner.id, {"low_confidence": False})
        await session.commit()
        fired = await scan_low_confidence(session, fake_clickhouse(rows), emailer, make_settings())
        await session.commit()
    assert len(fired) == 1  # the scan ran and fired; only the email was held back
    assert inner.sent == []
