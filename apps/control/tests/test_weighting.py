"""Every request-volume number is sample-weighted (sum(sample_rate)), not a row count.

The SDKs keep 1-in-10 plain allows (``sample_rate = 10``) and every block /
limit / flagged allow (``sample_rate = 1``). One fixture of raw events runs
through the real service code; the ClickHouse side is either

* ``emulator`` (always): tests/chfake.py executes the SQL each service sends
  against the raw rows, so ``count()`` and ``sum(sample_rate)`` give different
  answers exactly as they would in ClickHouse; or
* ``clickhouse`` (when FENCEPOST_TEST_CLICKHOUSE_URL is set, e.g.
  ``http://fencepost:fencepost@localhost:18123``): a throwaway database built
  from infra/clickhouse/*.sql on a real server — same assertions.

The fixture (real requests vs rows):

  humans      90 rows x 10 =  900   ("/" 800, "/blog/*" 100), 3 distinct UAs
  raw:scrapy 100 rows x  1 =  100   "/blog/*", blocked, 2 ip_prefixes
  googlebot   20 rows x 10 =  200   "/docs/*", verified search engine
  gptbot       5 rows x 10 =   50   "/blog/*", verified AI crawler
  ------------------------------------------------------------------
  total      215 rows      = 1250   automated 350 = 28.0 %  (rows: 58.1 %)
"""

import json
import os
import re
import time
import uuid
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.models import Site
from fencepost_control.services import clickhouse as chmod
from fencepost_control.services.anomaly import (
    MIN_BASELINE_EVENTS,
    compute_baseline,
    fetch_hourly_data,
    find_anomalies,
)
from fencepost_control.services.clickhouse import WEIGHT, ClickHouse, ClickHouseError
from fencepost_control.services.dashboard_stats import (
    classification_series,
    families_list,
    group_volumes,
    http_mix,
    ja4_rows,
    observed_routes,
    overview_stats,
    route_breakdowns,
    score_distribution,
    sdk_health,
)
from fencepost_control.services.digest import compose_digest
from fencepost_control.services.portfolio import SiteInfo, portfolio_live
from fencepost_control.services.report import public_report
from fencepost_control.services.theft import (
    _seed_catalog,
    find_fast_scrapes,
    fresh_route_hits,
    most_scraped,
)
from fencepost_control.services.visibility import visibility_live
from tests.chfake import EventStore, _fmt_ts, event

SITE = "site_w"
REPO = Path(__file__).resolve().parents[3]
MIGRATIONS = sorted((REPO / "infra" / "clickhouse").glob("[0-9][0-9][0-9]_*.sql"))
REAL_CH = os.environ.get("FENCEPOST_TEST_CLICKHOUSE_URL")


def fixture_events(now) -> list[dict]:
    t = now - timedelta(hours=2)
    rows = []
    for i in range(90):
        rows.append(event(
            t, request_id=f"h{i}", route="/" if i < 80 else "/blog/*", ua_hash=1 + i % 3,
            sample_rate=10,
        ))
    for i in range(100):
        rows.append(event(
            t, request_id=f"s{i}", route="/blog/*", family="raw:scrapy", score=90,
            verdict="block", ja4="ja4_scrapy", ua_hash=99,
            ip_prefix="198.51.100.0/24" if i % 2 else "203.0.113.0/24",
        ))
    for i in range(20):
        rows.append(event(
            t, request_id=f"g{i}", route="/docs/*", family="google:googlebot", verified=1,
            ja4="ja4_google", ua_hash=7, sample_rate=10,
        ))
    for i in range(5):
        rows.append(event(
            t, request_id=f"o{i}", route="/blog/*", family="openai:gptbot", verified=1,
            ja4="ja4_openai", ua_hash=8, sample_rate=10,
        ))
    return rows


# --------------------------------------------------------------------------
# Backends
# --------------------------------------------------------------------------

def _statements(path: Path) -> list[str]:
    body = "\n".join(
        line for line in path.read_text().splitlines() if not line.strip().startswith("--")
    )
    return [s.strip() for s in body.split(";") if s.strip()]


class RealClickHouse:
    """Throwaway databases on a real server, built from the repo migrations."""

    def __init__(self, url: str):
        self.url = url.rstrip("/")
        self.dbs: list[str] = []

    def _post(self, sql: str, db: str | None = None, body: str | None = None) -> None:
        params = {"database": db} if db else {}
        if body is not None:
            params["query"] = sql
            params["input_format_skip_unknown_fields"] = "1"
        resp = httpx.post(
            self.url + "/", params=params, content=body if body is not None else sql, timeout=30
        )
        assert resp.status_code == 200, resp.text

    def make(self, events: list[dict], has_sample_rate: bool) -> ClickHouse:
        db = f"fp_wtest_{uuid.uuid4().hex[:10]}"
        self.dbs.append(db)
        self._post(f"CREATE DATABASE {db}")
        for path in MIGRATIONS:
            if not has_sample_rate and path.name >= "002":
                break
            for stmt in _statements(path):
                self._post(stmt, db)
        if events:
            lines = "\n".join(json.dumps({**e, "ts": _fmt_ts(e["ts"])}) for e in events)
            self._post("INSERT INTO events FORMAT JSONEachRow", db, body=lines)
        return ClickHouse(f"{self.url}/?database={db}")

    def close(self) -> None:
        for db in self.dbs:
            httpx.post(self.url + "/", content=f"DROP DATABASE IF EXISTS {db}", timeout=30)


@pytest.fixture(params=["emulator", "clickhouse"])
def make_ch(request):
    """``make_ch(events, has_sample_rate=True) -> (ClickHouse, EventStore | None)``."""
    if request.param == "clickhouse":
        if not REAL_CH:
            pytest.skip("set FENCEPOST_TEST_CLICKHOUSE_URL to run against a real ClickHouse")
        real = RealClickHouse(REAL_CH)
        request.addfinalizer(real.close)
        return lambda events, has_sample_rate=True: (real.make(events, has_sample_rate), None)

    def emulated(events, has_sample_rate=True):
        store = EventStore(events, has_sample_rate=has_sample_rate)
        client = httpx.AsyncClient(transport=httpx.MockTransport(store))
        return ClickHouse("http://fp:fencepost@ch:8123/?database=fp", client=client), store

    return emulated


@pytest.fixture
def catalog():
    return _seed_catalog()


@pytest.fixture
def lab(make_ch):
    now = utcnow().replace(microsecond=0)
    ch, store = make_ch(fixture_events(now))
    return ch, now


# --------------------------------------------------------------------------
# Dashboard numbers
# --------------------------------------------------------------------------

async def test_overview_counts_real_requests(lab, catalog):
    ch, _ = lab
    body = await overview_stats(ch, SITE, "24h", catalog)
    assert body["requests"] == 1250  # rows: 215
    assert body["automatedPct"] == 28.0  # rows: 58.1
    assert body["blocked"] == 100
    assert body["verifiedPct"] == 71.4  # (200 + 50) / 350; rows: 25 / 125 = 20.0


async def test_classification_series_weighted(lab, catalog):
    ch, _ = lab
    body = await classification_series(ch, SITE, "24h", catalog)
    totals: dict[str, int] = {}
    for point in body["current"]:
        for cls, n in point["counts"].items():
            totals[cls] = totals.get(cls, 0) + n
    assert totals["human"] == 900
    assert totals["verified_search"] == 200
    assert totals["verified_ai_crawler"] == 50
    assert totals["unverified_automation"] == 100
    assert sum(totals.values()) == 1250
    assert all(n == 0 for p in body["previous"] for n in p["counts"].values())


async def test_families_ranked_by_real_requests(lab, catalog):
    ch, _ = lab
    fams = await families_list(ch, SITE, catalog, {})
    # Row counts would rank raw:scrapy (100) above Googlebot (20) and GPTBot (5).
    assert [(f["name"], f["requests"]) for f in fams] == [
        ("Googlebot", 200), ("raw:scrapy", 100), ("GPTBot", 50),
    ]
    assert fams[0]["verifiedPct"] == 100.0
    assert sum(fams[0]["trend"]) == 200


async def test_route_breakdowns_and_observed_routes_weighted(lab, catalog):
    ch, _ = lab
    routes = {r["pattern"]: r for r in await route_breakdowns(ch, SITE, "24h", catalog)}
    assert routes["/"]["requests"] == 800
    assert routes["/blog/*"]["requests"] == 250
    assert routes["/blog/*"]["counts"]["human"] == 100
    assert routes["/blog/*"]["counts"]["unverified_automation"] == 100
    assert routes["/blog/*"]["counts"]["verified_ai_crawler"] == 50
    assert routes["/docs/*"]["requests"] == 200
    observed = [r["pattern"] for r in await observed_routes(ch, SITE)]
    assert observed == ["/", "/blog/*", "/docs/*"]  # rows: /blog/* (115) first


async def test_score_bins_http_mix_and_group_volumes_weighted(lab, catalog):
    ch, _ = lab
    bins = {b["from"]: b["count"] for b in await score_distribution(ch, SITE, "24h")}
    assert bins[5] == 1150  # score 5: humans + verified bots, all sampled
    assert bins[90] == 100
    mix = await http_mix(ch, SITE, "24h")
    assert mix["methods"] == [{"method": "GET", "requests": 1250}]
    assert mix["statuses"] == [{"klass": "2xx", "requests": 1250}]
    assert mix["modes"]["monitor"] == 1250
    volumes = await group_volumes(ch, SITE, catalog)
    assert volumes["search_engine"] == 200
    assert volumes["ai_training"] == 50
    assert volumes["unverified_automation"] == 100


async def test_distinct_counts_stay_unweighted(lab, catalog):
    ch, _ = lab
    by_ja4 = {r["ja4"]: r for r in await ja4_rows(ch, SITE, "24h")}
    browser = by_ja4["ja4_browser"]
    assert browser["requests"] == 900  # volume: weighted
    assert browser["verdicts"] == {"allow": 900, "limit": 0, "block": 0}
    assert browser["distinctUserAgents"] == 3  # identities: never x10
    assert browser["distinctFamilies"] == 1
    assert by_ja4["ja4_scrapy"]["verdicts"]["block"] == 100

    vis = await visibility_live(ch, SITE, "24h", catalog, {})
    google = next(f for f in vis["families"] if f["name"] == "Googlebot")
    assert google["requests"] == 200
    assert google["routes"] == 1  # distinct routes: unweighted

    scraped = await most_scraped(ch, SITE, catalog=catalog)
    assert scraped[0]["families"] == 2  # distinct families: unweighted


@pytest.mark.parametrize("has_sample_rate", [True, False])
async def test_sdk_health_weights_decisions_but_reports_rows(make_ch, has_sample_rate):
    now = utcnow().replace(microsecond=0) - timedelta(minutes=5)
    events = [event(now, fastpath=1, latency_us=200, sample_rate=10) for _ in range(10)]
    events += [event(now, fastpath=0, latency_us=5000) for _ in range(10)]
    if not has_sample_rate:
        events = [{k: v for k, v in e.items() if k != "sample_rate"} for e in events]
    ch, store = make_ch(events, has_sample_rate=has_sample_rate)
    if store is not None:
        pytest.skip("quantileTDigestWeighted needs a real ClickHouse")
    body = await sdk_health(ch, SITE)
    assert body["eventsSampled"] == 20  # rows the pipeline delivered: unweighted
    if has_sample_rate:
        assert body["fastPathRatio"] == 0.909  # 100 / 110 real decisions; rows: 0.5
        assert body["decisionP50Ms"] == 0.2  # the median real decision is a fast one
    else:
        assert body["fastPathRatio"] == 0.5


async def test_configured_database_survives_query_params():
    seen = []

    def handler(request):
        seen.append(request.url)
        return httpx.Response(200, json={"data": []})

    ch = ClickHouse("http://u:p@ch:8123/?database=fp", client=httpx.AsyncClient(
        transport=httpx.MockTransport(handler)))
    await ch.rows("SELECT 1 FORMAT JSON", {"site": "x"})
    assert seen[0].params["database"] == "fp"
    assert seen[0].params["param_site"] == "x"


# --------------------------------------------------------------------------
# Portfolio, public report, digest, content theft
# --------------------------------------------------------------------------

async def test_portfolio_weighted(lab, catalog):
    ch, _ = lab
    info = SiteInfo(SITE, "Weighted", ["example.com"], "active", "monitor", 0)
    body = await portfolio_live(ch, [info], "24h", catalog)
    site = body["sites"][0]
    assert site["requests"] == 1250
    assert site["automatedPct"] == 28.0
    assert site["blocked"] == 100
    assert site["blockedPct"] == 8.0  # rows: 46.5
    assert site["verifiedPct"] == 71.4
    assert site["topFamily"] == "Googlebot"  # rows: raw:scrapy
    assert sum(site["trend"]) == 1250
    assert body["totals"]["requests"] == 1250
    assert body["totals"]["automatedPct"] == 28.0


async def test_public_report_weighted(lab, catalog):
    ch, _ = lab
    body = await public_report(
        ch, SITE, catalog, range_key="7d", site="example.com", site_hidden=False
    )
    assert body["totalRequests"] == 1200  # round_sig(1250); rows: 220
    assert body["automated"] == {"pct": 28.0, "text": "28%"}
    assert body["blocked"] == {"pct": 8.0, "text": "8%"}
    classes = {c["class"]: c["pct"] for c in body["classes"]}
    assert classes["human"] == 72.0
    top = body["families"][0]
    assert top["name"] == "Googlebot"
    assert top["pct"] == 57.1  # 200 / 350 automated; rows: raw:scrapy 80%


async def test_digest_weighted(lab):
    ch, now = lab
    settings = Settings(
        _env_file=None, environment="test", database_url="sqlite+aiosqlite://",
        secret_key="s", internal_token="t", auto_create_db=False, enable_scheduler=False,
        resend_api_key=None, github_client_id=None, github_client_secret=None,
        stripe_secret_key=None, clickhouse_url=None, open_dashboard=True,
    )
    site = Site(id=SITE, org_id="org", name="example.com", domains=["example.com"],
                default_mode="monitor")
    digest = await compose_digest(ch, site, settings, now)
    assert digest.subject.endswith("1,250 requests, 28.0% automated")
    assert digest.payload["requests"] == 1250
    assert digest.payload["automated_pct"] == 28.0
    assert digest.payload["blocked"] == 100
    top_line = next(line for line in digest.body.splitlines() if "google:googlebot" in line)
    assert "200" in top_line


async def test_most_scraped_weighted(lab, catalog):
    ch, _ = lab
    rows = await most_scraped(ch, SITE, catalog=catalog)
    # /docs/* is only a verified search engine -> not "scraped".
    assert rows == [{
        "route": "/blog/*",
        "automatedRequests": 150,  # scrapy 100 + GPTBot 50; rows: 105
        "families": 2,
        "topFamily": "raw:scrapy",
        "automatedShare": 0.6,  # 150 / 250; rows: 105 / 115 = 0.913
    }]


async def test_fast_scrape_rule_counts_clients_but_weights_requests(make_ch, catalog):
    ch, store = make_ch(fixture_events(utcnow().replace(microsecond=0)))
    if store is not None:
        pytest.skip("fresh_route_hits JOINs; needs a real ClickHouse")
    findings = {f.route: f for f in find_fast_scrapes(
        await fresh_route_hits(ch, SITE, utcnow()), catalog
    )}
    blog = findings["/blog/*"]
    assert blog.reason == "prefixes"  # 2 unverified prefixes (distinct, unweighted)
    assert len(blog.families) == 2
    assert blog.automated_requests == 150  # weighted; rows: 105


async def test_fresh_route_hits_sql_is_weighted():
    sent = []

    def handler(request):
        sent.append(request.content.decode())
        return httpx.Response(200, json={"data": []})

    ch = ClickHouse("http://ch:8123", client=httpx.AsyncClient(
        transport=httpx.MockTransport(handler)))
    await fresh_route_hits(ch, SITE, utcnow())
    assert "sum(sample_rate) AS c" in sent[0]
    assert "count()" not in sent[0]


# --------------------------------------------------------------------------
# Anomaly baselines: thresholds in real requests
# --------------------------------------------------------------------------

async def test_anomaly_baselines_and_thresholds_in_real_requests(make_ch, catalog):
    hour = utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    events = []
    for h in range(1, 14 * 24 + 1):  # 14 days of 6 sampled rows/h on "/" = 60 req/h
        ts = hour - timedelta(hours=h)
        events += [event(ts + timedelta(minutes=m), site_id="site_a", sample_rate=10)
                   for m in range(6)]
    for d in range(1, 15):  # "/quiet": one sampled row a day = 14 rows, 140 requests
        events.append(event(hour - timedelta(days=d) + timedelta(minutes=30), site_id="site_a",
                            route="/quiet", sample_rate=10))
    # The observed hour: "/" 20 rows (200 req), a brand-new "/new" 25 rows (250 req).
    events += [event(hour + timedelta(minutes=m), site_id="site_a", sample_rate=10)
               for m in range(20)]
    events += [event(hour + timedelta(minutes=m), site_id="site_a", route="/new",
                     sample_rate=10) for m in range(25)]
    ch, _ = make_ch(events)

    data = await fetch_hourly_data(ch, "site_a", hour)
    base = compute_baseline(data.route_counts["/"], hour)
    assert base is not None and base.median == 60.0  # rows: 6
    assert sum(data.route_counts["/quiet"].values()) == 140 >= MIN_BASELINE_EVENTS  # rows: 14
    assert data.observed[("", "/")] == (200, 0)

    found = {(a.dimension, a.key): a for a in find_anomalies(data, hour, catalog)}
    # 60 -> 200 clears MIN_DELTA 30; in rows (6 -> 20, delta 14) it would not.
    spike = found[("route", "/")]
    assert (spike.direction, spike.observed, spike.expected) == ("spike", 200, 60.0)
    # 250 > NEW_KEY_MIN 200; 25 rows would not be "heavy".
    assert found[("route", "/new")].direction == "new"
    assert found[("route", "/new")].observed == 250


# --------------------------------------------------------------------------
# The weight expression and its missing-column fallback
# --------------------------------------------------------------------------

async def test_missing_sample_rate_falls_back_to_row_counts(make_ch, catalog):
    now = utcnow().replace(microsecond=0)
    ch, store = make_ch(
        [{k: v for k, v in e.items() if k not in ("sample_rate", "referer_host")}
         for e in fixture_events(now)],
        has_sample_rate=False,
    )
    body = await overview_stats(ch, SITE, "24h", catalog)
    assert body["requests"] == 215  # no weights known: exactly the old row counts
    assert body["automatedPct"] == 58.1
    assert ch.weight_expr() == "1"
    if store is not None:
        # First query: tried with sample_rate, failed, retried with 1. The
        # fallback is remembered: the previous-window query goes straight to 1.
        assert ["sample_rate" in q for q in store.queries] == [True, False, False]
        assert "sum(1) AS c" in store.queries[-1]
    fams = await families_list(ch, SITE, catalog, {})
    assert fams[0] == {**fams[0], "name": "raw:scrapy", "requests": 100}


async def test_fallback_expires_and_reprobes(monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(time, "monotonic", lambda: clock["t"])
    store = EventStore([event(utcnow(), sample_rate=10)], has_sample_rate=False)
    ch = ClickHouse("http://ch:8123", client=httpx.AsyncClient(
        transport=httpx.MockTransport(store)))
    sql = f"SELECT sum({WEIGHT}) AS c FROM events WHERE site_id = 'site_w' FORMAT JSON"
    assert await ch.rows(sql) == [{"c": 1}]
    assert ch.weight_expr() == "1"
    store.has_sample_rate = True  # 002 applied while running
    clock["t"] += chmod.WEIGHT_FALLBACK_TTL_S - 1
    assert await ch.rows(sql) == [{"c": 1}]  # still trusting the fallback
    clock["t"] += 2
    assert ch.weight_expr() == "sample_rate"
    assert await ch.rows(sql) == [{"c": 10}]  # re-probed: weighted again


async def test_other_errors_are_not_retried_and_marker_never_leaks():
    sent = []

    def handler(request):
        sent.append(request.content.decode())
        return httpx.Response(500, text="Code: 241. DB::Exception: Memory limit exceeded")

    ch = ClickHouse("http://ch:8123", client=httpx.AsyncClient(
        transport=httpx.MockTransport(handler)))
    with pytest.raises(ClickHouseError):
        await ch.rows(f"SELECT sum({WEIGHT}) AS c FROM events FORMAT JSON")
    assert len(sent) == 1
    assert WEIGHT not in sent[0] and "sum(sample_rate)" in sent[0]
    assert ch.weight_expr() == "sample_rate"


async def test_weight_marker_absent_means_sql_untouched():
    sent = []

    def handler(request):
        sent.append(request.content.decode())
        return httpx.Response(200, json={"data": []})

    ch = ClickHouse("http://ch:8123", client=httpx.AsyncClient(
        transport=httpx.MockTransport(handler)))
    await ch.rows("SELECT count() AS c FROM events FORMAT JSON")
    assert sent == ["SELECT count() AS c FROM events FORMAT JSON"]


# --------------------------------------------------------------------------
# Guard: no unweighted volume aggregate sneaks back in
# --------------------------------------------------------------------------

#: The only row counts left on purpose (file -> how many).
DELIBERATE_ROW_COUNTS = {
    "api/metrics.py": 1,  # fencepost_events_ingested_total: pipeline health, rows
    "services/digest.py": 1,  # _site_first_event: "is there any event at all?"
    "services/dashboard_stats.py": 1,  # sdk_health eventsSampled: rows delivered
    "services/dsr.py": 2,  # data-subject requests: the stored rows a deletion removes
}


def test_no_unweighted_volume_aggregates_in_sql():
    src = REPO / "apps" / "control" / "src" / "fencepost_control"
    found: dict[str, int] = {}
    for path in src.rglob("*.py"):
        text = path.read_text()
        # SQL strings only: ClickHouse count() / countIf / avg(…) inside quotes.
        hits = re.findall(r"[\"'][^\"'\n]*\b(?:count\(\)|countIf\(|avg\()", text)
        hits = [h for h in hits if "func." not in h]
        if hits:
            found[str(path.relative_to(src))] = len(hits)
    assert found == DELIBERATE_ROW_COUNTS


async def test_families_merges_spellings_with_the_same_id(catalog):
    now = utcnow()
    store = EventStore([
        event(now - timedelta(hours=1), site_id=SITE, family="openai:gptbot", sample_rate=10),
        event(now - timedelta(hours=2), site_id=SITE, family="openai_gptbot", sample_rate=1),
    ])
    ch = ClickHouse("http://ch:8123", client=httpx.AsyncClient(
        transport=httpx.MockTransport(store)))
    fams = await families_list(ch, SITE, catalog, {})
    assert [(f["id"], f["requests"]) for f in fams] == [("fam_openai_gptbot", 11)]
    assert sum(fams[0]["trend"]) == 11
