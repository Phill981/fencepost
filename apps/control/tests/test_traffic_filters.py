"""GET /api/v1/traffic: server-side filters, class predicate, keyset paging.

The ClickHouse side is tests/sqlmini.py, which executes the SQL text the
service actually sends (parameters bound from ``param_*``) over raw event
rows, so these tests exercise the real WHERE/ORDER BY/LIMIT, not canned rows.
"""

import itertools
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import dashboard_stats as stats
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.classification import (
    VERDICT_CLASSES,
    catalog_params,
    class_predicate_sql,
    classify_event,
)
from fencepost_control.services.clickhouse import ClickHouse, window_for
from fencepost_control.services.dashboard_stats import CatalogFamily
from fencepost_control.services.emailer import ConsoleEmailer

from .sqlmini import SqlStore, evaluate, event, parse_expr

NOW = datetime(2026, 10, 14, 12, 0, 0)
SITE = "site_w"


def _fam(slug, name, operator, purpose):
    return CatalogFamily(slug=slug, name=name, operator=operator, purpose=purpose, doc_url=None)


GOOGLEBOT = _fam("googlebot", "Googlebot", "Google", "search_engine")
GPTBOT = _fam("gptbot", "GPTBot", "OpenAI", "ai_training")
OAI_SEARCH = _fam("oai-searchbot", "OAI-SearchBot", "OpenAI", "ai_search")
CATALOG = {
    "googlebot": GOOGLEBOT,
    "google:googlebot": GOOGLEBOT,
    "gptbot": GPTBOT,
    "openai:gptbot": GPTBOT,
    "oai-searchbot": OAI_SEARCH,
    "openai:oai-searchbot": OAI_SEARCH,
}
POLICY = {"routes": [], "default_actions": {}}


def _ago(minutes: float) -> datetime:
    return NOW - timedelta(minutes=minutes)


def dataset() -> list[dict]:
    """Events within the 24h window ending at NOW (ids sort like their age)."""
    return [
        event(_ago(1), request_id="r01", family="", score=5, route="/", sample_rate=10),
        event(_ago(2), request_id="r02", family="google:googlebot", verified=1, score=3,
              route="/docs/a", asn=15169, country="US"),
        event(_ago(3), request_id="r03", family="openai:gptbot", verified=1, score=10,
              route="/blog/x", asn=16509, country="US", verdict="block"),
        event(_ago(4), request_id="r04", family="scrapy", score=90, route="/blog/y",
              asn=24940, country="DE", verdict="block"),
        event(_ago(5), request_id="r05", family="", score=50, route="/blogger"),
        event(_ago(6), request_id="r06", family="openai:gptbot", verified=0, score=70,
              route="/docs", asn=24940),
        event(_ago(7), request_id="r07", family="oai-searchbot", verified=1, score=8,
              route="/docs/b", country="FR", verdict="limit"),
        event(_ago(8), request_id="r08", family="unknown", score=100, route="/pricing"),
        # another site and outside the window: never listed
        event(_ago(9), request_id="x01", site_id="site_other", family="", score=1),
        event(NOW - timedelta(days=3), request_id="x02", family="", score=1),
    ]


async def page(events, now=NOW, **params) -> tuple[dict, SqlStore]:
    store = SqlStore(events)
    client = httpx.AsyncClient(transport=httpx.MockTransport(store))
    ch = ClickHouse("http://ch:8123/", client=client)
    query = stats.parse_traffic_query(params.pop("range", "24h"), **params)
    return await stats.traffic(ch, SITE, query, CATALOG, POLICY, now=now), store


def ids(body: dict) -> list[str]:
    return [r["id"] for r in body["rows"]]


# --------------------------------------------------------------------------
# Class predicate: SQL and Python agree
# --------------------------------------------------------------------------

FAMILIES = [
    "", " ", "unknown", " UNKNOWN ", "-", "none", "None",
    "googlebot", "GoogleBot", "google:googlebot", "x:googlebot", "a:b:googlebot",
    "googlebot:x", "gptbot", "openai:gptbot", "gptbot:googlebot", "oai-searchbot",
    "openai:oai-searchbot", "scrapy", "curl", "weird:thing", ":", "googlebot:",
]


def _purposes(catalog):
    return {k: f.purpose for k, f in catalog.items()}


@pytest.mark.parametrize("catalog", [CATALOG, {}, {"gptbot:googlebot": GPTBOT, **CATALOG}])
def test_class_predicate_agrees_with_classify_event(catalog):
    keys, search = catalog_params(_purposes(catalog))
    params = {
        "cat_keys": "[" + ",".join(f"'{k}'" for k in keys) + "]",
        "cat_search": "[" + ",".join(f"'{k}'" for k in search) + "]",
    }
    preds = {c: parse_expr(class_predicate_sql(c)) for c in VERDICT_CLASSES}
    checked = 0
    for family, verified, score in itertools.product(FAMILIES, (0, 1), (0, 5, 19, 20, 21, 99, 100)):
        row = {"family": family, "verified": verified, "score": score}
        expected = classify_event(family, bool(verified), score, stats._purpose(catalog, family))
        matched = [c for c, node in preds.items() if evaluate(node, row, params)]
        assert matched == [expected], (family, verified, score, matched, expected)
        checked += 1
    assert checked == len(FAMILIES) * 14


def test_class_predicate_rejects_unknown_class_and_carries_no_literals():
    with pytest.raises(ValueError):
        class_predicate_sql("robots")
    sql = class_predicate_sql("verified_search")
    assert "{cat_keys:Array(String)}" in sql and "{cat_search:Array(String)}" in sql
    assert "googlebot" not in sql  # the catalog only ever travels as parameters


async def test_cls_filter_matches_python_classification_per_class():
    events = dataset()
    for cls in VERDICT_CLASSES:
        body, _ = await page(events, cls=cls)
        expected = [
            e["request_id"] for e in events
            if e["site_id"] == SITE and e["ts"] > NOW - timedelta(hours=1)
            and classify_event(e["family"], bool(e["verified"]), e["score"],
                               stats._purpose(CATALOG, e["family"])) == cls
        ]
        assert ids(body) == expected, cls
        assert all(r["verdict"] == cls for r in body["rows"])
    both, _ = await page(events, cls="human,unknown")
    assert ids(both) == ["r01", "r05", "r08"]


# --------------------------------------------------------------------------
# Field filters
# --------------------------------------------------------------------------

async def test_unfiltered_page_is_site_and_window_scoped_newest_first():
    body, _ = await page(dataset())
    assert ids(body) == [f"r0{i}" for i in range(1, 9)]
    assert body["nextCursor"] is None
    assert set(body["rows"][0]) == {
        "id", "ts", "family", "verdict", "route", "asn", "country", "score",
        "action", "monitor", "sparkline", "signals", "policyFired",
    }


async def test_family_filter_accepts_display_names_and_event_ids():
    events = dataset()
    for value in ("GPTBot", "gptbot", "openai:gptbot", "OPENAI:GPTBOT"):
        body, _ = await page(events, family=value)
        assert ids(body) == ["r03", "r06"], value
    assert ids((await page(events, family="scrapy"))[0]) == ["r04"]
    # "unknown" is what the table shows for requests without a family
    assert ids((await page(events, family="unknown"))[0]) == ["r01", "r05", "r08"]


async def test_verdict_is_the_action_and_legacy_class_values_map_to_cls():
    events = dataset()
    assert ids((await page(events, verdict="block"))[0]) == ["r03", "r04"]
    assert ids((await page(events, verdict="limit"))[0]) == ["r07"]
    legacy, _ = await page(events, verdict="verified_search")
    assert ids(legacy) == ["r02"]
    with pytest.raises(ValueError):
        stats.parse_traffic_query("24h", verdict="explode")


async def test_route_pattern_semantics():
    events = dataset()
    assert ids((await page(events, route="/blog/*"))[0]) == ["r03", "r04"]  # not /blogger
    assert ids((await page(events, route="/docs"))[0]) == ["r06"]  # exact
    assert ids((await page(events, route="/docs/*"))[0]) == ["r02", "r07"]
    assert ids((await page(events, route="/docs*"))[0]) == ["r02", "r06", "r07"]
    assert ids((await page(events, route="/blog*"))[0]) == ["r03", "r04", "r05"]
    # a literal "*" route (templated events) still matches its own pattern
    templ = [event(_ago(1), request_id="t1", route="/blog/*")]
    assert ids((await page(templ, route="/blog/*"))[0]) == ["t1"]


async def test_country_and_asn_filters():
    events = dataset()
    assert ids((await page(events, country="us"))[0]) == ["r02", "r03"]
    for value in ("AS24940", "24940", "as24940", "AS24940 Hetzner Online"):
        assert ids((await page(events, asn=value))[0]) == ["r04", "r06"], value
    with pytest.raises(ValueError):
        stats.parse_traffic_query("24h", asn="Hetzner")


async def test_free_text_matches_route_family_and_asn_case_insensitively():
    events = dataset()
    assert ids((await page(events, q="BLOG"))[0]) == ["r03", "r04", "r05"]
    assert ids((await page(events, q="gpt"))[0]) == ["r03", "r06"]  # event family id
    assert ids((await page(events, q="searchbot"))[0]) == ["r07"]
    assert ids((await page(events, q="hetzner"))[0]) == ["r04", "r06"]  # ASN org name
    assert ids((await page(events, q="as1516"))[0]) == ["r02"]  # ASN number text
    assert ids((await page(events, q="%"))[0]) == []  # wildcards are literals
    assert ids((await page(events, q="_"))[0]) == []


async def test_from_to_window_narrows_within_the_range():
    events = dataset()
    body, store = await page(
        events, from_="2026-10-14T11:54:30Z", to="2026-10-14T11:57:30+00:00"
    )
    assert ids(body) == ["r03", "r04", "r05"]
    rows_sql, params = store.sent[0]
    assert params["from"] == "2026-10-14 11:54:30" and params["to"] == "2026-10-14 11:57:30"
    # a window starting before the range is clamped to the range start
    wide, store = await page(events, range="1h", from_="2026-10-10T00:00:00Z")
    assert ids(wide) == [f"r0{i}" for i in range(1, 9)]
    assert store.sent[0][1]["from"] == "2026-10-14 11:05:00"
    empty, store = await page(events, from_="2026-10-14T11:58:00Z", to="2026-10-14T11:58:00Z")
    assert empty == {"rows": [], "nextCursor": None, "totalApprox": 0}
    assert store.sent == []  # nothing to ask ClickHouse
    with pytest.raises(ValueError):
        stats.parse_traffic_query("24h", from_="yesterday")


async def test_score_range():
    events = dataset()
    assert ids((await page(events, score_min=85, score_max=100))[0]) == ["r04", "r08"]
    assert ids((await page(events, score_min=0, score_max=20))[0]) == ["r01", "r02", "r03", "r07"]
    assert ids((await page(events, score_min=50, score_max=55))[0]) == ["r05"]
    with pytest.raises(ValueError):
        stats.parse_traffic_query("24h", score_min=101)


# --------------------------------------------------------------------------
# Keyset paging, limits, totals
# --------------------------------------------------------------------------

def _tied_events() -> list[dict]:
    same = _ago(3)
    events = [event(same, request_id=f"tie{i:02d}", family="scrapy", score=i % 3 * 40)
              for i in range(25)]
    events += [event(_ago(1 + i / 10), request_id=f"lone{i}", family="scrapy", score=40)
               for i in range(6)]
    return events


async def _walk(events, **params) -> list[str]:
    seen, cursor = [], None
    for _ in range(50):
        body, _store = await page(events, cursor=cursor, **params)
        seen += ids(body)
        cursor = body["nextCursor"]
        if cursor is None:
            return seen
    raise AssertionError("pagination did not terminate")


async def test_cursor_pagination_is_stable_with_ts_ties():
    events = _tied_events()
    full, _ = await page(events, limit=500)
    walked = await _walk(events, limit=7)
    assert walked == ids(full)
    assert len(walked) == len(set(walked)) == 31
    # ties on ts are ordered by request_id, descending like ts
    ties = [i for i in walked if i.startswith("tie")]
    assert ties == sorted(ties, reverse=True)
    asc = await _walk(events, limit=4, dir_="asc")
    assert asc == list(reversed(walked))


async def test_cursor_pagination_by_other_sort_keys():
    events = _tied_events()
    for sort in ("score", "route", "action", "country"):
        for direction in ("asc", "desc"):
            full, _ = await page(events, sort=sort, dir_=direction, limit=500)
            walked = await _walk(events, sort=sort, dir_=direction, limit=6)
            assert walked == ids(full), (sort, direction)
            assert len(set(walked)) == 31
    scores = [r["score"] for r in (await page(events, sort="score", dir_="asc"))[0]["rows"]]
    assert scores == sorted(scores)


async def test_cursor_from_another_sort_or_garbage_is_rejected():
    body, _ = await page(_tied_events(), limit=5)
    cursor = body["nextCursor"]
    assert cursor and "tie" not in cursor  # opaque
    with pytest.raises(ValueError):
        stats.parse_traffic_query("24h", cursor=cursor, sort="score")
    for bad in ("garbage", "e30", stats.encode_cursor("ts", "desc", None, "nope", "x")):
        with pytest.raises(ValueError):
            stats.parse_traffic_query("24h", cursor=bad)


async def test_limit_defaults_to_100_and_is_capped_at_500():
    events = [event(_ago(i / 100), request_id=f"e{i:04d}") for i in range(620)]
    body, store = await page(events)
    assert len(body["rows"]) == 100 and body["nextCursor"]
    assert "LIMIT 101 FORMAT JSON" in store.sent[0][0]
    body, store = await page(events, limit=10_000)
    assert len(body["rows"]) == 500
    assert "LIMIT 501 FORMAT JSON" in store.sent[0][0]
    body, _ = await page(events, limit=0)
    assert len(body["rows"]) == 1
    assert body["totalApprox"] == 620


async def test_injection_attempts_stay_parameters():
    events = dataset()
    attacks = {
        "family": "x' OR 1=1 --",
        "route": "/a') OR ('1'='1*",
        "country": "US' OR '1'='1",
        "q": "'; DROP TABLE events; --",
    }
    for key, value in attacks.items():
        body, store = await page(events, **{key: value})
        assert body["rows"] == [] and body["totalApprox"] == 0, key
        for sql, _params in store.sent:
            assert "DROP" not in sql and "1=1" not in sql and "'1'='1" not in sql, key
    # the Array(String) parameter for a quote-laden family is escaped, still one element
    _, store = await page(events, family="o'brien\\bot")
    assert store.sent[0][1]["fam_raw"] == "['o\\'brien\\\\bot']"


async def test_total_approx_is_weighted_by_sample_rate():
    events = [
        event(_ago(1), request_id="a", family="", score=5, sample_rate=10),
        event(_ago(2), request_id="b", family="", score=5, sample_rate=10),
        event(_ago(3), request_id="c", family="scrapy", score=90, sample_rate=1),
    ]
    body, store = await page(events, limit=1)
    assert body["totalApprox"] == 21  # 2 kept plain allows stand for 20 requests
    assert len(body["rows"]) == 1
    total_sql = store.sent[1][0]
    assert total_sql.startswith("SELECT sum(sample_rate) AS c FROM events WHERE")
    assert all("count()" not in sql for sql, _ in store.sent)
    human, _ = await page(events, cls="human")
    assert human["totalApprox"] == 20


# --------------------------------------------------------------------------
# HTTP layer + demo fallback
# --------------------------------------------------------------------------

@pytest.fixture
async def open_client():
    settings = Settings(
        _env_file=None, environment="test", database_url="sqlite+aiosqlite://",
        secret_key="test-secret", internal_token="dev-internal-token", auto_create_db=False,
        enable_scheduler=False, resend_api_key=None, github_client_id=None,
        github_client_secret=None, stripe_secret_key=None, clickhouse_url=None,
        open_dashboard=True,
    )
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app(settings=settings, engine=engine)
    app.state.emailer = ConsoleEmailer()
    app.state.stripe = FakeStripe()
    app.state.notifier = RecordingNotifier()
    async with app.state.sessionmaker() as session:
        await seed_bot_families(session)
        await seed_demo(session)
        await session.commit()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    await engine.dispose()


async def test_demo_fallback_applies_the_same_filters_and_paging(open_client):
    full = (await open_client.get("/api/v1/traffic?range=24h")).json()
    assert full["demo"] is True and full["totalApprox"] == 60
    some = next(r for r in full["rows"] if r["verdict"] == "verified_search")
    body = (await open_client.get("/api/v1/traffic?range=24h&cls=verified_search")).json()
    assert body["rows"] and all(r["verdict"] == "verified_search" for r in body["rows"])
    assert body["totalApprox"] == len(body["rows"])
    fam = (
        await open_client.get("/api/v1/traffic", params={"range": "24h", "family": some["family"]})
    ).json()
    assert all(r["family"] == some["family"] for r in fam["rows"])
    walked, cursor = [], None
    while True:
        url = "/api/v1/traffic?range=24h&limit=9" + (f"&cursor={cursor}" if cursor else "")
        resp = (await open_client.get(url)).json()
        walked += [r["id"] for r in resp["rows"]]
        cursor = resp["nextCursor"]
        if not cursor:
            break
    assert walked == [r["id"] for r in full["rows"]]
    hi = (await open_client.get("/api/v1/traffic?range=24h&score_min=60&score_max=100")).json()
    assert hi["rows"] and all(r["score"] >= 0.6 for r in hi["rows"])


async def test_bad_parameters_answer_400(open_client):
    for qs in ("cls=robots", "score_min=200", "from=yesterday", "sort=family",
               "dir=up", "cursor=garbage", "asn=Hetzner", "verdict=explode"):
        resp = await open_client.get(f"/api/v1/traffic?range=24h&{qs}")
        assert resp.status_code == 400, qs
        assert resp.json()["detail"]


def test_window_math_matches_range_window():
    q = stats.parse_traffic_query("1h")
    win = window_for("1h", now=NOW)
    assert stats._effective_window(q, win) == (win.start, win.end)
