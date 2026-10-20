"""Dashboard-compat API (/api/v1 as the SvelteKit dashboard calls it).

Covers: classification mapping, range→window math, open-dashboard site
resolution, CORS, demo-payload shapes for every endpoint, ClickHouse-backed
aggregations via httpx.MockTransport, fallback on ClickHouse errors, and the
policy PUT → internal GET round trip.
"""

from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base, utcnow
from fencepost_control.main import create_app
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.classification import classify_event, group_for_event
from fencepost_control.services.clickhouse import RANGE_BUCKETS, epoch_utc, window_for
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.heartbeat import heartbeat_state

from .conftest import INTERNAL

VERDICT_KEYS = {
    "human", "verified_search", "verified_ai_crawler", "unverified_automation", "unknown"
}
GROUP_KEYS = {
    "search_engine", "ai_training", "ai_search", "ai_agent", "unverified_automation", "unknown"
}


# --------------------------------------------------------------------------
# Fixtures: open-dashboard app with the seeded demo site
# --------------------------------------------------------------------------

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
        demo_info = await seed_demo(session, "lab-owner@example.com")
        await session.commit()
    application.state.demo_site_id = demo_info["site"]
    yield application
    await engine.dispose()


@pytest.fixture
async def open_client(open_app):
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _grouped_rows(start: str) -> list[dict]:
    """Canned (bucket, family, verified, low_score, verdict) slices for one window."""
    return [
        {"bucket": start, "family": "googlebot", "verified": 1, "low_score": 0,
         "verdict": "allow", "c": 30},
        {"bucket": start, "family": "gptbot", "verified": 1, "low_score": 0,
         "verdict": "block", "c": 40},
        {"bucket": start, "family": "scrapy", "verified": 0, "low_score": 0,
         "verdict": "limit", "c": 20},
        {"bucket": start, "family": "", "verified": 0, "low_score": 1,
         "verdict": "allow", "c": 100},
        {"bucket": start, "family": "", "verified": 0, "low_score": 0,
         "verdict": "allow", "c": 10},
    ]


def _traffic_rows() -> list[dict]:
    return [
        {
            "request_id": "req_ch_1", "ts": "2026-10-14 11:59:00", "route": "/blog/post",
            "method": "GET", "status": 200, "family": "gptbot", "verified": 1, "score": 12,
            "verdict": "block", "mode": "enforce", "asn": 14618, "country": "US",
            "ja4": "t13d1516h2_x_y", "latency_us": 420,
        },
        {
            "request_id": "req_ch_2", "ts": "2026-10-14 11:58:00", "route": "/pricing",
            "method": "GET", "status": 200, "family": "", "verified": 0, "score": 4,
            "verdict": "allow", "mode": "monitor", "asn": 7922, "country": "US",
            "ja4": "", "latency_us": 150,
        },
    ]


def _ch_handler(request: httpx.Request) -> httpx.Response:
    sql = request.content.decode()
    start = request.url.params.get("param_from", "2026-10-14 00:00:00")
    if "request_id" in sql:
        rows = _traffic_rows()
    elif "GROUP BY family, bucket" in sql:
        rows = [{"family": "gptbot", "bucket": start, "c": 7}]
    elif "low_score, verdict" in sql:
        rows = _grouped_rows(start)
    else:
        rows = []
    return httpx.Response(200, json={"data": rows})


@pytest.fixture
async def ch_client(open_app):
    """Point the app at a fake ClickHouse served by httpx.MockTransport."""
    open_app.state.settings.clickhouse_url = "http://fencepost:fencepost@ch:8123/?database=fp"
    client = httpx.AsyncClient(transport=httpx.MockTransport(_ch_handler))
    open_app.state.clickhouse_client = client
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    await client.aclose()
    open_app.state.settings.clickhouse_url = None


# --------------------------------------------------------------------------
# Classification mapping
# --------------------------------------------------------------------------

def test_classify_verified_search_engine():
    assert classify_event("googlebot", True, 50, "search_engine") == "verified_search"


def test_classify_verified_ai_crawler_by_purpose():
    assert classify_event("gptbot", True, 50, "ai_training") == "verified_ai_crawler"
    assert classify_event("perplexitybot", True, 30, "ai_search") == "verified_ai_crawler"
    assert classify_event("chatgpt-user", True, 10, "ai_agent") == "verified_ai_crawler"


def test_classify_verified_unknown_purpose_counts_as_ai_crawler():
    assert classify_event("somebot", True, 50, None) == "verified_ai_crawler"


def test_classify_unverified_family_is_automation():
    assert classify_event("scrapy", False, 90, None) == "unverified_automation"
    assert classify_event("bytespider", False, 10, "ai_training") == "unverified_automation"


def test_classify_no_family_low_score_is_human():
    assert classify_event("", False, 5, None) == "human"
    assert classify_event("unknown", False, 19, None) == "human"


def test_classify_no_family_high_score_is_unknown():
    assert classify_event("", False, 20, None) == "unknown"
    assert classify_event("unknown", False, 95, None) == "unknown"


def test_group_for_event():
    assert group_for_event("googlebot", True, 50, "search_engine") == "search_engine"
    assert group_for_event("gptbot", True, 50, "ai_training") == "ai_training"
    assert group_for_event("scrapy", False, 90, None) == "unverified_automation"
    assert group_for_event("", False, 5, None) == "unknown"


# --------------------------------------------------------------------------
# Range → window math
# --------------------------------------------------------------------------

def test_range_buckets_mirror_mock():
    assert RANGE_BUCKETS == {
        "1h": (12, 300),
        "24h": (24, 3600),
        "7d": (28, 21600),
        "30d": (30, 86400),
    }


@pytest.mark.parametrize("range_key", ["1h", "24h", "7d", "30d"])
def test_window_spans_and_alignment(range_key):
    now = utcnow()
    win = window_for(range_key, now=now)
    count, step = RANGE_BUCKETS[range_key]
    assert win.count == count and win.step_s == step
    assert epoch_utc(win.end) - epoch_utc(win.start) == count * step
    assert epoch_utc(win.end) % step == 0
    # the window ends at the boundary just after "now"
    assert win.start <= now < win.end
    assert epoch_utc(win.end) - epoch_utc(now) <= step
    assert len(win.bucket_starts()) == count


def test_previous_window_is_adjacent():
    now = utcnow()
    for range_key in RANGE_BUCKETS:
        cur = window_for(range_key, now=now, periods_back=0)
        prev = window_for(range_key, now=now, periods_back=1)
        assert prev.end == cur.start
        assert epoch_utc(prev.end) - epoch_utc(prev.start) == cur.seconds


# --------------------------------------------------------------------------
# Open-dashboard site resolution + auth
# --------------------------------------------------------------------------

async def test_open_dashboard_requires_no_session(open_client, open_app):
    resp = await open_client.get("/api/v1/policy")
    assert resp.status_code == 200
    assert resp.json()["site"] == open_app.state.demo_site_id


async def test_open_dashboard_lists_seeded_site(open_client, open_app):
    resp = await open_client.get("/api/v1/sites")
    assert resp.status_code == 200
    sites = resp.json()
    assert sites[0]["id"] == open_app.state.demo_site_id
    assert set(sites[0]) == {"id", "name", "domain"}


async def test_closed_dashboard_requires_auth(client):
    resp = await client.get("/api/v1/stats/overview?range=24h")
    assert resp.status_code == 401


async def test_closed_dashboard_resolves_site_for_logged_in_user(client, app, site):
    resp = await client.get("/api/v1/policy")
    assert resp.status_code == 200
    # no compiled policy yet → compiled baseline for the user's own site
    assert resp.json()["site"] == site["id"]
    listed = await client.get("/api/v1/sites")
    assert [s["id"] for s in listed.json()] == [site["id"]]


async def test_invalid_range_is_rejected(open_client):
    resp = await open_client.get("/api/v1/stats/overview?range=90d")
    assert resp.status_code == 422


# --------------------------------------------------------------------------
# CORS
# --------------------------------------------------------------------------

async def test_cors_preflight_allows_dashboard_origin(open_client):
    resp = await open_client.options(
        "/api/v1/stats/overview",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert resp.headers["access-control-allow-credentials"] == "true"


async def test_cors_header_on_simple_request(open_client):
    resp = await open_client.get(
        "/api/v1/stats/overview?range=1h", headers={"Origin": "http://localhost:5173"}
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"


# --------------------------------------------------------------------------
# Demo payload shapes (no ClickHouse configured)
# --------------------------------------------------------------------------

async def test_overview_demo_shape(open_client):
    body = (await open_client.get("/api/v1/stats/overview?range=24h")).json()
    assert body["demo"] is True
    for key in ("requests", "automatedPct", "blocked", "verifiedPct", "previous", "deltas"):
        assert key in body
    assert set(body["deltas"]) == {"requests", "automatedPct", "blocked", "verifiedPct"}
    assert body["requests"] > 0


async def test_verdict_series_demo_shape(open_client):
    for range_key, (count, _) in RANGE_BUCKETS.items():
        body = (await open_client.get(f"/api/v1/stats/verdicts?range={range_key}")).json()
        assert len(body) == count
        assert set(body[0]["counts"]) == VERDICT_KEYS
        assert body[0]["ts"] < body[-1]["ts"]


async def test_classification_series_demo_shape(open_client):
    body = (await open_client.get("/api/v1/stats/classification?range=7d")).json()
    assert body["demo"] is True
    assert len(body["current"]) == 28 and len(body["previous"]) == 28
    assert body["previous"][-1]["ts"] <= body["current"][0]["ts"]


async def test_http_mix_demo_shape(open_client):
    body = (await open_client.get("/api/v1/stats/http?range=24h")).json()
    assert {m["method"] for m in body["methods"]} >= {"GET", "POST"}
    assert {s["klass"] for s in body["statuses"]} == {"2xx", "3xx", "4xx", "5xx"}
    assert set(body["modes"]) == {"monitor", "enforce"}
    total = sum(m["requests"] for m in body["methods"])
    assert total == sum(s["requests"] for s in body["statuses"])
    assert total == body["modes"]["monitor"] + body["modes"]["enforce"]


async def test_route_breakdowns_demo_shape(open_client):
    body = (await open_client.get("/api/v1/stats/routes?range=24h")).json()
    assert body and set(body[0]) == {"pattern", "requests", "counts"}
    for row in body:
        assert set(row["counts"]) == VERDICT_KEYS
        assert sum(row["counts"].values()) == row["requests"]


async def test_score_distribution_demo_shape(open_client):
    body = (await open_client.get("/api/v1/stats/scores?range=24h")).json()
    assert len(body) == 20
    assert body[0] == {"from": 0, "to": 5, "count": body[0]["count"]}
    assert [b["from"] for b in body] == [i * 5 for i in range(20)]


async def test_sdk_health_demo_shape(open_client):
    body = (await open_client.get("/api/v1/sdk/health")).json()
    for key in ("decisionP50Ms", "decisionP99Ms", "fastPathRatio", "eventsSampled", "latency"):
        assert key in body
    assert len(body["latency"]) == 24
    assert set(body["latency"][0]) == {"ts", "p50", "p99"}


async def test_families_demo_shape(open_client):
    body = (await open_client.get("/api/v1/families")).json()
    assert len(body) == 10
    expected = {
        "id", "name", "operator", "purpose", "group", "verified", "verifiedPct",
        "docsUrl", "requests", "trend", "action", "firstSeen",
    }
    assert set(body[0]) == expected
    assert all(f["group"] in GROUP_KEYS for f in body)


async def test_recent_families_demo(open_client):
    body = (await open_client.get("/api/v1/families/recent")).json()
    assert body  # the scrapy family was first seen 3 days ago
    names = [f["name"] for f in body]
    assert "scrapy/unlabelled" in names
    assert body == sorted(body, key=lambda f: f["firstSeen"], reverse=True)


async def test_traffic_demo_shape(open_client):
    page = (await open_client.get("/api/v1/traffic?range=24h")).json()
    assert set(page) == {"rows", "nextCursor", "totalApprox", "demo"}
    assert page["totalApprox"] == 60 and page["nextCursor"] is None
    body = page["rows"]
    assert len(body) == 60
    entry = body[0]
    expected = {
        "id", "ts", "family", "verdict", "route", "asn", "country", "score",
        "action", "monitor", "sparkline", "signals", "policyFired",
    }
    assert set(entry) == expected
    assert entry["verdict"] in VERDICT_KEYS
    assert [e["ts"] for e in body] == sorted((e["ts"] for e in body), reverse=True)
    assert {s["name"] for s in entry["signals"]} >= {"user_agent", "ua_verified", "score"}


async def test_observed_routes_demo_shape(open_client):
    body = (await open_client.get("/api/v1/routes/observed")).json()
    assert body and set(body[0]) == {"pattern", "requestsPerDay", "lastSeen"}


async def test_group_volumes_demo_shape(open_client):
    body = (await open_client.get("/api/v1/stats/group-volumes")).json()
    assert set(body) == GROUP_KEYS
    assert all(isinstance(v, int) for v in body.values())


async def test_metadata_demo_shapes(open_client):
    geo = (await open_client.get("/api/v1/stats/geo?range=7d")).json()
    assert set(geo[0]) == {"code", "name", "requests", "sharePct", "automatedPct", "topFamily"}
    asns = (await open_client.get("/api/v1/stats/asns?range=7d")).json()
    assert set(asns[0]) == {
        "asn", "org", "type", "requests", "automatedPct", "topFamily", "trend"
    }
    assert len(asns[0]["trend"]) == 16
    ja4 = (await open_client.get("/api/v1/stats/ja4?range=7d")).json()
    assert set(ja4[0]) == {
        "ja4", "requests", "distinctUserAgents", "distinctFamilies", "verdicts"
    }
    v = ja4[0]["verdicts"]
    assert v["allow"] + v["limit"] + v["block"] == ja4[0]["requests"]


async def test_sdk_status_from_seeded_key(open_client):
    body = (await open_client.get("/api/v1/sdk/status")).json()
    assert body["heartbeat"] == "never"  # the seeded key has never phoned home
    assert body["lastSeen"] is None
    assert body["siteKey"].startswith("fp_test_dev")
    assert body["fastPathVersion"] == 1  # the seeded compiled policy


async def test_sdk_heartbeat_from_decide_ok_stale_never(open_app, open_client):
    site_id = open_app.state.demo_site_id
    hb = "/internal/v1/heartbeats"

    def iso(minutes_ago: float) -> str:
        return (utcnow() - timedelta(minutes=minutes_ago)).isoformat() + "Z"

    assert (await open_client.post(hb, json={"sites": []})).status_code == 401
    # Unknown sites are skipped, not refused (decide would only resend them).
    r = await open_client.post(
        hb, headers=INTERNAL, json={"sites": [{"site_id": "site_nope", "seen_at": iso(0)}]}
    )
    assert r.status_code == 200 and r.json() == {"updated": 0}

    r = await open_client.post(
        hb, headers=INTERNAL, json={"sites": [{"site_id": site_id, "seen_at": iso(11)}]}
    )
    assert r.json() == {"updated": 1}
    status = (await open_client.get("/api/v1/sdk/status")).json()
    assert status["heartbeat"] == "stale"  # silent for more than 10 minutes
    assert status["lastSeen"].endswith("Z")

    # An older report never moves the heartbeat back; a newer one makes it fresh.
    r = await open_client.post(hb, headers=INTERNAL, json={"sites": [
        {"site_id": site_id, "seen_at": iso(30)},
        {"site_id": site_id, "seen_at": iso(1)},
    ]})
    assert r.json() == {"updated": 1}
    assert (await open_client.get("/api/v1/sdk/status")).json()["heartbeat"] == "ok"
    r = await open_client.post(
        hb, headers=INTERNAL, json={"sites": [{"site_id": site_id, "seen_at": iso(5)}]}
    )
    assert r.json() == {"updated": 0}

    # A clock running ahead in decide is clamped to now.
    await open_client.post(
        hb, headers=INTERNAL, json={"sites": [{"site_id": site_id, "seen_at": iso(-60)}]}
    )
    last = (await open_client.get("/api/v1/sdk/status")).json()["lastSeen"]
    assert datetime.fromisoformat(last.removesuffix("Z")) <= utcnow()


async def test_heartbeat_state_thresholds():
    now = utcnow()
    assert heartbeat_state(None, now) == "never"
    assert heartbeat_state(now - timedelta(minutes=10), now) == "ok"
    assert heartbeat_state(now - timedelta(minutes=10, seconds=1), now) == "stale"


async def test_rotate_key_returns_new_secret(open_client):
    body = (await open_client.post("/api/v1/sdk/rotate-key", json={})).json()
    assert body["siteKey"].startswith("fp_test_")
    assert len(body["siteKey"]) > 20
    status = (await open_client.get("/api/v1/sdk/status")).json()
    assert status["siteKey"].startswith(body["siteKey"][:12])


async def test_alerts_billing_org_shapes(open_client):
    # A real site without rules lists its system alerts (on, defaults) — never demo rows.
    rules = (await open_client.get("/api/v1/alerts/rules")).json()
    assert {r["kind"] for r in rules} == {
        "low_confidence", "weekly_digest", "anomaly", "content_theft"
    }
    assert set(rules[0]) == {
        "id", "kind", "label", "threshold", "thresholdParams", "thresholdValue", "enabled",
        "system", "destinations", "apiDestinations", "createdAt",
    }
    assert (await open_client.get("/api/v1/alerts/destinations")).json() == []
    assert (await open_client.get("/api/v1/alerts/events")).json() == []

    billing = (await open_client.get("/api/v1/billing")).json()
    assert billing["plan"] == "Agency"  # the lab org shows every feature
    assert billing["includedRequests"] == 15_000_000
    assert billing["trialDaysLeft"] == 0
    assert isinstance(billing["invoices"], list)

    members = (await open_client.get("/api/v1/org/members")).json()
    assert members[0]["email"] == "lab-owner@example.com"
    assert members[0]["role"] == "owner"
    assert set(members[0]) == {"id", "name", "email", "role", "you", "mfaEnabled"}
    tokens = (await open_client.get("/api/v1/org/tokens")).json()
    assert tokens == []
    settings_out = (await open_client.get("/api/v1/org/settings")).json()
    assert settings_out["orgName"] == "Demo Org"
    assert settings_out["dataRegion"] in ("eu-central", "us-east")


# --------------------------------------------------------------------------
# ClickHouse-backed aggregations (fake transport with canned rows)
# --------------------------------------------------------------------------

async def test_overview_from_clickhouse_rows(ch_client):
    body = (await ch_client.get("/api/v1/stats/overview?range=24h")).json()
    assert "demo" not in body
    assert body["requests"] == 200
    assert body["automatedPct"] == 50.0  # 100 of 200 events are automated
    assert body["verifiedPct"] == 70.0  # 70 of 100 automated are verified
    assert body["blocked"] == 40
    # identical canned rows for both windows → all deltas are zero
    assert body["previous"]["requests"] == 200
    assert body["deltas"] == {
        "requests": 0.0, "automatedPct": 0.0, "blocked": 0.0, "verifiedPct": 0.0
    }


async def test_classification_from_clickhouse_rows(ch_client):
    body = (await ch_client.get("/api/v1/stats/classification?range=24h")).json()
    assert len(body["current"]) == 24
    first = body["current"][0]["counts"]
    assert first == {
        "human": 100,
        "verified_search": 30,
        "verified_ai_crawler": 40,
        "unverified_automation": 20,
        "unknown": 10,
    }
    assert body["current"][1]["counts"] == dict.fromkeys(VERDICT_KEYS, 0)


async def test_traffic_from_clickhouse_rows(ch_client):
    page = (await ch_client.get("/api/v1/traffic?range=24h")).json()
    assert page["nextCursor"] is None
    body = page["rows"]
    assert len(body) == 2
    first = body[0]
    assert first["id"] == "req_ch_1"
    assert first["family"] == "GPTBot"  # display name from the bot catalog
    assert first["verdict"] == "verified_ai_crawler"
    assert first["action"] == "block"
    assert first["monitor"] is False
    assert first["asn"] == "AS14618 Amazon.com"
    assert first["score"] == 0.12
    # seeded policy has a /blog/* rule blocking ai_training
    assert first["policyFired"] == 'Rule "/blog/*": ai_training → block'
    second = body[1]
    assert second["verdict"] == "human"
    assert second["monitor"] is True


async def test_clickhouse_error_falls_back_to_demo(open_app):
    open_app.state.settings.clickhouse_url = "http://ch:8123/"
    failing = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(500, text="boom"))
    )
    open_app.state.clickhouse_client = failing
    transport = httpx.ASGITransport(app=open_app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            resp = await c.get("/api/v1/stats/overview?range=24h")
            assert resp.status_code == 200
            assert resp.json()["demo"] is True
            resp = await c.get("/api/v1/traffic?range=1h")
            assert resp.status_code == 200
            assert len(resp.json()["rows"]) == 60  # demo traffic
    finally:
        await failing.aclose()
        open_app.state.settings.clickhouse_url = None


# --------------------------------------------------------------------------
# Policy: dashboard PUT → internal GET round trip
# --------------------------------------------------------------------------

async def test_policy_put_round_trips_to_internal_api(open_client, open_app):
    site_id = open_app.state.demo_site_id
    doc = {
        "site": "ignored-by-server",
        "version": 999,
        "default_mode": "enforce",
        "default_actions": {"ai_training": "block", "unverified_automation": "tarpit"},
        "routes": [{"pattern": "/docs/*", "mode": "enforce", "actions": {"ai_search": "cache"}}],
        "allowlist": [{"kind": "ua", "value": "UptimeRobot/2.0"}],
    }
    resp = await open_client.put("/api/v1/policy", json=doc)
    assert resp.status_code == 200, resp.text
    saved = resp.json()
    assert saved["site"] == site_id
    assert saved["version"] == 2  # the seed compiled version 1
    assert saved["default_mode"] == "enforce"
    assert saved["default_actions"]["unverified_automation"] == "tarpit"

    # The decision API reads the same compiled document.
    internal = await open_client.get(f"/internal/v1/policies/{site_id}", headers=INTERNAL)
    assert internal.status_code == 200
    assert internal.json() == saved

    # And the dashboard GET now serves the new version.
    again = (await open_client.get("/api/v1/policy")).json()
    assert again["version"] == 2
    assert again["routes"][0]["pattern"] == "/docs/*"


async def test_policy_put_validates(open_client):
    resp = await open_client.put(
        "/api/v1/policy",
        json={"default_mode": "monitor", "default_actions": {"ai_training": "nuke"}},
    )
    assert resp.status_code == 422
    assert "errors" in resp.json()["detail"]


async def test_policy_put_requires_auth_when_not_open(client, app, site):
    doc = {"default_mode": "monitor", "default_actions": {}, "routes": [], "allowlist": []}
    resp = await client.put("/api/v1/policy", json=doc)
    assert resp.status_code == 200
    assert resp.json()["site"] == site["id"]


async def test_policy_put_rejected_without_session(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as anon:
        resp = await anon.put(
            "/api/v1/policy",
            json={"default_mode": "monitor", "default_actions": {}},
        )
    assert resp.status_code == 401


def test_retention_shown_matches_the_clickhouse_ttl():
    # Settings showed 90 days while events expire after 30 — a customer-facing
    # promise that the storage did not keep.
    import pathlib
    import re

    from fencepost_control.api.dashboard import EVENT_RETENTION_DAYS
    from fencepost_control.services import demo_dashboard

    repo = pathlib.Path(__file__).resolve().parents[3]
    ddl = (repo / "infra/clickhouse/001_events.sql").read_text()
    ttl = int(re.search(r"TTL toDateTime\(ts\) \+ INTERVAL (\d+) DAY", ddl).group(1))
    assert EVENT_RETENTION_DAYS == ttl
    assert demo_dashboard.org_settings()["retentionDays"] == ttl
