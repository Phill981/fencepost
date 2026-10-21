"""Human-traffic export (GET /api/v1/export/human-traffic) + services.export.

The ClickHouse side is tests/chfake.EventStore: it executes the SQL the
service sends against raw event rows, so a row count and a sample-weighted
count give different answers exactly as in ClickHouse.

Fixture (real requests vs rows), all two hours ago, GET:
  humans     90 rows x 10 = 900  ("/" 800, "/blog/*" 100)
  raw:scrapy 100 rows x 1 = 100  "/blog/*", blocked
  googlebot  20 rows x 10 = 200  "/docs/*", verified search
  gptbot      5 rows x 10 =  50  "/blog/*", verified AI crawler
  suspicious  3 rows x 1  =   3  "/", no family, score 80 (unknown)
  POST form   4 rows x 1  =   4  "/", human, method POST
"""

import csv
import io
from datetime import datetime, timedelta

import httpx
import pytest

from fencepost_control.db import utcnow
from fencepost_control.services.export import (
    CSV_COLUMNS,
    ExportParamError,
    ExportQuery,
    demo_human_traffic,
    export_window,
    human_traffic,
    to_csv,
)
from fencepost_control.services.theft import _seed_catalog
from tests.chfake import EventStore, event

from .conftest import login
from .test_blocked_api import open_app as open_app  # noqa: F401  (fixture re-export)
from .test_blocked_api import open_client as open_client  # noqa: F401
from .test_blocked_api import open_settings as open_settings  # noqa: F401

SITE = "site_w"
CH_URL = "http://fp:fencepost@ch:8123/?database=fp"


def fixture_events(now: datetime, site: str = SITE) -> list[dict]:
    t = now - timedelta(hours=2)
    rows = []
    for i in range(90):
        rows.append(event(t, site_id=site, request_id=f"h{i}",
                          route="/" if i < 80 else "/blog/*", sample_rate=10))
    for i in range(100):
        rows.append(event(t, site_id=site, request_id=f"s{i}", route="/blog/*",
                          family="raw:scrapy", score=90, verdict="block"))
    for i in range(20):
        rows.append(event(t, site_id=site, request_id=f"g{i}", route="/docs/*",
                          family="google:googlebot", verified=1, sample_rate=10))
    for i in range(5):
        rows.append(event(t, site_id=site, request_id=f"o{i}", route="/blog/*",
                          family="openai:gptbot", verified=1, sample_rate=10))
    for i in range(3):
        rows.append(event(t, site_id=site, request_id=f"u{i}", route="/", score=80))
    for i in range(4):
        rows.append(event(t, site_id=site, request_id=f"p{i}", route="/", method="POST"))
    return rows


def _ch(events, has_sample_rate=True):
    store = EventStore(events, has_sample_rate=has_sample_rate)
    from fencepost_control.services.clickhouse import ClickHouse

    client = httpx.AsyncClient(transport=httpx.MockTransport(store))
    return ClickHouse(CH_URL, client=client), store


@pytest.fixture
def catalog():
    return _seed_catalog()


@pytest.fixture
def now():
    return utcnow().replace(microsecond=0)


def _routes(body):
    return {r["route"]: r for r in body["routes"]}


# --------------------------------------------------------------------------
# Service: weighting, classification, granularity
# --------------------------------------------------------------------------

async def test_per_route_counts_are_sample_weighted(catalog, now):
    ch, store = _ch(fixture_events(now))
    body = await human_traffic(ch, SITE, ExportQuery("7d", "day", "get"), catalog, now)
    routes = _routes(body)
    assert routes["/"]["human"] == 800  # rows: 80
    assert routes["/"]["unknown"] == 3
    assert routes["/"]["automated"] == 3
    blog = routes["/blog/*"]
    assert (blog["requests"], blog["human"], blog["automated"]) == (250, 100, 150)
    assert blog["unverifiedAutomation"] == 100
    assert blog["verifiedBots"] == 50
    assert blog["automatedBlocked"] == 100
    assert blog["automatedShare"] == 0.6
    assert blog["inflationFactor"] == 2.5
    docs = routes["/docs/*"]
    assert (docs["human"], docs["automated"], docs["automatedShare"]) == (0, 200, 1.0)
    assert docs["inflationFactor"] is None  # no humans: no finite factor
    totals = body["totals"]
    assert (totals["requests"], totals["human"], totals["automated"]) == (1253, 900, 353)
    assert body["weighting"] == "sample_rate"
    assert "sum(sample_rate)" in store.queries[0]
    assert "count()" not in store.queries[0]


async def test_top_automated_families_ranked_by_real_requests(catalog, now):
    ch, _ = _ch(fixture_events(now))
    body = await human_traffic(ch, SITE, ExportQuery("24h", "day", "get"), catalog, now)
    blog = _routes(body)["/blog/*"]
    # Rows would rank GPTBot (5) far below; weighted, scrapy 100 > GPTBot 50.
    assert blog["topAutomatedFamilies"] == [
        {"family": "raw:scrapy", "requests": 100},
        {"family": "GPTBot", "requests": 50},
    ]
    assert _routes(body)["/"]["topAutomatedFamilies"] == [
        {"family": "unidentified", "requests": 3}
    ]


async def test_hour_granularity_puts_rows_in_the_right_hour(catalog, now):
    ch, _ = _ch(fixture_events(now))
    body = await human_traffic(ch, SITE, ExportQuery("24h", "hour", "get"), catalog, now)
    hour = (now - timedelta(hours=2)).replace(minute=0, second=0)
    assert {r["periodStart"] for r in body["rows"]} == {hour.isoformat() + "Z"}
    assert len(body["rows"]) == 3  # one per route that had traffic (sparse)
    assert body["granularity"] == "hour"


async def test_day_rows_split_across_days(catalog, now):
    events = fixture_events(now)
    events.append(event(now - timedelta(days=3), site_id=SITE, request_id="old",
                        route="/", sample_rate=10))
    ch, _ = _ch(events)
    body = await human_traffic(ch, SITE, ExportQuery("7d", "day", "get"), catalog, now)
    home = [r for r in body["rows"] if r["route"] == "/"]
    assert len(home) == 2
    assert sorted(r["human"] for r in home) == [10, 800]
    assert all(r["periodStart"].endswith("T00:00:00Z") for r in home)


async def test_methods_get_excludes_posts_all_includes_them(catalog, now):
    ch, _ = _ch(fixture_events(now))
    get = await human_traffic(ch, SITE, ExportQuery("24h", "day", "get"), catalog, now)
    every = await human_traffic(ch, SITE, ExportQuery("24h", "day", "all"), catalog, now)
    assert _routes(get)["/"]["human"] == 800
    assert _routes(every)["/"]["human"] == 804


async def test_pre_002_clickhouse_counts_rows(catalog, now):
    ch, _ = _ch(fixture_events(now), has_sample_rate=False)
    body = await human_traffic(ch, SITE, ExportQuery("24h", "day", "get"), catalog, now)
    assert _routes(body)["/"]["human"] == 80  # weight 1 fallback, no error


def test_window_alignment_and_validation():
    now = datetime(2026, 10, 15, 13, 37, 5)
    win = export_window(ExportQuery("7d", "day", "get"), now)
    assert (win.start, win.end, win.count) == (
        datetime(2026, 10, 8), datetime(2026, 10, 16), 8,
    )
    win = export_window(ExportQuery("24h", "hour", "get"), now)
    assert (win.start, win.end, win.count) == (
        datetime(2026, 10, 14, 13), datetime(2026, 10, 15, 14), 25,
    )
    with pytest.raises(ExportParamError):
        export_window(ExportQuery("1h", "day", "get"), now)
    with pytest.raises(ExportParamError):
        export_window(ExportQuery("90d", "day", "get"), now)


def test_window_covers_the_whole_range_right_after_midnight():
    now = datetime(2026, 10, 16, 0, 1, 58)
    win = export_window(ExportQuery("24h", "day", "get"), now)
    assert (win.start, win.end, win.count) == (
        datetime(2026, 10, 15), datetime(2026, 10, 17), 2,
    )
    assert win.start <= now - timedelta(hours=24)


def test_demo_payload_is_deterministic_and_consistent():
    now = datetime(2026, 10, 15, 13, 0, 0)
    q = ExportQuery("7d", "day", "get")
    a, b = demo_human_traffic(q, "site_x", now), demo_human_traffic(q, "site_x", now)
    assert a == b and a["demo"] is True
    for row in a["rows"]:
        assert row["requests"] == row["human"] + row["automated"]
        assert row["automated"] == row["verifiedBots"] + row["unverifiedAutomation"] + row[
            "unknown"]
    assert sum(r["requests"] for r in a["routes"]) == a["totals"]["requests"]


# --------------------------------------------------------------------------
# CSV
# --------------------------------------------------------------------------

def test_csv_header_is_stable_and_cells_escaped():
    body = {"rows": [{
        "periodStart": "2026-10-15T00:00:00Z", "route": '/a,"b"', "requests": 10,
        "human": 7, "automated": 3, "automatedShare": 0.3, "verifiedBots": 1,
        "unverifiedAutomation": 2, "unknown": 0, "automatedBlocked": 1,
        "topAutomatedFamilies": [{"family": "raw:scrapy", "requests": 2},
                                 {"family": "GPTBot", "requests": 1}],
    }, {
        "periodStart": "2026-10-15T00:00:00Z", "route": "=HYPERLINK(1)", "requests": 0,
        "human": 0, "automated": 0, "automatedShare": 0.0, "verifiedBots": 0,
        "unverifiedAutomation": 0, "unknown": 0, "automatedBlocked": 0,
        "topAutomatedFamilies": [],
    }]}
    text = to_csv(body)
    assert text.splitlines()[0] == (
        "period_start,route,total_requests,human_requests,automated_requests,"
        "automated_share,verified_bot_requests,unverified_automation_requests,"
        "unknown_requests,automated_blocked_requests,top_automated_families"
    )
    assert '"/a,""b"""' in text
    parsed = list(csv.DictReader(io.StringIO(text)))
    assert tuple(parsed[0]) == CSV_COLUMNS
    assert parsed[0]["route"] == '/a,"b"'
    assert parsed[0]["automated_share"] == "0.3000"
    assert parsed[0]["top_automated_families"] == "raw:scrapy=2;GPTBot=1"
    assert parsed[1]["route"] == "'=HYPERLINK(1)"  # no formula injection


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------

async def test_api_demo_fallback_json_and_csv(open_client):
    resp = await open_client.get("/api/v1/export/human-traffic")
    assert resp.status_code == 200
    assert resp.headers["x-fencepost-demo"] == "1"
    body = resp.json()
    assert body["demo"] is True and body["range"] == "7d" and body["granularity"] == "day"
    assert body["rows"] and body["routes"] and body["totals"]["requests"] > 0
    resp = await open_client.get(
        "/api/v1/export/human-traffic", params={"format": "csv", "granularity": "hour",
                                                "range": "24h"}
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]
    assert resp.text.splitlines()[0] == ",".join(CSV_COLUMNS)


async def test_api_clickhouse_error_never_500s(open_app, open_client):
    open_app.state.settings.clickhouse_url = CH_URL
    open_app.state.clickhouse_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(500, text="boom"))
    )
    try:
        resp = await open_client.get("/api/v1/export/human-traffic", params={"format": "csv"})
        assert resp.status_code == 200
        assert resp.headers["x-fencepost-demo"] == "1"
    finally:
        open_app.state.settings.clickhouse_url = None
        open_app.state.clickhouse_client = None


@pytest.mark.parametrize("params", [
    {"range": "1h", "granularity": "day"},
    {"range": "90d"},
    {"granularity": "week"},
    {"format": "xlsx"},
    {"methods": "head"},
])
async def test_api_rejects_bad_params(open_client, params):
    resp = await open_client.get("/api/v1/export/human-traffic", params=params)
    assert resp.status_code == 422


async def test_api_live_scoped_to_the_resolved_site(open_app, open_client):
    site = open_app.state.demo_site_id
    now = utcnow().replace(microsecond=0)
    events = fixture_events(now, site) + fixture_events(now, "site_someone_else")
    store = EventStore(events)
    open_app.state.settings.clickhouse_url = CH_URL
    open_app.state.clickhouse_client = httpx.AsyncClient(transport=httpx.MockTransport(store))
    try:
        resp = await open_client.get("/api/v1/export/human-traffic", params={"range": "24h"})
        body = resp.json()
        assert resp.status_code == 200 and "demo" not in body
        assert "x-fencepost-demo" not in resp.headers
        assert body["site"] == site
        assert body["totals"]["human"] == 900  # one site only, not 1800
        resp = await open_client.get(
            "/api/v1/export/human-traffic", params={"range": "24h", "format": "csv"}
        )
        rows = list(csv.DictReader(io.StringIO(resp.text)))
        assert {r["route"] for r in rows} == {"/", "/blog/*", "/docs/*"}
        assert sum(int(r["human_requests"]) for r in rows) == 900
    finally:
        open_app.state.settings.clickhouse_url = None
        open_app.state.clickhouse_client = None


async def test_api_requires_auth_and_membership(client, app):
    resp = await client.get("/api/v1/export/human-traffic")
    assert resp.status_code == 401
    owner = await login(client, app, "a@example.com")
    created = await client.post(
        f"/api/v1/orgs/{owner['orgs'][0]['id']}/sites", json={"name": "A"}
    )
    site_a = created.json()["id"]
    resp = await client.get("/api/v1/export/human-traffic", params={"site": site_a})
    assert resp.status_code == 200 and resp.json()["site"] == site_a
    await login(client, app, "b@example.com")
    resp = await client.get("/api/v1/export/human-traffic", params={"site": site_a})
    assert resp.status_code == 403


def test_every_csv_cell_and_family_part_is_neutralised():
    from fencepost_control.services import crawl_statements
    from fencepost_control.services.export import to_csv

    body = {"rows": [{
        "periodStart": "2026-10-01", "route": "/x", "requests": 1, "human": 0, "automated": 1,
        "automatedShare": 1.0, "verifiedBots": 0, "unverifiedAutomation": 1, "unknown": 0,
        "automatedBlocked": 0,
        "topAutomatedFamilies": [{"family": "gptbot", "requests": 1},
                                 {"family": "=HYPERLINK(\"x\")", "requests": 1}],
    }]}
    assert ";'=HYPERLINK" in to_csv(body)
    line = crawl_statements.csv_line(
        {"receipt": "r1", "ts": "t", "family": "@evil", "name": "+cmd", "path": "-p",
         "priceMicros": 2000, "currency": "EUR"}, "=op", "site")
    assert "'@evil" in line and "'+cmd" in line and "'-p" in line and "'=op" in line
