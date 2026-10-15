"""Optional OpenTelemetry tracing: off by default, never fatal when on."""

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.services import telemetry


@pytest.fixture(autouse=True)
def _reset_tracer():
    telemetry.reset_for_tests()
    yield
    telemetry.reset_for_tests()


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
    )
    fields.update(overrides)
    return Settings(**fields)


async def build_app(**overrides):
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app(settings=make_settings(**overrides), engine=engine)
    return app, engine


def test_disabled_by_default():
    assert telemetry.setup_tracing(object(), make_settings()) is False
    assert telemetry.tracing_enabled() is False


def test_blank_endpoint_is_treated_as_disabled():
    assert telemetry.setup_tracing(object(), make_settings(otel_endpoint="   ")) is False


async def test_app_boots_without_tracing():
    app, engine = await build_app()
    try:
        assert telemetry.tracing_enabled() is False
        assert app.state.settings.otel_endpoint == ""
    finally:
        await engine.dispose()


async def test_app_boots_even_when_tracing_setup_fails(monkeypatch):
    # A broken exporter, a missing package or a bad endpoint must never stop
    # the control plane from starting.
    def boom(*_args, **_kwargs):
        raise RuntimeError("exporter exploded")

    monkeypatch.setattr(telemetry, "_version", boom)
    app, engine = await build_app(otel_endpoint="http://collector:4318")
    try:
        assert app is not None
        assert telemetry.tracing_enabled() is False
    finally:
        await engine.dispose()


def test_span_is_a_no_op_when_disabled():
    # Call sites read identically whether or not tracing is on.
    with telemetry.span("clickhouse.query", **{"db.statement": "SELECT 1"}):
        value = 2 + 2
    assert value == 4


def test_span_records_attributes_when_enabled():
    recorded: dict[str, object] = {}

    class FakeSpan:
        def set_attribute(self, key, value):
            recorded[key] = value

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    class FakeTracer:
        def start_as_current_span(self, name):
            recorded["name"] = name
            return FakeSpan()

    telemetry._tracer = FakeTracer()
    with telemetry.span("policy.compile", site="site_a", skipped=None):
        pass

    assert recorded["name"] == "policy.compile"
    assert recorded["site"] == "site_a"
    # None attributes are dropped rather than exported as "None".
    assert "skipped" not in recorded


async def test_clickhouse_queries_run_inside_a_span(monkeypatch):
    import httpx

    from fencepost_control.services.clickhouse import ClickHouse

    seen: list[str] = []

    class FakeSpan:
        def set_attribute(self, *_a):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    class FakeTracer:
        def start_as_current_span(self, name):
            seen.append(name)
            return FakeSpan()

    telemetry._tracer = FakeTracer()

    transport = httpx.MockTransport(lambda _r: httpx.Response(200, json={"data": [{"c": 1}]}))
    ch = ClickHouse("http://ch:8123", client=httpx.AsyncClient(transport=transport))
    rows = await ch.rows("SELECT count() AS c FROM events FORMAT JSON")

    assert rows == [{"c": 1}]
    assert "clickhouse.query" in seen
