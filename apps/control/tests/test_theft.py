"""Content-theft radar: freshness, the 15-minute fast-scrape rule, dedupe, most-scraped.

ClickHouse is faked with httpx.MockTransport; email delivery is asserted via
the capturing ConsoleEmailer — nothing is ever sent.
"""

import logging
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.models import AlertEvent, AlertRule
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.clickhouse import ClickHouse
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.theft import (
    find_fast_scrapes,
    fresh_route_hits,
    most_scraped,
    scan_content_theft,
)

NOW = datetime(2026, 10, 15, 12, 30, 0)
FIRST = datetime(2026, 10, 15, 12, 0, 0)


def make_settings(**overrides) -> Settings:
    base = dict(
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
        dashboard_url="https://app.example.com",
    )
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
async def app():
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=make_settings(), engine=engine)
    application.state.emailer = ConsoleEmailer()
    application.state.stripe = FakeStripe()
    application.state.notifier = RecordingNotifier()
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        await seed_demo(session, "lab-owner@example.com")
        await session.commit()
    yield application
    await engine.dispose()


def fake_clickhouse(rows, status: int = 200, captured=None) -> ClickHouse:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        if status != 200:
            return httpx.Response(status, text="boom")
        return httpx.Response(200, json={"data": list(rows)})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ClickHouse("http://ch:8123/", client=client)


def hit(
    family: str,
    minutes: float,
    *,
    route: str = "/blog/new-post",
    verified: int = 0,
    low_score: int = 0,
    prefix: str = "203.0.113.0/24",
    c: int = 3,
    first: datetime = FIRST,
) -> dict:
    at = first + timedelta(minutes=minutes)
    return {
        "route": route,
        "first_seen": first.strftime("%Y-%m-%d %H:%M:%S.000"),
        "family": family,
        "verified": verified,
        "low_score": low_score,
        "ip_prefix": prefix,
        "c": c,
        "first_hit": at.strftime("%Y-%m-%d %H:%M:%S.000"),
    }


def four_scrapers() -> list[dict]:
    return [
        hit("", 0, low_score=1, prefix="198.51.100.0/24"),  # the human who first loaded it
        hit("openai:gptbot", 1, verified=1, prefix="20.15.240.0/24"),
        hit("bytedance:bytespider", 3, prefix="110.249.201.0/24"),
        hit("raw:python-requests", 6, prefix="203.0.113.0/24"),
        hit("", 8.5, prefix="203.0.113.0/24"),  # no family, high score → "unknown"
    ]


# --------------------------------------------------------------------------
# The fast-scrape rule
# --------------------------------------------------------------------------

def test_three_families_branch_and_summary():
    findings = find_fast_scrapes(four_scrapers())
    assert len(findings) == 1
    f = findings[0]
    assert f.reason == "families"
    assert f.minutes == 9
    assert f.automated_requests == 12  # the human row is not counted
    assert f.summary({}) == (
        "/blog/new-post was fetched by 4 automated clients within 9 minutes of first "
        "appearing (openai:gptbot, bytedance:bytespider, python-requests, unknown)."
    )


async def test_summary_uses_catalog_names(app):
    from fencepost_control.services.anomaly import load_catalog

    async with app.state.sessionmaker() as session:
        catalog = await load_catalog(session)
    f = find_fast_scrapes(four_scrapers(), catalog)[0]
    assert f.summary(catalog) == (
        "/blog/new-post was fetched by 4 automated clients within 9 minutes of first "
        "appearing (GPTBot, Bytespider, python-requests, unknown)."
    )


def test_two_unverified_prefixes_branch():
    rows = [
        hit("", 2, prefix="203.0.113.0/24"),
        hit("", 4, prefix="192.0.2.0/24"),
    ]
    findings = find_fast_scrapes(rows)
    assert len(findings) == 1
    assert findings[0].reason == "prefixes"
    assert findings[0].summary({}) == (
        "/blog/new-post was fetched by unverified automation from 2 networks within "
        "4 minutes of first appearing (unknown)."
    )


def test_verified_search_engines_and_humans_never_count():
    rows = [
        hit("google:googlebot", 1, verified=1, prefix="66.249.66.0/24"),
        hit("microsoft:bingbot", 2, verified=1, prefix="40.77.167.0/24"),
        hit("", 3, low_score=1, prefix="198.51.100.0/24"),  # human
        hit("", 4, low_score=1, prefix="198.51.101.0/24"),  # human
        hit("bytedance:bytespider", 5, prefix="110.249.201.0/24"),  # one real scraper
    ]
    assert find_fast_scrapes(rows) == []
    # A spoofed Googlebot is unverified automation and does count.
    spoofed = rows + [hit("spoofed:google:googlebot", 6, prefix="45.0.0.0/24")]
    assert [f.reason for f in find_fast_scrapes(spoofed)] == ["prefixes"]


def test_verified_ai_crawlers_count_as_families_not_prefixes():
    rows = [
        hit("openai:gptbot", 1, verified=1, prefix="20.15.240.0/24"),
        hit("anthropic:claudebot", 2, verified=1, prefix="160.79.104.0/24"),
        hit("bytedance:bytespider", 3, prefix="110.249.201.0/24"),
    ]
    assert [f.reason for f in find_fast_scrapes(rows)] == ["families"]
    # Two families, one unverified prefix → neither branch.
    assert find_fast_scrapes(rows[1:]) == []


def test_hits_outside_fifteen_minutes_are_ignored():
    rows = [
        hit("openai:gptbot", 1, verified=1),
        hit("bytedance:bytespider", 14),
        hit("raw:scrapy", 16, prefix="192.0.2.0/24"),  # too late
    ]
    assert find_fast_scrapes(rows) == []


async def test_fresh_query_windows_48h_and_15_minutes():
    captured: list[httpx.Request] = []
    await fresh_route_hits(fake_clickhouse([], captured=captured), "site_x", NOW)
    req = captured[0]
    sql = req.content.decode()
    assert "min(ts) AS first_seen" in sql and "GROUP BY route" in sql
    assert "HAVING first_seen >= {from:DateTime}" in sql
    assert "e.ts <= f.first_seen + INTERVAL 900 SECOND" in sql
    assert req.url.params["param_site"] == "site_x"
    assert req.url.params["param_from"] == "2026-10-13 12:30:00"  # NOW - 48 h
    assert req.url.params["param_to"] == "2026-10-15 12:30:00"


# --------------------------------------------------------------------------
# Scan: email, alert_events, forever dedupe
# --------------------------------------------------------------------------

async def test_scan_alerts_once_per_route_forever(app):
    emailer = ConsoleEmailer()
    settings = make_settings()
    ch = fake_clickhouse(four_scrapers())
    async with app.state.sessionmaker() as session:
        fired = await scan_content_theft(session, ch, emailer, settings, NOW)
        await session.commit()
    assert len(fired) == 1
    msg = emailer.sent[0]
    assert msg["to"] == "lab-owner@example.com"
    assert msg["kind"] == "content_theft"  # what notification preferences filter on
    assert msg["subject"] == "[Fencepost] Fresh page scraped fast on Demo Site: /blog/new-post"
    assert "(GPTBot, Bytespider, python-requests, unknown)" in msg["body"]
    assert "https://app.example.com/traffic?route=%2Fblog%2Fnew-post" in msg["body"]
    assert "not a publishing timestamp" in msg["body"]

    # Same route a month later: never again. A different fresh route: yes.
    later = NOW + timedelta(days=30)
    async with app.state.sessionmaker() as session:
        assert await scan_content_theft(session, ch, emailer, settings, later) == []
        other = [{**r, "route": "/blog/other"} for r in four_scrapers()]
        fired = await scan_content_theft(session, fake_clickhouse(other), emailer, settings, later)
        await session.commit()
    assert [e.payload["route"] for e in fired] == ["/blog/other"]
    assert len(emailer.sent) == 2

    async with app.state.sessionmaker() as session:
        events = (
            await session.scalars(select(AlertEvent).where(AlertEvent.kind == "content_theft"))
        ).all()
        assert len(events) == 2
        e = next(ev for ev in events if ev.payload["route"] == "/blog/new-post")
        assert e.payload["reason"] == "families" and e.payload["minutes"] == 9
        assert e.payload["family_names"] == ["Bytespider", "GPTBot", "python-requests", "unknown"]
        rule = await session.get(AlertRule, e.rule_id)
        assert rule.kind == "content_theft" and rule.enabled is True


async def test_scan_without_clickhouse_is_silent(app):
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as session:
        assert await scan_content_theft(session, None, emailer, make_settings(), NOW) == []
    assert emailer.sent == []


async def test_scan_clickhouse_error_logged_and_skipped(app, caplog):
    emailer = ConsoleEmailer()
    with caplog.at_level(logging.WARNING, logger="fencepost.theft"):
        async with app.state.sessionmaker() as session:
            fired = await scan_content_theft(
                session, fake_clickhouse([], status=503), emailer, make_settings(), NOW
            )
    assert fired == [] and emailer.sent == []
    assert any("content-theft scan failed" in r.message for r in caplog.records)


# --------------------------------------------------------------------------
# Most-scraped pages
# --------------------------------------------------------------------------

def _row(route, family, c, verified=0, low_score=0):
    return {"route": route, "family": family, "verified": verified, "low_score": low_score, "c": c}


async def test_most_scraped_shape_sorting_and_share():
    captured: list[httpx.Request] = []
    rows = [
        _row("/docs/*", "openai:gptbot", 300, verified=1),
        _row("/docs/*", "bytedance:bytespider", 100),
        _row("/docs/*", "", 600, low_score=1),  # humans
        _row("/docs/*", "google:googlebot", 500, verified=1),  # search engine: not scraping
        _row("/blog/*", "raw:python-requests", 450),
        _row("/blog/*", "", 50),  # unknown automation
        _row("/about", "", 900, low_score=1),  # humans only → left out
        _row("/pricing", "anthropic:claudebot", 400, verified=1),
    ]
    out = await most_scraped(fake_clickhouse(rows, captured=captured), "site_x", now=NOW)
    assert out == [
        {"route": "/blog/*", "automatedRequests": 500, "families": 2,
         "topFamily": "raw:python-requests", "automatedShare": 1.0},
        {"route": "/docs/*", "automatedRequests": 400, "families": 2,
         "topFamily": "openai:gptbot", "automatedShare": 0.2667},
        {"route": "/pricing", "automatedRequests": 400, "families": 1,
         "topFamily": "anthropic:claudebot", "automatedShare": 1.0},
    ]
    assert captured[0].url.params["param_from"] == "2026-10-08 12:30:00"  # 7 days
    assert captured[0].content.decode().rstrip().endswith("FORMAT JSON")


async def test_most_scraped_limit_and_days():
    rows = [_row(f"/p{i}", "bytedance:bytespider", 10 + i) for i in range(30)]
    captured: list[httpx.Request] = []
    out = await most_scraped(
        fake_clickhouse(rows, captured=captured), "s", days=30, limit=5, now=NOW
    )
    assert [r["route"] for r in out] == ["/p29", "/p28", "/p27", "/p26", "/p25"]
    assert len(await most_scraped(fake_clickhouse(rows), "s", now=NOW)) == 20  # default limit
    assert captured[0].url.params["param_from"] == "2026-09-15 12:30:00"
