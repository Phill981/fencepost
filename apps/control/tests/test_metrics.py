"""The Prometheus-compatible /metrics endpoint."""

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.api import metrics
from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.emailer import ConsoleEmailer


def make_settings(**overrides) -> Settings:
    fields = dict(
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
    fields.update(overrides)
    return Settings(**fields)


@pytest.fixture
async def app_factory():
    engines = []

    async def build(**overrides):
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            poolclass=StaticPool,
            connect_args={"check_same_thread": False},
        )
        engines.append(engine)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        application = create_app(settings=make_settings(**overrides), engine=engine)
        application.state.emailer = ConsoleEmailer()
        application.state.stripe = FakeStripe()
        application.state.notifier = RecordingNotifier()
        async with application.state.sessionmaker() as session:
            await seed_bot_families(session)
            await seed_demo(session)
            await session.commit()
        return application

    yield build
    for engine in engines:
        await engine.dispose()


async def scrape(app, headers=None) -> httpx.Response:
    # The endpoint caches for CACHE_SECONDS; each test wants fresh numbers.
    metrics._cache.at = 0.0
    metrics._cache.body = ""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        return await c.get("/metrics", headers=headers or {})


def parse(body: str) -> dict[str, float]:
    """Parse exposition text into {sample_line_without_value: value}."""
    out: dict[str, float] = {}
    for line in body.splitlines():
        if not line or line.startswith("#"):
            continue
        name, _, value = line.rpartition(" ")
        out[name] = float(value)
    return out


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------


def test_render_emits_help_type_and_samples():
    body = metrics.render(
        per_site=[("site_a", "example.com", 1200, 34)],
        sites_total=1,
        events_last_hour=99,
        uptime_seconds=61.7,
    )
    assert "# HELP fencepost_decisions_total" in body
    assert "# TYPE fencepost_decisions_total counter" in body
    samples = parse(body)
    assert samples['fencepost_decisions_total{site="site_a",name="example.com"}'] == 1200
    assert samples['fencepost_blocked_total{site="site_a",name="example.com"}'] == 34
    assert samples["fencepost_sites_total"] == 1
    assert samples["fencepost_events_ingested_total"] == 99
    # Uptime is rendered without decimals so the series stays tidy.
    assert samples["fencepost_control_uptime_seconds"] == 62
    assert body.endswith("\n")


def test_render_omits_event_metric_without_clickhouse():
    body = metrics.render(per_site=[], sites_total=0, events_last_hour=None, uptime_seconds=1)
    # Absent is honest; zero would read as "no traffic".
    assert "fencepost_events_ingested_total" not in body
    assert parse(body)["fencepost_sites_total"] == 0


def test_render_escapes_label_values():
    body = metrics.render(
        per_site=[("site_a", 'we"ird\\name', 1, 0)],
        sites_total=1,
        events_last_hour=None,
        uptime_seconds=1,
    )
    assert r'name="we\"ird\\name"' in body


# --------------------------------------------------------------------------
# Endpoint
# --------------------------------------------------------------------------


async def test_metrics_endpoint_serves_prometheus_text(app_factory):
    app = await app_factory()
    resp = await scrape(app)

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    samples = parse(resp.text)
    assert samples["fencepost_sites_total"] == 1  # the seeded demo site
    assert any(k.startswith("fencepost_decisions_total{") for k in samples)
    assert samples["fencepost_control_uptime_seconds"] >= 0


async def test_metrics_can_be_disabled(app_factory):
    app = await app_factory(metrics_enabled=False)
    assert (await scrape(app)).status_code == 404


async def test_metrics_token_gating(app_factory):
    app = await app_factory(metrics_token="s3cret")

    assert (await scrape(app)).status_code == 401
    assert (await scrape(app, {"Authorization": "Bearer wrong"})).status_code == 401
    ok = await scrape(app, {"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200
    assert "fencepost_sites_total" in ok.text


async def test_metrics_are_cached_between_scrapes(app_factory):
    app = await app_factory()
    first = await scrape(app)

    # No cache reset this time: the second scrape must serve the same body.
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        second = await c.get("/metrics")
    assert second.text == first.text


async def test_metrics_survive_an_unreachable_clickhouse(app_factory):
    app = await app_factory()

    class BrokenClickHouse:
        async def rows(self, *_args, **_kwargs):
            raise RuntimeError("clickhouse down")

    app.state.clickhouse = BrokenClickHouse()

    resp = await scrape(app)
    # A scrape must not fail because the analytics store is unreachable: the
    # Postgres-backed counters still serve, the event metric is left out.
    assert resp.status_code == 200
    assert "fencepost_sites_total" in resp.text
    assert "fencepost_events_ingested_total" not in resp.text


# --- production: never public -------------------------------------------------


def test_production_refuses_to_start_with_public_metrics():
    from tests.conftest import production_settings

    with pytest.raises(RuntimeError, match="FENCEPOST_METRICS_TOKEN"):
        create_app(settings=production_settings(metrics_token=""))
    create_app(settings=production_settings(metrics_token="", metrics_enabled=False))


async def test_production_metrics_need_the_token(app_factory):
    app = await app_factory(open_dashboard=False)
    app.state.settings.environment = "production"
    app.state.settings.metrics_token = ""
    assert (await scrape(app)).status_code == 401  # mis-wired: still closed
    app.state.settings.metrics_token = "s3cret-token"
    assert (await scrape(app)).status_code == 401
    assert (await scrape(app, {"Authorization": "Bearer s3cret-tokenX"})).status_code == 401
    assert (await scrape(app, {"Authorization": "Bearer s3cret-token"})).status_code == 200


def test_the_token_is_compared_in_constant_time():
    import inspect

    assert "hmac.compare_digest" in inspect.getsource(metrics.metrics)
