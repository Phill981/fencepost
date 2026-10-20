"""Agency / multi-site portfolio: GET /api/v1/portfolio.

Covers: payload shape, org scoping (a user never sees another org's sites),
lab mode (all sites of the first org), exactly one grouped ClickHouse query per
window plus one trend query, per-site metrics and deltas, trend bucketing,
alerts in the last 24h, demo fallback (absent and erroring ClickHouse), the
lab-mode ``?site=`` override in dash_ctx, and the idempotent seed helper.
"""

from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.models import AlertEvent, AlertRule, Org, Site
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import portfolio as pf
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.emailer import ConsoleEmailer

from .conftest import login

NOW = datetime(2026, 10, 14, 12, 0, 0)
CH_URL = "http://fencepost:fencepost@ch:8123/?database=fp"
SITE_KEYS = {
    "id", "name", "domains", "status", "mode", "requests", "automatedPct", "blocked",
    "blockedPct", "verifiedPct", "trend", "topFamily", "alerts24h", "lastEvent", "delta",
    "sdkHeartbeat", "sdkLastSeen",
}


@pytest.fixture(autouse=True)
def frozen_now(monkeypatch):
    monkeypatch.setattr(pf, "utcnow", lambda: NOW)


def _settings(open_dashboard: bool) -> Settings:
    return Settings(
        _env_file=None, environment="test", database_url="sqlite+aiosqlite://",
        secret_key="test-secret", internal_token="dev-internal-token",
        auto_create_db=False, enable_scheduler=False, resend_api_key=None,
        github_client_id=None, github_client_secret=None, stripe_secret_key=None,
        clickhouse_url=None, open_dashboard=open_dashboard,
    )


async def _make_app(open_dashboard: bool, seed: bool):
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=_settings(open_dashboard), engine=engine)
    application.state.emailer = ConsoleEmailer()
    application.state.stripe = FakeStripe()
    application.state.notifier = RecordingNotifier()
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        if seed:
            await seed_demo(session)
            await pf.seed_demo_portfolio(session)
        await session.commit()
    return application, engine


@pytest.fixture
async def lab_app():
    application, engine = await _make_app(open_dashboard=True, seed=True)
    yield application
    await engine.dispose()


@pytest.fixture
async def lab_client(lab_app):
    transport = httpx.ASGITransport(app=lab_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _site_ids(app) -> list[str]:
    async with app.state.sessionmaker() as session:
        rows = (await session.scalars(select(Site).order_by(Site.created_at, Site.id))).all()
        return [s.id for s in rows]


# --------------------------------------------------------------------------
# Fake ClickHouse: answers by window (current vs previous) and query kind
# --------------------------------------------------------------------------

CUR_FROM = "2026-10-13 13:00:00"  # 24h window ending at the next hour boundary
PREV_FROM = "2026-10-12 13:00:00"


class FakeClickHouse:
    def __init__(self, a: str, b: str, fail: bool = False):
        self.a, self.b, self.fail = a, b, fail
        self.requests: list[httpx.Request] = []
        self.top_unknown = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail:
            return httpx.Response(500, text="boom")
        sql = request.content.decode()
        start = request.url.params.get("param_from")
        a, b = self.a, self.b
        if "toStartOfInterval" in sql:
            data = [
                {"site_id": a, "bucket": "2026-10-14 11:00:00", "c": 700},
                {"site_id": a, "bucket": "2026-10-13 13:00:00", "c": 300},
                {"site_id": b, "bucket": "2026-10-14 11:00:00", "c": 50},
                {"site_id": b, "bucket": "2026-10-01 00:00:00", "c": 9},  # outside window
            ]
        elif start == CUR_FROM:
            def row(site, fam, verified, low, verdict, c, last="2026-10-14 11:00:00"):
                return {"site_id": site, "family": fam, "verified": verified,
                        "low_score": low, "verdict": verdict, "c": c, "last_ts": last}
            data = [
                row(a, "", 0, 1, "allow", 600),  # human
                row(a, "openai:gptbot", 1, 0, "block", 300, "2026-10-14 11:58:00"),
                row(a, "google:googlebot", 1, 0, "allow", 50),
                row(a, "raw:scrapy", 0, 0, "limit", 30),
                row(a, "unknown", 0, 0, "limit", 20),  # automated, but names nothing
                row(b, "", 0, 1, "allow", 40),
                *([row(a, "", 0, 0, "allow", 5_000)] if self.top_unknown else []),
                row(b, "anthropic:claudebot", 1, 0, "allow", 10, "2026-10-14 09:30:00"),
            ]
        elif start == PREV_FROM:
            data = [
                {"site_id": a, "family": "", "verified": 0, "low_score": 1,
                 "verdict": "allow", "c": 500, "last_ts": "2026-10-13 12:00:00"},
                {"site_id": a, "family": "openai:gptbot", "verified": 1, "low_score": 0,
                 "verdict": "block", "c": 300, "last_ts": "2026-10-13 12:00:00"},
            ]
        else:
            data = []
        return httpx.Response(200, json={"data": data})


@pytest.fixture
async def live(lab_app):
    ids = await _site_ids(lab_app)
    fake = FakeClickHouse(ids[0], ids[1])
    lab_app.state.settings.clickhouse_url = CH_URL
    client = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    lab_app.state.clickhouse_client = client
    transport = httpx.ASGITransport(app=lab_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c, fake, ids
    await client.aclose()
    lab_app.state.settings.clickhouse_url = None


async def _get(client, range_="24h") -> dict:
    resp = await client.get("/api/v1/portfolio", params={"range": range_})
    assert resp.status_code == 200, resp.text
    return resp.json()


# --------------------------------------------------------------------------
# Shape, demo fallback
# --------------------------------------------------------------------------

async def test_demo_shape_lists_every_lab_site(lab_client):
    body = await _get(lab_client, "7d")
    assert body["demo"] is True
    assert body["range"] == "7d"
    names = [s["name"] for s in body["sites"]]
    assert names == ["Demo Site", "Demo Docs", "Demo Shop", "Demo News"]
    for site in body["sites"]:
        assert SITE_KEYS <= set(site)
        assert len(site["trend"]) == 28
        assert site["mode"] in ("monitor", "enforce")
        assert set(site["delta"]) == {
            "requests", "automatedPct", "blocked", "blockedPct", "verifiedPct"
        }
    totals = body["totals"]
    assert totals["sites"] == 4
    assert totals["requests"] == sum(s["requests"] for s in body["sites"])
    assert totals["blocked"] == sum(s["blocked"] for s in body["sites"])


async def test_demo_is_deterministic(lab_client):
    assert await _get(lab_client) == await _get(lab_client)


async def test_demo_without_any_sites_shows_plausible_demo_sites():
    application, engine = await _make_app(open_dashboard=True, seed=False)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        body = await _get(c)
    await engine.dispose()
    assert body["demo"] is True
    assert len(body["sites"]) >= 3
    assert len({s["requests"] for s in body["sites"]}) == len(body["sites"])
    assert {s["mode"] for s in body["sites"]} == {"monitor", "enforce"}


async def test_rejects_bad_range(lab_client):
    resp = await lab_client.get("/api/v1/portfolio", params={"range": "90d"})
    assert resp.status_code == 422


async def test_clickhouse_error_falls_back_to_demo(lab_app):
    ids = await _site_ids(lab_app)
    fake = FakeClickHouse(ids[0], ids[1], fail=True)
    lab_app.state.settings.clickhouse_url = CH_URL
    lab_app.state.clickhouse_client = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    transport = httpx.ASGITransport(app=lab_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        body = await _get(c)
    assert fake.requests  # it did try
    assert body["demo"] is True
    assert [s["id"] for s in body["sites"]] == ids


# --------------------------------------------------------------------------
# Scoping
# --------------------------------------------------------------------------

async def test_lab_mode_shows_only_first_org(lab_app, lab_client):
    async with lab_app.state.sessionmaker() as session:
        other = Org(name="Someone Else")
        session.add(other)
        await session.flush()
        session.add(Site(org_id=other.id, name="Not Yours", domains=["other.example"]))
        await session.commit()
    body = await _get(lab_client)
    assert "Not Yours" not in [s["name"] for s in body["sites"]]
    assert body["totals"]["sites"] == 4


async def test_user_never_sees_another_orgs_sites(client, app):
    a = await login(client, app, "alice@example.com")
    resp = await client.post(f"/api/v1/orgs/{a['orgs'][0]['id']}/sites",
                             json={"name": "Alice Site", "domains": ["alice.example"]})
    assert resp.status_code == 201, resp.text
    b = await login(client, app, "bob@example.com")
    resp = await client.post(f"/api/v1/orgs/{b['orgs'][0]['id']}/sites",
                             json={"name": "Bob Site", "domains": ["bob.example"]})
    assert resp.status_code == 201, resp.text
    async with app.state.sessionmaker() as session:  # the portfolio is an Agency feature
        (await session.get(Org, b["orgs"][0]["id"])).plan = "agency"
        await session.commit()

    body = await _get(client)  # logged in as bob now
    assert [s["name"] for s in body["sites"]] == ["Bob Site"]
    assert body["sites"][0]["domains"] == ["bob.example"]


async def test_requires_auth_outside_lab(client):
    resp = await client.get("/api/v1/portfolio")
    assert resp.status_code == 401


# --------------------------------------------------------------------------
# Live
# --------------------------------------------------------------------------

async def test_live_runs_one_grouped_query_per_window(live):
    client, fake, ids = live
    body = await _get(client)
    assert "demo" not in body
    assert len(fake.requests) == 3  # current, previous, trend — not 3 per site
    for req in fake.requests:
        sql = req.content.decode()
        assert "site_id IN {sites:Array(String)}" in sql
        assert "GROUP BY site_id" in sql
        sites_param = req.url.params["param_sites"]
        assert all(f"'{i}'" in sites_param for i in ids)
        assert ids[0] not in sql  # never interpolated
    froms = sorted(r.url.params["param_from"] for r in fake.requests)
    assert froms == [PREV_FROM, CUR_FROM, CUR_FROM]


async def test_live_metrics_per_site(live):
    client, _, ids = live
    body = await _get(client)
    by_id = {s["id"]: s for s in body["sites"]}
    a = by_id[ids[0]]
    assert a["requests"] == 1000
    assert a["automatedPct"] == 40.0
    assert a["blocked"] == 300
    assert a["blockedPct"] == 30.0
    assert a["verifiedPct"] == 87.5  # (300 + 50) of 400 automated
    assert a["topFamily"] == "GPTBot"
    assert a["lastEvent"] == "2026-10-14T11:58:00Z"
    b = by_id[ids[1]]
    assert b["requests"] == 50 and b["blocked"] == 0
    assert b["topFamily"] == "ClaudeBot"
    # Sites with no traffic still get a zero row.
    quiet = by_id[ids[2]]
    assert quiet["requests"] == 0 and quiet["topFamily"] is None and quiet["lastEvent"] is None
    assert body["totals"] == {
        "sites": 4, "requests": 1050, "automatedPct": 39.0, "blocked": 300, "alerts24h": 0,
    }


async def test_live_deltas_vs_previous_window(live):
    client, _, ids = live
    body = await _get(client)
    delta = next(s for s in body["sites"] if s["id"] == ids[0])["delta"]
    # prev: 800 requests, 300 automated (37.5%), 300 blocked (37.5%), 100% verified
    assert delta == {
        "requests": 25.0, "automatedPct": 2.5, "blocked": 0.0,
        "blockedPct": -7.5, "verifiedPct": -12.5,
    }


async def test_live_trend_bucketing(live):
    client, _, ids = live
    body = await _get(client)
    by_id = {s["id"]: s for s in body["sites"]}
    trend = by_id[ids[0]]["trend"]
    assert len(trend) == 24
    assert trend[0] == 300 and trend[22] == 700 and sum(trend) == 1000
    assert sum(by_id[ids[1]]["trend"]) == 50  # out-of-window bucket dropped


async def test_live_no_previous_traffic_means_zero_deltas(live):
    client, _, ids = live
    body = await _get(client)
    b = next(s for s in body["sites"] if s["id"] == ids[1])
    assert b["automatedPct"] == 20.0
    assert set(b["delta"].values()) == {0.0}  # no "+20 pts" against an empty window


async def test_live_top_family_ignores_unnamed_traffic(live):
    client, fake, ids = live
    fake.top_unknown = True
    body = await _get(client)
    a = next(s for s in body["sites"] if s["id"] == ids[0])
    assert a["requests"] == 6_000  # the unnamed automation still counts…
    assert a["topFamily"] == "GPTBot"  # …but never becomes the "top family"


async def test_alerts24h_counts_last_day_per_site(lab_app, live):
    client, _, ids = live
    async with lab_app.state.sessionmaker() as session:
        rule = AlertRule(site_id=ids[1], kind="spike")
        session.add(rule)
        await session.flush()
        for hours_ago in (1, 5, 30):  # 30h ago is outside the 24h window
            session.add(AlertEvent(rule_id=rule.id, site_id=ids[1], kind="spike",
                                   message="spike", fired_at=NOW - timedelta(hours=hours_ago)))
        await session.commit()
    body = await _get(client)
    by_id = {s["id"]: s for s in body["sites"]}
    assert by_id[ids[1]]["alerts24h"] == 2
    assert by_id[ids[0]]["alerts24h"] == 0
    assert body["totals"]["alerts24h"] == 2


async def test_mode_comes_from_latest_policy(lab_client):
    body = await _get(lab_client)
    modes = {s["name"]: s["mode"] for s in body["sites"]}
    assert modes == {"Demo Site": "monitor", "Demo Docs": "enforce",
                     "Demo Shop": "monitor", "Demo News": "enforce"}


async def test_sdk_heartbeat_per_site(lab_app, lab_client):
    ids = await _site_ids(lab_app)
    async with lab_app.state.sessionmaker() as session:
        sites = {s.id: s for s in (await session.scalars(select(Site))).all()}
        sites[ids[1]].sdk_last_seen_at = NOW - timedelta(minutes=3)
        sites[ids[2]].sdk_last_seen_at = NOW - timedelta(minutes=45)
        await session.commit()
    body = await _get(lab_client)
    beats = {s["id"]: (s["sdkHeartbeat"], s["sdkLastSeen"]) for s in body["sites"]}
    assert beats[ids[1]] == ("ok", "2026-10-14T11:57:00Z")
    assert beats[ids[2]] == ("stale", "2026-10-14T11:15:00Z")
    assert beats[ids[3]] == ("never", None)


# --------------------------------------------------------------------------
# dash_ctx: ?site= in lab mode
# --------------------------------------------------------------------------

async def test_lab_mode_honours_site_param_within_first_org(lab_app, live):
    client, fake, ids = live
    async with lab_app.state.sessionmaker() as session:
        other = Org(name="Someone Else")
        session.add(other)
        await session.flush()
        foreign = Site(org_id=other.id, name="Not Yours", domains=["other.example"])
        session.add(foreign)
        await session.commit()
        foreign_id = foreign.id

    async def site_used(params: dict) -> str:
        fake.requests.clear()
        resp = await client.get("/api/v1/stats/overview", params={"range": "24h", **params})
        assert resp.status_code == 200, resp.text
        return fake.requests[0].url.params["param_site"]

    assert await site_used({}) == ids[0]
    assert await site_used({"site": ids[2]}) == ids[2]
    assert await site_used({"site": foreign_id}) == ids[0]  # other org: ignored
    assert await site_used({"site": "site_nope"}) == ids[0]


# --------------------------------------------------------------------------
# Seed helper
# --------------------------------------------------------------------------

async def test_seed_demo_portfolio_is_idempotent(lab_app):
    async with lab_app.state.sessionmaker() as session:
        again = await pf.seed_demo_portfolio(session)
        await session.commit()
    assert again["created"] == [] and again["skipped"] == 3
    ids = await _site_ids(lab_app)
    assert len(ids) == 4


async def test_seed_demo_portfolio_without_demo_org():
    application, engine = await _make_app(open_dashboard=True, seed=False)
    async with application.state.sessionmaker() as session:
        result = await pf.seed_demo_portfolio(session)
    await engine.dispose()
    assert result["skipped"] is True
