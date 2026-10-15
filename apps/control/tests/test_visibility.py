"""AI visibility API: AI search/agent crawler activity as a growth signal.

Covers: demo fallback shape (no ClickHouse, never 500), purpose filtering
(AI search/agent + search engines; training, spoofed and raw tools excluded),
trend bucketing, index-freshness math, blocked-but-valuable from the compiled
policy (defaults + family overrides, seen and unseen), the no-fabrication rule
for referrals on the live path, parameterized SQL, and the ClickHouse-error
fallback.
"""

from datetime import datetime

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import visibility as vis
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.emailer import ConsoleEmailer

NOW = datetime(2026, 10, 14, 12, 0, 0)
CH_URL = "http://fencepost:fencepost@ch:8123/?database=fp"


@pytest.fixture(autouse=True)
def frozen_now(monkeypatch):
    monkeypatch.setattr(vis, "utcnow", lambda: NOW)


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
        await seed_demo(session)
        await session.commit()
    yield application
    await engine.dispose()


@pytest.fixture
async def open_client(open_app):
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# --------------------------------------------------------------------------
# Fake ClickHouse
# --------------------------------------------------------------------------

def _family_rows() -> list[dict]:
    def row(family, c, routes, last_seen, verified):
        return {"family": family, "c": c, "routes": routes,
                "last_seen": last_seen, "verified_share": verified}

    return [
        row("google:googlebot", 9_000, 40, "2026-10-14 11:59:00", 0.99),
        row("openai:oai-searchbot", 2_400, 12, "2026-10-14 11:00:00", 0.97),
        row("openai:chatgpt-user", 600, 5, "2026-10-14 11:30:00", 0.92),
        row("duckduckgo:duckassistbot", 240, 3, "2026-10-14 09:00:00", 1.0),
        row("openai:gptbot", 5_000, 30, "2026-10-14 11:58:00", 0.98),  # training
        row("spoofed:openai:oai-searchbot", 300, 2, "2026-10-14 11:40:00", 0.0),
        row("raw:scrapy", 800, 9, "2026-10-14 11:50:00", 0.0),
    ]


def _trend_rows() -> list[dict]:
    return [
        {"family": "openai:oai-searchbot", "bucket": "2026-10-14 11:00:00", "c": 150},
        {"family": "openai:oai-searchbot", "bucket": "2026-10-13 13:00:00", "c": 90},
        {"family": "openai:oai-searchbot", "bucket": "2026-10-10 00:00:00", "c": 7},  # outside
        {"family": "google:googlebot", "bucket": "2026-10-14 11:00:00", "c": 400},
    ]


def _route_rows() -> list[dict]:
    return [
        # /docs/*: search crawler 3h ago + agent 30 min ago → freshness is the search fetch
        {"route": "/docs/*", "family": "openai:oai-searchbot", "c": 1_500,
         "last_seen": "2026-10-14 09:00:00"},
        {"route": "/docs/*", "family": "openai:chatgpt-user", "c": 400,
         "last_seen": "2026-10-14 11:30:00"},
        {"route": "/docs/*", "family": "duckduckgo:duckassistbot", "c": 100,
         "last_seen": "2026-10-14 06:30:00"},
        # /pricing: only an agent read it → not indexed, no freshness
        {"route": "/pricing", "family": "openai:chatgpt-user", "c": 200,
         "last_seen": "2026-10-14 11:00:00"},
        {"route": "/blog/*", "family": "openai:oai-searchbot", "c": 900,
         "last_seen": "2026-10-13 12:00:00"},
        # search engines and training crawlers are not "what AI reads"
        {"route": "/", "family": "google:googlebot", "c": 9_000,
         "last_seen": "2026-10-14 11:59:00"},
    ]


class FakeClickHouse:
    def __init__(self, families: list[dict] | None = None):
        self.families = _family_rows() if families is None else families
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        sql = request.content.decode()
        if "uniqExact(route)" in sql:
            return httpx.Response(200, json={"data": self.families})
        if "toStartOfInterval" in sql:
            return httpx.Response(200, json={"data": _trend_rows()})
        if "GROUP BY route, family" in sql:
            return httpx.Response(200, json={"data": _route_rows()})
        return httpx.Response(200, json={"data": []})


@pytest.fixture
def fake_ch() -> FakeClickHouse:
    return FakeClickHouse()


@pytest.fixture
async def ch_client(open_app, fake_ch):
    open_app.state.settings.clickhouse_url = CH_URL
    client = httpx.AsyncClient(transport=httpx.MockTransport(fake_ch))
    open_app.state.clickhouse_client = client
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    await client.aclose()
    open_app.state.settings.clickhouse_url = None


TOP_KEYS = {"range", "buckets", "totals", "families", "routes", "blockedButValuable", "referrals"}
FAMILY_KEYS = {
    "id", "operator", "name", "purpose", "requests", "routes",
    "verifiedPct", "lastSeen", "trend", "action", "source",
}


async def _get(client, range_="24h") -> dict:
    resp = await client.get("/api/v1/visibility", params={"range": range_})
    assert resp.status_code == 200, resp.text
    return resp.json()


# --------------------------------------------------------------------------
# Demo fallback
# --------------------------------------------------------------------------

async def test_demo_fallback_shape(open_client):
    body = await _get(open_client, "7d")
    assert body["demo"] is True
    assert TOP_KEYS <= set(body)
    assert body["range"] == "7d"
    assert len(body["buckets"]) == 28
    assert body["families"] and body["routes"]
    for fam in body["families"]:
        assert FAMILY_KEYS <= set(fam)
        assert fam["purpose"] in vis.VISIBLE_PURPOSES
        assert len(fam["trend"]) == 28
    for route in body["routes"]:
        assert {"route", "requests", "crawlers", "freshestHours"} <= set(route)
        assert all({"id", "requests"} <= set(c) for c in route["crawlers"])


async def test_demo_referrals_are_flagged_demo(open_client):
    body = await _get(open_client)
    assert "referralsNote" not in body
    hosts = {r["host"] for r in body["referrals"]}
    assert {"chatgpt.com", "perplexity.ai", "claude.ai"} <= hosts
    assert all(r["demo"] is True for r in body["referrals"])
    assert all(len(r["trend"]) == 24 for r in body["referrals"])


async def test_demo_is_deterministic(open_client):
    assert await _get(open_client) == await _get(open_client)


async def test_demo_blocked_but_valuable_follows_seeded_policy(open_client):
    # Seeded policy: ai_search → limit by default; ai_agent has no default (allow).
    body = await _get(open_client)
    by_id = {b["id"]: b for b in body["blockedButValuable"]}
    pplx = by_id["perplexity:perplexitybot"]
    assert pplx["action"] == "limit"
    assert pplx["source"] == "default"
    assert pplx["requestsPerDay"] > 0
    assert "openai:chatgpt-user" not in by_id
    assert "google:googlebot" not in by_id  # search engines are never "AI valuable"


async def test_rejects_bad_range(open_client):
    resp = await open_client.get("/api/v1/visibility", params={"range": "90d"})
    assert resp.status_code == 422


# --------------------------------------------------------------------------
# Live (ClickHouse)
# --------------------------------------------------------------------------

async def test_live_purpose_filtering(ch_client):
    body = await _get(ch_client)
    ids = [f["id"] for f in body["families"]]
    # AI families first (busiest first), search engines after, for context.
    assert ids == [
        "openai:oai-searchbot",
        "openai:chatgpt-user",
        "duckduckgo:duckassistbot",
        "google:googlebot",
    ]
    by_id = {f["id"]: f for f in body["families"]}
    assert by_id["openai:oai-searchbot"]["purpose"] == "ai_search"
    assert by_id["openai:chatgpt-user"]["purpose"] == "ai_agent"
    assert by_id["duckduckgo:duckassistbot"]["operator"] == "DuckDuckGo"  # supplement
    assert by_id["google:googlebot"]["purpose"] == "search_engine"
    assert by_id["openai:oai-searchbot"]["verifiedPct"] == 97.0
    assert by_id["openai:oai-searchbot"]["lastSeen"] == "2026-10-14T11:00:00Z"
    assert body["totals"] == {
        "aiSearchRequests": 2_640,
        "aiAgentRequests": 600,
        "crawlersSeen": 3,
        "routesIndexed": 2,
    }


async def test_live_trend_bucketing(ch_client):
    body = await _get(ch_client)
    trend = next(f for f in body["families"] if f["id"] == "openai:oai-searchbot")["trend"]
    assert len(trend) == 24
    assert trend[0] == 90  # window starts 2026-10-13 13:00
    assert trend[22] == 150  # 2026-10-14 11:00
    assert sum(trend) == 240  # out-of-window bucket dropped
    assert body["buckets"][0] == "2026-10-13T13:00:00Z"


async def test_live_freshness_math(ch_client):
    body = await _get(ch_client)
    routes = {r["route"]: r for r in body["routes"]}
    assert "/" not in routes  # only search-engine traffic there
    docs = routes["/docs/*"]
    assert docs["requests"] == 2_000
    # Freshest AI *search* fetch: OAI-SearchBot 3h ago (the agent's 30 min doesn't count).
    assert docs["freshestHours"] == 3.0
    assert [c["id"] for c in docs["crawlers"]] == [
        "openai:oai-searchbot", "openai:chatgpt-user", "duckduckgo:duckassistbot",
    ]
    assert docs["crawlers"][1]["hoursSince"] == 0.5
    assert routes["/blog/*"]["freshestHours"] == 24.0
    assert routes["/pricing"]["freshestHours"] is None  # agent-only → not indexed
    assert list(routes) == ["/docs/*", "/blog/*", "/pricing"]  # busiest first


async def test_live_referrals_null_with_note(ch_client):
    body = await _get(ch_client)
    assert "demo" not in body
    assert body["referrals"] is None
    assert body["referralsNote"] == (
        "Referral tracking needs the SDK to report the Referer host; coming with SDK v0.2."
    )


async def test_live_blocked_but_valuable_from_policy(ch_client):
    # Default ai_search → limit applies to the seen search crawlers.
    body = await _get(ch_client)
    by_id = {b["id"]: b for b in body["blockedButValuable"]}
    assert set(by_id) == {"openai:oai-searchbot", "duckduckgo:duckassistbot"}
    assert by_id["openai:oai-searchbot"]["action"] == "limit"
    assert by_id["openai:oai-searchbot"]["requestsPerDay"] == 2_400  # 24h window

    # A block override on the agent shows up with its source.
    resp = await ch_client.post(
        "/api/v1/blocked/action", json={"family": "openai:chatgpt-user", "action": "block"}
    )
    assert resp.status_code == 200, resp.text
    body = await _get(ch_client)
    by_id = {b["id"]: b for b in body["blockedButValuable"]}
    assert by_id["openai:chatgpt-user"]["action"] == "block"
    assert by_id["openai:chatgpt-user"]["source"] == "family_override"
    fam = next(f for f in body["families"] if f["id"] == "openai:chatgpt-user")
    assert fam["action"] == "block"

    # Allowing a search crawler takes it out of the callout.
    await ch_client.post(
        "/api/v1/blocked/action", json={"family": "openai:oai-searchbot", "action": "allow"}
    )
    body = await _get(ch_client)
    assert "openai:oai-searchbot" not in {b["id"] for b in body["blockedButValuable"]}


async def test_live_override_on_unseen_ai_family_is_listed(ch_client):
    await ch_client.post(
        "/api/v1/blocked/action", json={"family": "anthropic:claude-searchbot", "action": "block"}
    )
    body = await _get(ch_client)
    entry = next(
        b for b in body["blockedButValuable"] if b["id"] == "anthropic:claude-searchbot"
    )
    assert entry == {
        "id": "anthropic:claude-searchbot",
        "name": "Claude-SearchBot",
        "operator": "Anthropic",
        "purpose": "ai_search",
        "action": "block",
        "source": "family_override",
        "requestsPerDay": 0,
    }


async def test_live_sql_is_parameterized(ch_client, fake_ch):
    await _get(ch_client)
    assert len(fake_ch.requests) == 3
    for req in fake_ch.requests:
        sql = req.content.decode()
        assert sql.rstrip().endswith("FORMAT JSON")
        assert "{site:String}" in sql
        assert req.url.params["param_site"]
    fams = fake_ch.requests[1].url.params["param_fams"]
    assert "{fams:Array(String)}" in fake_ch.requests[1].content.decode()
    assert "'openai:oai-searchbot'" in fams
    assert "gptbot'" not in fams and "spoofed" not in fams and "scrapy" not in fams


async def test_live_without_ai_families_skips_detail_queries(open_app):
    fake = FakeClickHouse(families=[
        {"family": "openai:gptbot", "c": 10, "routes": 1,
         "last_seen": "2026-10-14 11:00:00", "verified_share": 1.0},
    ])
    open_app.state.settings.clickhouse_url = CH_URL
    client = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    open_app.state.clickhouse_client = client
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        body = await _get(c)
    await client.aclose()
    open_app.state.settings.clickhouse_url = None
    assert len(fake.requests) == 1
    assert body["families"] == [] and body["routes"] == []
    assert body["totals"]["crawlersSeen"] == 0
    assert body["referrals"] is None


async def test_falls_back_to_demo_on_clickhouse_error(open_app):
    open_app.state.settings.clickhouse_url = CH_URL
    boom = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(500, text="boom"))
    )
    open_app.state.clickhouse_client = boom
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.get("/api/v1/visibility")
    await boom.aclose()
    open_app.state.settings.clickhouse_url = None
    assert resp.status_code == 200
    assert resp.json()["demo"] is True


# --------------------------------------------------------------------------
# Unit: family resolution
# --------------------------------------------------------------------------

def test_resolve_family_excludes_impersonators_and_raw_tools():
    assert vis.resolve_family({}, "spoofed:openai:oai-searchbot") is None
    assert vis.resolve_family({}, "raw:scrapy") is None
    assert vis.resolve_family({}, "unknown") is None
    fam = vis.resolve_family({}, "DuckDuckGo:DuckAssistBot")
    assert fam is not None and fam.purpose == "ai_search"


# ---------------------------------------------------------------------------
# GET /api/v1/stats/most-scraped
# ---------------------------------------------------------------------------

SCRAPED_ROWS = [
    {"route": "/blog/a", "family": "openai:gptbot", "verified": 1, "low_score": 0, "c": 30},
    {"route": "/blog/a", "family": "", "verified": 0, "low_score": 1, "c": 10},
    {"route": "/pricing", "family": "bytedance:bytespider", "verified": 0, "low_score": 0, "c": 5},
]


async def _scraped_with_clickhouse(app, handler, path):
    app.state.settings.clickhouse_url = CH_URL
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app.state.clickhouse_client = client
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            return await c.get(path)
    finally:
        await client.aclose()
        app.state.settings.clickhouse_url = None


async def test_most_scraped_demo_fallback(open_client):
    resp = await open_client.get("/api/v1/stats/most-scraped?range=7d")
    assert resp.status_code == 200
    body = resp.json()
    assert body["demo"] is True
    assert body["range"] == "7d"
    assert {"route", "automatedRequests", "families", "topFamily", "automatedShare"} <= set(
        body["rows"][0]
    )


async def test_most_scraped_live_rows(open_app):
    seen = []

    def handler(request):
        seen.append(request.content.decode())
        return httpx.Response(200, json={"data": SCRAPED_ROWS})

    resp = await _scraped_with_clickhouse(open_app, handler, "/api/v1/stats/most-scraped?range=7d")
    assert resp.status_code == 200
    body = resp.json()
    assert "demo" not in body
    routes = [r["route"] for r in body["rows"]]
    assert routes[0] == "/blog/a"  # most automated requests first
    assert seen, "must query ClickHouse on the live path"


async def test_most_scraped_clickhouse_error_serves_demo(open_app):
    resp = await _scraped_with_clickhouse(
        open_app, lambda r: httpx.Response(500, text="boom"), "/api/v1/stats/most-scraped"
    )
    assert resp.status_code == 200
    assert resp.json()["demo"] is True


async def test_most_scraped_bad_range(open_client):
    assert (await open_client.get("/api/v1/stats/most-scraped?range=2y")).status_code == 422
