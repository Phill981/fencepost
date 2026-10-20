"""Weekly digest: composition, recommendation priority, weekday gating, idempotency.

Email delivery is asserted via the capturing ConsoleEmailer — no real mail is
ever sent in tests (or in dev: FENCEPOST_RESEND_API_KEY / FENCEPOST_ALERT_FROM
stay empty, which selects the console path).
"""

import re
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.models import AlertEvent, AlertRule, Site
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.clickhouse import ClickHouse, format_ch_datetime
from fencepost_control.services.digest import (
    WeekStats,
    choose_recommendation,
    compose_digest,
    week_key,
)
from fencepost_control.services.emailer import ConsoleEmailer, ResendEmailer, make_alert_emailer
from fencepost_control.services.jobs import run_weekly_digest
from fencepost_control.services.lowconf import UNSURE_MAX, UNSURE_MIN

SECRET = "test-secret"

#: A Monday morning (the default FENCEPOST_DIGEST_WEEKDAY).
NOW = datetime(2026, 10, 12, 9, 0, 0)
CUR_FROM = format_ch_datetime(NOW - timedelta(days=7))
PREV_FROM = format_ch_datetime(NOW - timedelta(days=14))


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


# --------------------------------------------------------------------------
# Fake ClickHouse: dispatch by query shape + window params
# --------------------------------------------------------------------------

def g(family, c, verified=0, verdict="allow", low_score=0):
    """One grouped (family, verified, low_score, verdict) slice."""
    return {
        "family": family, "verified": verified, "low_score": low_score,
        "verdict": verdict, "c": c,
    }


def digest_clickhouse(
    cur=None, prev=None, first_seen=None, site_first=None, unsure=None, captured=None,
    now=NOW,
) -> ClickHouse:
    # Window matching is exact, so a fake built for one "now" only answers that
    # week's queries; pass `now` when the test moves the clock.
    cur_from = format_ch_datetime(now - timedelta(days=7))
    prev_from = format_ch_datetime(now - timedelta(days=14))

    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        sql = request.content.decode()
        params = request.url.params
        if "min(ts)" in sql and "GROUP BY family" in sql:
            rows = first_seen or []
        elif "min(ts)" in sql:
            rows = site_first or []
        elif f"score >= {UNSURE_MIN}" in sql:
            rows = unsure or []
        elif params.get("param_from") == cur_from:
            rows = cur or []
        elif params.get("param_from") == prev_from:
            rows = prev or []
        else:  # pragma: no cover — would mean an unexpected query window
            rows = []
        return httpx.Response(200, json={"data": rows})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ClickHouse("http://fencepost:fencepost@ch:8123/?database=fp", client=client)


#: Current week: 12,400 requests, 7,400 automated (59.7%), 400 blocked, 300 limited.
CUR_ROWS = [
    g("", 5000, low_score=1),  # humans
    g("anthropic:claudebot", 4200, verified=1),
    g("openai:gptbot", 2100, verified=1),
    g("scrapy", 400, verdict="block"),
    g("bytespider", 300, verdict="limit"),
    g("perplexity:perplexitybot", 150, verified=1),
    g("unknown", 250),
]
#: Previous week: 10,800 requests, 6,000 automated (55.6%).
PREV_ROWS = [
    g("", 4800, low_score=1),
    g("anthropic:claudebot", 3000, verified=1),
    g("openai:gptbot", 2500, verified=1),
    g("scrapy", 400, verdict="block"),
    g("bytespider", 100, verdict="limit"),
]
FIRST_SEEN = [
    {"family": "anthropic:claudebot", "first_seen": "2026-08-01 00:00:00"},
    {"family": "openai:gptbot", "first_seen": "2026-08-02 00:00:00"},
    {"family": "scrapy", "first_seen": "2026-09-01 12:00:00"},
    {"family": "bytespider", "first_seen": "2026-10-01 08:00:00"},  # before this week
    {"family": "perplexity:perplexitybot", "first_seen": "2026-10-08 10:30:00"},  # this week
]
SITE_FIRST = [{"first_seen": "2026-08-01 00:00:00", "c": 12400}]  # 72 days before NOW
UNSURE_LOW = [{"family": "scrapy", "c": 30}]  # below the default threshold of 50


def full_clickhouse(captured=None, **overrides) -> ClickHouse:
    kwargs = dict(
        cur=CUR_ROWS, prev=PREV_ROWS, first_seen=FIRST_SEEN,
        site_first=SITE_FIRST, unsure=UNSURE_LOW, captured=captured,
    )
    kwargs.update(overrides)
    return digest_clickhouse(**kwargs)


def monitor_site(**overrides) -> Site:
    fields = dict(
        id="site_x", org_id="org_x", name="example.com",
        domains=["example.com"], default_mode="monitor",
    )
    fields.update(overrides)
    return Site(**fields)


# --------------------------------------------------------------------------
# Composition: numbers, deltas, top families, first-seen, query windows
# --------------------------------------------------------------------------

async def test_compose_headline_numbers_and_deltas():
    digest = await compose_digest(full_clickhouse(), monitor_site(), make_settings(), NOW)

    assert digest.subject == (
        "[Fencepost] Your week in bots on example.com: 12,400 requests, 59.7% automated"
    )
    body = digest.body
    assert "Week 5 Oct 2026 to 12 Oct 2026 (UTC)" in body
    assert "12,400" in body and "+14.8% vs previous week" in body
    assert "59.7%" in body and "was 55.6% (+4.1 pts)" in body
    assert "limited 300" in body
    blocked_line = next(line for line in body.splitlines() if line.startswith("  blocked"))
    assert "400" in blocked_line

    assert digest.payload["requests"] == 12400
    assert digest.payload["previous_requests"] == 10800
    assert digest.payload["automated_pct"] == 59.7
    assert digest.payload["previous_automated_pct"] == 55.6
    assert digest.payload["blocked"] == 400
    assert digest.payload["limited"] == 300


async def test_compose_top_families_and_trend_directions():
    digest = await compose_digest(full_clickhouse(), monitor_site(), make_settings(), NOW)
    lines = digest.body.splitlines()
    start = lines.index("Top families this week:")
    top = lines[start + 1 : start + 6]

    def entry(line):
        parts = line.split()
        return parts[0], parts[-1]

    assert [entry(line) for line in top] == [
        ("anthropic:claudebot", "up"),       # 4,200 vs 3,000
        ("openai:gptbot", "down"),           # 2,100 vs 2,500
        ("scrapy", "flat"),                  # 400 vs 400
        ("bytespider", "up"),                # 300 vs 100
        ("perplexity:perplexitybot", "new"),  # unseen last week
    ]
    assert "4,200" in top[0]
    assert digest.payload["top_families"][0] == {"family": "anthropic:claudebot", "requests": 4200}


async def test_compose_first_seen_detection():
    digest = await compose_digest(full_clickhouse(), monitor_site(), make_settings(), NOW)
    section = digest.body.split("First seen this week:", 1)[1].split("Recommendation:", 1)[0]
    # min(ts) inside the window → listed; earlier families are not.
    assert "perplexity:perplexitybot" in section
    assert "8 Oct 2026" in section
    assert "bytespider" not in section
    assert "scrapy" not in section
    assert digest.payload["new_families"] == ["perplexity:perplexitybot"]


async def test_compose_queries_use_windowed_params():
    captured: list[httpx.Request] = []
    await compose_digest(full_clickhouse(captured), monitor_site(), make_settings(), NOW)

    grouped = [r for r in captured if b"GROUP BY family, verified" in r.content]
    assert [(r.url.params["param_from"], r.url.params["param_to"]) for r in grouped] == [
        (CUR_FROM, format_ch_datetime(NOW)),   # current week
        (PREV_FROM, CUR_FROM),                 # the week before
    ]
    unsure = next(r for r in captured if f"score >= {UNSURE_MIN}".encode() in r.content)
    assert f"score < {UNSURE_MAX}" in unsure.content.decode()
    assert unsure.url.params["param_from"] == CUR_FROM
    # First-seen detection needs all-time min(ts): no window on that query.
    first_seen = next(
        r for r in captured if b"min(ts)" in r.content and b"GROUP BY family" in r.content
    )
    assert "ts >=" not in first_seen.content.decode()
    assert all(r.url.params["param_site"] == "site_x" for r in captured)


async def test_compose_with_no_prior_data_says_na():
    ch = full_clickhouse(prev=[], site_first=[{"first_seen": "2026-10-06 00:00:00", "c": 12400}])
    digest = await compose_digest(ch, monitor_site(), make_settings(), NOW)
    assert "n/a vs previous week" in digest.body
    assert digest.payload["previous_requests"] == 0


# --------------------------------------------------------------------------
# Recommendation branches + priority order
# --------------------------------------------------------------------------

def flat_weeks() -> tuple[WeekStats, WeekStats]:
    cur = WeekStats(requests=1000, automated=500, unverified=100)
    prev = WeekStats(requests=1000, automated=500, unverified=100)
    return cur, prev


async def test_recommendation_enforce_after_a_week_of_monitor_data():
    digest = await compose_digest(full_clickhouse(), monitor_site(), make_settings(), NOW)
    reco = digest.payload["recommendation"]
    assert reco["kind"] == "enforce"
    assert reco["text"] == "You have 72 days of monitor data — consider enforcing content routes."
    assert reco["link"] == "http://localhost:5173/policies"
    assert "http://localhost:5173/policies" in digest.body


def test_recommendation_enforce_beats_unsure_and_rise():
    # (a) outranks (b) and (c) even when both would fire.
    cur = WeekStats(requests=1000, automated=900, unverified=500)
    prev = WeekStats(requests=1000, automated=900, unverified=100)
    reco = choose_recommendation(
        monitor_site(), make_settings(), NOW,
        site_first=NOW - timedelta(days=30),
        unsure=[("scrapy", 9999)], cur=cur, prev=prev,
    )
    assert reco.kind == "enforce"


def test_recommendation_enforce_needs_more_than_seven_days():
    cur, prev = flat_weeks()
    reco = choose_recommendation(
        monitor_site(), make_settings(), NOW,
        site_first=NOW - timedelta(days=5),  # monitor mode, but too little data
        unsure=[], cur=cur, prev=prev,
    )
    assert reco.kind == "quiet"


def test_recommendation_unsure_family_beats_rise():
    # (b) outranks (c): enforce-mode site, big unsure pile AND a rising share.
    cur = WeekStats(requests=1000, automated=900, unverified=500)
    prev = WeekStats(requests=1000, automated=900, unverified=100)
    reco = choose_recommendation(
        monitor_site(default_mode="enforce"), make_settings(), NOW,
        site_first=NOW - timedelta(days=30),
        unsure=[("scrapy", 120), ("bytespider", 80)], cur=cur, prev=prev,
    )
    assert reco.kind == "unsure_family"
    assert "scrapy" in reco.text and "120" in reco.text
    assert reco.link == "http://localhost:5173/blocked"


def test_recommendation_unsure_needs_strictly_more_than_threshold():
    cur, prev = flat_weeks()
    reco = choose_recommendation(
        monitor_site(default_mode="enforce"), make_settings(lowconf_min=50), NOW,
        site_first=NOW - timedelta(days=30),
        unsure=[("scrapy", 50)],  # exactly the threshold → not enough
        cur=cur, prev=prev,
    )
    assert reco.kind == "quiet"


def test_recommendation_unverified_rise():
    cur = WeekStats(requests=1000, automated=900, unverified=130)  # 13.0%
    prev = WeekStats(requests=1000, automated=900, unverified=100)  # 10.0% → +30% relative
    reco = choose_recommendation(
        monitor_site(default_mode="enforce"), make_settings(), NOW,
        site_first=NOW - timedelta(days=30), unsure=[], cur=cur, prev=prev,
    )
    assert reco.kind == "unverified_rise"
    assert "10.0% to 13.0%" in reco.text
    assert reco.link == "http://localhost:5173/traffic"


def test_recommendation_rise_needs_more_than_twenty_percent():
    cur = WeekStats(requests=1000, automated=900, unverified=120)  # exactly +20% relative
    prev = WeekStats(requests=1000, automated=900, unverified=100)
    site = monitor_site(default_mode="enforce")
    reco = choose_recommendation(
        site, make_settings(), NOW, site_first=NOW - timedelta(days=30),
        unsure=[], cur=cur, prev=prev,
    )
    assert reco.kind == "quiet"
    # No previous-week share at all → nothing to compare against → quiet too.
    reco = choose_recommendation(
        site, make_settings(), NOW, site_first=NOW - timedelta(days=30),
        unsure=[], cur=cur, prev=WeekStats(requests=1000, automated=900, unverified=0),
    )
    assert reco.kind == "quiet"


async def test_recommendation_quiet_line_in_body():
    ch = full_clickhouse(unsure=[])
    digest = await compose_digest(
        ch, monitor_site(default_mode="enforce"), make_settings(), NOW
    )
    # Rise is 21.9% — but let's pin the quiet line with flat weeks instead.
    cur, prev = flat_weeks()
    reco = choose_recommendation(
        monitor_site(default_mode="enforce"), make_settings(), NOW,
        site_first=NOW - timedelta(days=30), unsure=[], cur=cur, prev=prev,
    )
    assert reco.kind == "quiet"
    assert reco.text == "Nothing needs your attention this week."
    assert reco.link is None
    assert "Recommendation:" in digest.body


# --------------------------------------------------------------------------
# run_weekly_digest: gating, idempotency, delivery, CH-absent skip
# --------------------------------------------------------------------------

async def test_run_weekly_digest_sends_and_records(app):
    emailer = ConsoleEmailer()
    settings = make_settings()
    assert NOW.strftime("%A") == "Monday"  # matches the default digest_weekday
    async with app.state.sessionmaker() as session:
        report = await run_weekly_digest(session, full_clickhouse(), emailer, settings, NOW)
    assert report == {"weekly_digests": 1}

    assert len(emailer.sent) == 1
    msg = emailer.sent[0]
    assert msg["to"] == "lab-owner@example.com"  # the seeded org owner
    assert msg["kind"] == "weekly_digest"  # what notification preferences filter on
    assert "Your week in bots" in msg["subject"]
    assert "12,400" in msg["body"]
    assert "Recommendation:" in msg["body"]

    async with app.state.sessionmaker() as session:
        events = (
            await session.scalars(select(AlertEvent).where(AlertEvent.kind == "weekly_digest"))
        ).all()
        assert len(events) == 1
        event = events[0]
        assert event.payload["week"] == week_key(NOW)
        assert re.fullmatch(r"2026-W\d{2}", event.payload["week"])
        assert event.payload["delivered"] == ["email:lab-owner@example.com"]
        assert event.payload["requests"] == 12400
        rule = await session.get(AlertRule, event.rule_id)
        assert rule.kind == "weekly_digest"
        assert rule.enabled is True  # on; evaluate_alerts skips system kinds


async def test_run_weekly_digest_is_idempotent_per_calendar_week(app):
    emailer = ConsoleEmailer()
    settings = make_settings()
    async with app.state.sessionmaker() as session:
        first = await run_weekly_digest(session, full_clickhouse(), emailer, settings, NOW)
    async with app.state.sessionmaker() as session:  # re-run same week (fresh session)
        second = await run_weekly_digest(
            session, full_clickhouse(), emailer, settings, NOW + timedelta(hours=6)
        )
    assert first == {"weekly_digests": 1}
    assert second == {"weekly_digests": 0}
    assert len(emailer.sent) == 1  # never double-sent

    # The following Monday is a new calendar week → it fires again.
    async with app.state.sessionmaker() as session:
        third = await run_weekly_digest(
            session, full_clickhouse(), emailer, settings, NOW + timedelta(days=7)
        )
    assert third == {"weekly_digests": 1}
    async with app.state.sessionmaker() as session:
        events = (
            await session.scalars(select(AlertEvent).where(AlertEvent.kind == "weekly_digest"))
        ).all()
    assert len(events) == 2
    assert {e.payload["week"] for e in events} == {
        week_key(NOW), week_key(NOW + timedelta(days=7))
    }


async def test_weekday_gating(app):
    emailer = ConsoleEmailer()
    tuesday = NOW + timedelta(days=1)
    async with app.state.sessionmaker() as session:
        report = await run_weekly_digest(
            session, full_clickhouse(), emailer, make_settings(), tuesday
        )
    assert report == {"weekly_digests": 0, "skipped": "not monday"}
    assert emailer.sent == []

    # The weekday is configurable: tuesday fires when FENCEPOST_DIGEST_WEEKDAY says so.
    async with app.state.sessionmaker() as session:
        report = await run_weekly_digest(
            session,
            full_clickhouse(now=tuesday),
            emailer,
            make_settings(digest_weekday="tuesday"),
            tuesday,
        )
    assert report == {"weekly_digests": 1}
    assert len(emailer.sent) == 1


async def test_weekday_is_case_insensitive(app):
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as session:
        report = await run_weekly_digest(
            session, full_clickhouse(), emailer, make_settings(digest_weekday="MoNdAy"), NOW
        )
    assert report == {"weekly_digests": 1}


async def test_empty_weekday_disables_the_digest(app):
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as session:
        report = await run_weekly_digest(
            session, full_clickhouse(), emailer, make_settings(digest_weekday=""), NOW
        )
    assert report == {"weekly_digests": 0, "skipped": "disabled"}
    assert emailer.sent == []
    async with app.state.sessionmaker() as session:
        events = (
            await session.scalars(select(AlertEvent).where(AlertEvent.kind == "weekly_digest"))
        ).all()
    assert events == []


async def test_clickhouse_absent_skips_with_log(app, caplog):
    emailer = ConsoleEmailer()
    with caplog.at_level("INFO", logger="fencepost.jobs"):
        async with app.state.sessionmaker() as session:
            report = await run_weekly_digest(session, None, emailer, make_settings(), NOW)
    assert report == {"weekly_digests": 0, "skipped": "no clickhouse"}
    assert emailer.sent == []  # no email, no fabricated numbers
    assert any("no ClickHouse" in r.message for r in caplog.records)
    async with app.state.sessionmaker() as session:
        events = (
            await session.scalars(select(AlertEvent).where(AlertEvent.kind == "weekly_digest"))
        ).all()
    assert events == []


async def test_site_with_no_events_in_either_week_is_skipped(app):
    emailer = ConsoleEmailer()
    ch = digest_clickhouse()  # every query returns no rows
    async with app.state.sessionmaker() as session:
        report = await run_weekly_digest(session, ch, emailer, make_settings(), NOW)
    assert report == {"weekly_digests": 0}
    assert emailer.sent == []


async def test_no_real_sender_without_both_envs(app):
    # The digest rides the gated alert emailer: both envs empty → console only.
    emailer = make_alert_emailer(make_settings())
    assert isinstance(emailer, ConsoleEmailer)
    assert isinstance(make_alert_emailer(make_settings(resend_api_key="re_123")), ConsoleEmailer)
    assert isinstance(
        make_alert_emailer(make_settings(alert_from="alerts@example.com")), ConsoleEmailer
    )
    assert isinstance(
        make_alert_emailer(make_settings(resend_api_key="re_123", alert_from="a@example.com")),
        ResendEmailer,
    )
    async with app.state.sessionmaker() as session:
        report = await run_weekly_digest(session, full_clickhouse(), emailer, make_settings(), NOW)
    assert report == {"weekly_digests": 1}
    assert len(emailer.sent) == 1  # captured in-process, nothing ever left the box
