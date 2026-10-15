"""Blocked view API: counts + policy explanation, one-click family overrides.

Covers: demo fallback (no ClickHouse, never 500), ClickHouse-backed counts via
httpx.MockTransport, the WHY explanation (family_override / route / default),
the override round trip POST /blocked/action → /internal/v1/policies/{site},
unknown-family 422s, and the audit log.
"""

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.models import AuditLog
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.emailer import ConsoleEmailer

from .conftest import INTERNAL


@pytest.fixture
def open_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url="sqlite+aiosqlite://",
        secret_key="test-secret",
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


@pytest.fixture
async def open_app(open_settings):
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=open_settings, engine=engine)
    application.state.emailer = ConsoleEmailer()
    application.state.stripe = FakeStripe()
    application.state.notifier = RecordingNotifier()
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        demo_info = await seed_demo(session)
        await session.commit()
    application.state.demo_site_id = demo_info["site"]
    yield application
    await engine.dispose()


@pytest.fixture
async def open_client(open_app):
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _blocked_rows() -> list[dict]:
    return [
        {"family": "openai:gptbot", "blocked": 410, "limited": 0,
         "last_seen": "2026-10-14 11:59:30", "verified_share": 0.97},
        {"family": "raw:scrapy", "blocked": 0, "limited": 120,
         "last_seen": "2026-10-14 11:58:00", "verified_share": 0.0},
        {"family": "spoofed:openai:gptbot", "blocked": 55, "limited": 0,
         "last_seen": "2026-10-14 11:50:00", "verified_share": 0.0},
    ]


def _ch_handler(request: httpx.Request) -> httpx.Response:
    sql = request.content.decode()
    # Counts are sample-weighted: sumIf(sample_rate, ...), never countIf.
    if "sumIf(sample_rate, verdict = 'block') AS blocked" in sql:
        return httpx.Response(200, json={"data": _blocked_rows()})
    return httpx.Response(200, json={"data": []})


@pytest.fixture
async def ch_client(open_app):
    open_app.state.settings.clickhouse_url = "http://fencepost:fencepost@ch:8123/?database=fp"
    client = httpx.AsyncClient(transport=httpx.MockTransport(_ch_handler))
    open_app.state.clickhouse_client = client
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    await client.aclose()
    open_app.state.settings.clickhouse_url = None


FAMILY_KEYS = {
    "id", "operator", "name", "group", "source", "action",
    "blockedCount", "limitedCount", "lastSeen",
}


# --------------------------------------------------------------------------
# GET /blocked — demo fallback (no ClickHouse): never 500s, full shape
# --------------------------------------------------------------------------

async def test_blocked_demo_fallback_shape(open_client):
    resp = await open_client.get("/api/v1/blocked", params={"range": "24h"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["demo"] is True
    assert body["range"] == "24h"
    assert body["families"], "demo payload must list families"
    for fam in body["families"]:
        assert FAMILY_KEYS <= set(fam)
    assert isinstance(body["allowlist"], list)


async def test_blocked_demo_explains_the_seeded_policy(open_client):
    body = (await open_client.get("/api/v1/blocked")).json()
    by_id = {f["id"]: f for f in body["families"]}
    # Demo policy: ai_training blocked by default + /blog/* route rule;
    # route rules are the first non-override explanation.
    gptbot = by_id["openai:gptbot"]
    assert gptbot["action"] == "block"
    assert gptbot["source"] == "route:/blog/*"
    assert gptbot["operator"] == "OpenAI"
    # A spoofed family is unverified automation and never a family override.
    spoofed = by_id["spoofed:openai:gptbot"]
    assert spoofed["group"] == "unverified_automation"
    assert spoofed["source"] == "default"


async def test_blocked_rejects_bad_range(open_client):
    resp = await open_client.get("/api/v1/blocked", params={"range": "90d"})
    assert resp.status_code == 422


# --------------------------------------------------------------------------
# GET /blocked — ClickHouse-backed counts
# --------------------------------------------------------------------------

async def test_blocked_counts_from_clickhouse(ch_client):
    body = (await ch_client.get("/api/v1/blocked", params={"range": "24h"})).json()
    assert "demo" not in body
    by_id = {f["id"]: f for f in body["families"]}
    gptbot = by_id["openai:gptbot"]
    assert gptbot["blockedCount"] == 410
    assert gptbot["limitedCount"] == 0
    assert gptbot["lastSeen"] == "2026-10-14T11:59:30Z"
    assert gptbot["name"] == "GPTBot"
    assert gptbot["group"] == "ai_training"  # verified share 0.97 → catalog purpose
    assert gptbot["source"] == "route:/blog/*"
    scrapy = by_id["raw:scrapy"]
    assert scrapy["limitedCount"] == 120
    assert scrapy["group"] == "unverified_automation"
    assert scrapy["source"] == "default"
    assert scrapy["action"] == "limit"


async def test_blocked_falls_back_to_demo_on_clickhouse_error(open_app):
    open_app.state.settings.clickhouse_url = "http://fencepost:fencepost@ch:8123/?database=fp"
    boom = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(500, text="boom"))
    )
    open_app.state.clickhouse_client = boom
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.get("/api/v1/blocked")
    await boom.aclose()
    open_app.state.settings.clickhouse_url = None
    assert resp.status_code == 200
    assert resp.json()["demo"] is True


# --------------------------------------------------------------------------
# POST /blocked/action — override round trip
# --------------------------------------------------------------------------

async def test_blocked_action_sets_override_and_round_trips(open_client, open_app):
    site_id = open_app.state.demo_site_id

    resp = await open_client.post(
        "/api/v1/blocked/action", json={"family": "openai:gptbot", "action": "allow"}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["family"] == "openai:gptbot"
    assert body["version"] == 2  # seeded policy was v1
    assert body["familyActions"] == {"openai:gptbot": "allow"}

    # The decision API's policy endpoint now carries the override.
    internal = await open_client.get(f"/internal/v1/policies/{site_id}", headers=INTERNAL)
    assert internal.status_code == 200
    doc = internal.json()
    assert doc["version"] == 2
    assert doc["family_actions"] == {"openai:gptbot": "allow"}
    # The rest of the policy survived the round trip.
    assert doc["routes"][0]["pattern"] == "/blog/*"
    assert doc["default_actions"]["ai_training"] == "block"

    # The blocked view explains it as a family override now.
    view = (await open_client.get("/api/v1/blocked")).json()
    gptbot = next(f for f in view["families"] if f["id"] == "openai:gptbot")
    assert gptbot["source"] == "family_override"
    assert gptbot["action"] == "allow"

    # Audit log row was written.
    async with open_app.state.sessionmaker() as session:
        rows = (
            await session.scalars(
                select(AuditLog).where(AuditLog.action == "policy.family_override")
            )
        ).all()
    assert len(rows) == 1
    assert rows[0].diff_json["family"] == "openai:gptbot"
    assert rows[0].diff_json["action"] == "allow"


async def test_blocked_action_accepts_plain_slug_spelling(open_client, open_app):
    resp = await open_client.post(
        "/api/v1/blocked/action", json={"family": "GPTBot", "action": "block"}
    )
    assert resp.status_code == 200
    assert resp.json()["family"] == "openai:gptbot"


async def test_blocked_action_clear_removes_override(open_client, open_app):
    site_id = open_app.state.demo_site_id
    await open_client.post(
        "/api/v1/blocked/action", json={"family": "openai:gptbot", "action": "allow"}
    )
    resp = await open_client.post(
        "/api/v1/blocked/action", json={"family": "openai:gptbot", "action": "clear"}
    )
    assert resp.status_code == 200
    assert resp.json()["familyActions"] == {}
    doc = (
        await open_client.get(f"/internal/v1/policies/{site_id}", headers=INTERNAL)
    ).json()
    assert doc["family_actions"] == {}
    assert doc["version"] == 3


async def test_blocked_action_unknown_family_is_422_listing_valid_ids(open_client):
    resp = await open_client.post(
        "/api/v1/blocked/action", json={"family": "evilbot", "action": "block"}
    )
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert "unknown family" in detail["errors"][0]
    assert "openai:gptbot" in detail["valid_ids"]


async def test_blocked_action_rejects_bad_action(open_client):
    resp = await open_client.post(
        "/api/v1/blocked/action", json={"family": "openai:gptbot", "action": "tarpit"}
    )
    assert resp.status_code == 422  # only allow/block/limit/clear are one-click actions


# --------------------------------------------------------------------------
# Compiler-level entry points reject unknown families too
# --------------------------------------------------------------------------

async def test_dashboard_policy_put_validates_family_actions(open_client, open_app):
    site_id = open_app.state.demo_site_id
    resp = await open_client.put(
        "/api/v1/policy",
        json={
            "default_mode": "monitor",
            "default_actions": {"ai_training": "block"},
            "family_actions": {"martianbot": "block"},
            "routes": [],
            "allowlist": [],
        },
    )
    assert resp.status_code == 422
    assert any("unknown family" in e for e in resp.json()["detail"]["errors"])

    # Valid family ids compile and land in the internal policy document.
    resp = await open_client.put(
        "/api/v1/policy",
        json={
            "default_mode": "monitor",
            "default_actions": {"ai_training": "block"},
            "family_actions": {"claudebot": "limit"},
            "routes": [],
            "allowlist": [],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["family_actions"] == {"anthropic:claudebot": "limit"}
    doc = (
        await open_client.get(f"/internal/v1/policies/{site_id}", headers=INTERNAL)
    ).json()
    assert doc["family_actions"] == {"anthropic:claudebot": "limit"}


async def test_dashboard_policy_put_preserves_overrides_it_does_not_know(
    open_client, open_app
):
    """A policy save without family_actions must not wipe existing overrides."""
    await open_client.post(
        "/api/v1/blocked/action", json={"family": "openai:gptbot", "action": "allow"}
    )
    resp = await open_client.put(
        "/api/v1/policy",
        json={
            "default_mode": "monitor",
            "default_actions": {"ai_training": "block"},
            "routes": [],
            "allowlist": [],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["family_actions"] == {"openai:gptbot": "allow"}
