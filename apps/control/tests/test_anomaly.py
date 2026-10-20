"""Anomaly detection: baseline math, dual-condition flagging, firing, dedupe, runner.

ClickHouse is faked with httpx.MockTransport (routed on the SQL text); email
delivery is asserted via the capturing ConsoleEmailer — nothing is ever sent.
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
from fencepost_control.models import ALERT_KINDS, AlertEvent, AlertRule
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import jobs
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.anomaly import (
    Baseline,
    HourlyData,
    compute_baseline,
    evaluate_count,
    find_anomalies,
    mad,
    median,
    min_delta,
    robust_z,
    scan_anomalies,
    z_threshold,
)
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.clickhouse import ClickHouse
from fencepost_control.services.emailer import ConsoleEmailer, make_alert_emailer
from fencepost_control.services.theft import _seed_catalog

NOW = datetime(2026, 10, 15, 10, 5, 0)
HOUR = datetime(2026, 10, 15, 9, 0, 0)  # the last complete hour at NOW
CATALOG = _seed_catalog()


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
        info = await seed_demo(session, "lab-owner@example.com")
        await session.commit()
    application.state.demo_site_id = info["site"]
    yield application
    await engine.dispose()


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def routed_clickhouse(
    route_rows=(), family_rows=(), observed_rows=(), status: int = 200, captured=None
) -> ClickHouse:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        if status != 200:
            return httpx.Response(status, text="boom")
        sql = request.content.decode()
        if "score >=" in sql:  # the low-confidence band query: nothing unsure
            data = []
        elif "GROUP BY hour, route" in sql:
            data = list(route_rows)
        elif "GROUP BY hour, family" in sql:
            data = list(family_rows)
        elif "GROUP BY family, route" in sql:
            data = list(observed_rows)
        else:
            data = []
        return httpx.Response(200, json={"data": data})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ClickHouse("http://ch:8123/", client=client)


def flat_series(value: float, days: int = 14, end: datetime = HOUR) -> dict[datetime, float]:
    start = end - timedelta(days=days)
    out, h = {}, start
    while h < end:
        out[h] = value
        h += timedelta(hours=1)
    return out


def noisy(base: float, days: int = 14) -> dict[datetime, float]:
    """Hourly values around `base` with a small deterministic wobble (MAD > 0)."""
    series = flat_series(base, days)
    return {h: base + ((i % 5) - 2) for i, h in enumerate(sorted(series))}


def data(route_counts=None, family_counts=None, observed=None, route_blocked=None) -> HourlyData:
    return HourlyData(
        route_counts=route_counts or {},
        route_blocked=route_blocked or {},
        family_counts=family_counts or {},
        observed=observed or {},
    )


# --------------------------------------------------------------------------
# Baseline math
# --------------------------------------------------------------------------

def test_median_and_mad():
    assert median([5, 1, 3]) == 3
    assert median([1, 2, 3, 4]) == 2.5
    assert median([]) == 0.0
    # MAD ignores a single huge outlier: deviations from 3 are [2,1,0,1,997] → 1.
    assert mad([1, 2, 3, 4, 1000]) == 1
    assert robust_z(10, 4, 0) == pytest.approx(6.0)  # ε = 1 guards MAD = 0
    assert robust_z(4 + 1.4826 * 2 + 1, 4, 2) == pytest.approx(1.0)


def test_baseline_uses_same_hour_of_day_when_enough_samples():
    series = flat_series(5)
    for d in range(1, 15):  # 09:00 is busy every day
        series[HOUR - timedelta(days=d)] = 80
    base = compute_baseline(series, HOUR)
    assert base.method == "hour_of_day"
    assert base.samples == 14
    assert base.median == 80 and base.mad == 0


def test_baseline_falls_back_to_all_hours_for_new_keys():
    series = flat_series(5, days=3)  # only 3 same-hour samples
    for d in range(1, 4):
        series[HOUR - timedelta(days=d)] = 80
    base = compute_baseline(series, HOUR)
    assert base.method == "all_hours"
    assert base.samples == 72
    assert base.median == 5


def test_baseline_zero_fills_quiet_hours():
    # Two hours with traffic, 47 empty hours between them → median 0, not 60.
    series = {HOUR - timedelta(hours=48): 60.0, HOUR - timedelta(hours=1): 60.0}
    base = compute_baseline(series, HOUR)
    assert base.samples == 48 and base.median == 0


def test_low_volume_keys_get_no_baseline_and_no_spike():
    series = {HOUR - timedelta(days=d): 3.0 for d in range(1, 14)}  # 39 events in 14 days
    found = find_anomalies(
        data(route_counts={"/quiet": series, "/busy": flat_series(10)},
             observed={("", "/quiet"): (150, 0)}),
        HOUR, CATALOG, 4, 30,
    )
    assert found == []  # not baselined, and 150 is under the new-heavy-key bar


# --------------------------------------------------------------------------
# Flagging
# --------------------------------------------------------------------------

def test_family_spike_fires_with_summary_text():
    found = find_anomalies(
        data(
            route_counts={"/docs/*": noisy(85)},
            family_counts={"openai:gptbot": noisy(85)},
            observed={("openai:gptbot", "/docs/*"): (1240, 0)},
        ),
        HOUR, CATALOG, 4, 30,
    )
    fam = next(a for a in found if a.dimension == "family")
    assert fam.direction == "spike" and fam.expected == 85 and fam.observed == 1240
    assert fam.z >= 4
    assert fam.summary == "GPTBot traffic 1,240/h vs a usual 85/h (14× normal) on /docs/*"
    route = next(a for a in found if a.dimension == "route")
    assert route.summary == "/docs/* traffic 1,240/h vs a usual 85/h (14× normal), mostly GPTBot"
    assert fam.link("https://app.example.com/") == (
        "https://app.example.com/traffic?family=openai%3Agptbot"
    )
    assert route.link("https://app.example.com") == "https://app.example.com/traffic?route=%2Fdocs%2F%2A"


def test_three_to_nine_is_not_an_alert():
    base = Baseline(median=3, mad=0, samples=14, method="hour_of_day")
    assert robust_z(9, 3, 0) >= 4  # z alone would fire...
    assert evaluate_count("route", "/x", 9, base, 4, 30) is None  # ...but delta 6 < 30


def test_both_conditions_are_required():
    tight = Baseline(median=200, mad=1, samples=14, method="hour_of_day")
    # z huge but delta 60 < 50% of 200 → no alert.
    assert evaluate_count("route", "/x", 260, tight, 4, 30) is None
    assert evaluate_count("route", "/x", 300, tight, 4, 30).direction == "spike"
    wide = Baseline(median=200, mad=100, samples=14, method="hour_of_day")
    # delta 150 ≥ 100 but z ≈ 1 → no alert.
    assert evaluate_count("route", "/x", 350, wide, 4, 30) is None


def test_env_overrides_thresholds(monkeypatch):
    assert z_threshold() == 4 and min_delta() == 30
    monkeypatch.setenv("FENCEPOST_ANOMALY_Z", "8")
    monkeypatch.setenv("FENCEPOST_ANOMALY_MIN_DELTA", "500")
    assert z_threshold() == 8 and min_delta() == 500
    found = find_anomalies(
        data(route_counts={"/a": noisy(85)}, observed={("", "/a"): (400, 0)}), HOUR, CATALOG
    )
    assert found == []  # delta 315 < 500
    monkeypatch.setenv("FENCEPOST_ANOMALY_Z", "nonsense")
    assert z_threshold() == 4


def test_drops_only_for_busy_routes():
    found = find_anomalies(
        data(
            route_counts={"/checkout": noisy(400), "/small": noisy(80)},
            family_counts={"openai:gptbot": noisy(400)},
            observed={("", "/checkout"): (10, 0)},
        ),
        HOUR, CATALOG, 4, 30,
    )
    assert [(a.dimension, a.key, a.direction) for a in found] == [
        ("route", "/checkout", "drop")
    ]  # /small (median 80) and the family drop are not reported
    assert "98% below normal" in found[0].summary
    assert "SDK" in found[0].summary


def test_new_heavy_key_needs_history_and_volume():
    history = {"/home": noisy(50)}
    found = find_anomalies(
        data(
            route_counts=history,
            observed={("bytedance:bytespider", "/blog/*"): (500, 0), ("", "/home"): (50, 0)},
        ),
        HOUR, CATALOG, 4, 30,
    )
    keys = {(a.dimension, a.key, a.direction) for a in found}
    assert keys == {("family", "bytedance:bytespider", "new"), ("route", "/blog/*", "new")}
    fam = next(a for a in found if a.dimension == "family")
    assert fam.summary == (
        "New heavy family Bytespider: 500 requests in the last hour with no history "
        "in the previous 14 days (mostly on /blog/*)"
    )
    # A fresh install (under 24 h of history) never flags new keys.
    young = {"/home": flat_series(50, days=0) | {HOUR - timedelta(hours=3): 50.0}}
    assert find_anomalies(
        data(route_counts=young, observed={("bytedance:bytespider", "/blog/*"): (500, 0)}),
        HOUR, CATALOG, 4, 30,
    ) == []
    # Under 200 in the hour → not "heavy".
    assert find_anomalies(
        data(route_counts=history, observed={("bytedance:bytespider", "/blog/*"): (150, 0)}),
        HOUR, CATALOG, 4, 30,
    ) == []


def test_block_rate_spike_per_route():
    counts = flat_series(100)
    blocked = {h: 5.0 for h in counts}  # a steady 5% block rate
    found = find_anomalies(
        data(
            route_counts={"/api/*": counts},
            route_blocked={"/api/*": blocked},
            observed={("", "/api/*"): (100, 64)},
        ),
        HOUR, CATALOG, 4, 30,
    )
    assert [(a.dimension, a.direction) for a in found] == [("block_rate", "spike")]
    assert found[0].summary == "Block rate on /api/* 64% vs a usual 5% (100 requests in the hour)"


# --------------------------------------------------------------------------
# Firing: email, alert_events, dedupe
# --------------------------------------------------------------------------

def spike_rows():
    route_rows = [
        {"hour": _fmt(h), "route": "/docs/*", "c": v, "blocked": 0}
        for h, v in noisy(85).items()
    ]
    family_rows = [
        {"hour": _fmt(h), "family": "openai:gptbot", "c": v} for h, v in noisy(85).items()
    ]
    observed = [{"family": "openai:gptbot", "route": "/docs/*", "c": 1240, "blocked": 0}]
    return route_rows, family_rows, observed


async def test_scan_bundles_one_email_and_records_events(app):
    captured: list[httpx.Request] = []
    ch = routed_clickhouse(*spike_rows(), captured=captured)
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as session:
        fired = await scan_anomalies(session, ch, emailer, make_settings(), NOW)
        await session.commit()

    assert len(fired) == 2  # route + family spikes
    assert len(emailer.sent) == 1
    msg = emailer.sent[0]
    assert msg["to"] == "lab-owner@example.com"
    assert msg["kind"] == "anomaly"  # what notification preferences filter on
    assert msg["subject"] == "[Fencepost] 2 traffic anomalies on Demo Site"
    assert "GPTBot traffic 1,240/h vs a usual 85/h (14× normal) on /docs/*" in msg["body"]
    assert "https://app.example.com/traffic?family=openai%3Agptbot" in msg["body"]
    assert "https://app.example.com/traffic?route=%2Fdocs%2F%2A" in msg["body"]

    # Windows: baseline is the 14 days before 09:00, observed is 09:00-10:00.
    params = [dict(r.url.params) for r in captured]
    assert params[0]["param_from"] == "2026-10-01 09:00:00"
    assert params[0]["param_to"] == "2026-10-15 09:00:00"
    assert params[2]["param_from"] == "2026-10-15 09:00:00"
    assert params[2]["param_to"] == "2026-10-15 10:00:00"

    async with app.state.sessionmaker() as session:
        events = (
            await session.scalars(select(AlertEvent).where(AlertEvent.kind == "anomaly"))
        ).all()
        assert {(e.payload["dimension"], e.payload["direction"]) for e in events} == {
            ("route", "spike"), ("family", "spike"),
        }
        assert all(e.payload["delivered"] == ["email:lab-owner@example.com"] for e in events)
        rule = await session.get(AlertRule, events[0].rule_id)
        assert rule.kind == "anomaly" and rule.enabled is True


async def test_six_hour_dedupe(app):
    ch = routed_clickhouse(*spike_rows())
    emailer = ConsoleEmailer()
    settings = make_settings()
    for offset, expected in ((0, 2), (1, 0), (5, 0), (7, 2)):
        async with app.state.sessionmaker() as session:
            fired = await scan_anomalies(
                session, ch, emailer, settings, NOW + timedelta(hours=offset)
            )
            await session.commit()
        assert len(fired) == expected, offset
    assert len(emailer.sent) == 2


async def test_no_clickhouse_is_a_silent_noop(app):
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as session:
        assert await scan_anomalies(session, None, emailer, make_settings(), NOW) == []
    assert emailer.sent == []


async def test_clickhouse_error_is_logged_and_skipped(app, caplog):
    emailer = ConsoleEmailer()
    with caplog.at_level(logging.WARNING, logger="fencepost.anomaly"):
        async with app.state.sessionmaker() as session:
            fired = await scan_anomalies(
                session, routed_clickhouse(status=500), emailer, make_settings(), NOW
            )
    assert fired == [] and emailer.sent == []
    assert any("anomaly scan failed" in r.message for r in caplog.records)


# --------------------------------------------------------------------------
# Hourly runner
# --------------------------------------------------------------------------

async def test_hourly_runner_reports_all_three_counts(app):
    emailer = make_alert_emailer(make_settings())
    assert isinstance(emailer, ConsoleEmailer)  # console-only without both env keys
    async with app.state.sessionmaker() as session:
        report = await jobs.run_hourly_tasks(
            session, routed_clickhouse(*spike_rows()), emailer, make_settings(), NOW
        )
    assert report == {"low_confidence_alerts": 0, "anomaly_alerts": 2, "content_theft_alerts": 0}
    assert len(emailer.sent) == 1


async def test_hourly_runner_isolates_failures(app, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("scan exploded")

    monkeypatch.setattr(jobs, "scan_low_confidence", boom)
    monkeypatch.setattr(jobs, "scan_content_theft", boom)
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as session:
        report = await jobs.run_hourly_tasks(
            session, routed_clickhouse(*spike_rows()), emailer, make_settings(), NOW
        )
    assert report == {
        "low_confidence_alerts": None, "anomaly_alerts": 2, "content_theft_alerts": None,
    }
    async with app.state.sessionmaker() as session:
        count = len((await session.scalars(select(AlertEvent))).all())
    assert count == 2  # the anomaly scan still committed


def test_alert_kinds_include_new_kinds():
    assert "anomaly" in ALERT_KINDS and "content_theft" in ALERT_KINDS
