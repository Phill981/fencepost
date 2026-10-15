"""FastAPI app factory for the Fencepost control plane."""

import contextlib
import logging
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.middleware.base import BaseHTTPMiddleware

from fencepost_control.api import (
    actions,
    alerts,
    allowlist,
    auth,
    benchmarks,
    billing,
    blocked,
    bots,
    crawl_ledger,
    dashboard,
    dashboard_alerts,
    dashboard_org,
    events,
    export,
    fake_stripe,
    internal,
    keys,
    metrics,
    orgs,
    policies,
    portfolio,
    regions,
    report,
    report_render,
    saved_filters,
    sites,
    slack,
    usage,
    visibility,
    whitelabel,
)
from fencepost_control.config import DEV_ENVIRONMENTS, Settings, get_settings
from fencepost_control.db import Base, make_engine, make_sessionmaker
from fencepost_control.services.alerts import HttpxNotifier
from fencepost_control.services.billing import make_stripe
from fencepost_control.services.emailer import make_alert_emailer, make_emailer
from fencepost_control.services.jobs import start_scheduler
from fencepost_control.services.security import read_session
from fencepost_control.services.telemetry import setup_tracing

logging.basicConfig(level=logging.INFO)


class SessionMiddleware(BaseHTTPMiddleware):
    """Parses the itsdangerous-signed session cookie into request.state.session."""

    async def dispatch(self, request: Request, call_next):
        settings: Settings = request.app.state.settings
        cookie = request.cookies.get(settings.session_cookie)
        request.state.session = read_session(
            settings.secret_key, cookie, settings.session_max_age
        )
        return await call_next(request)


def create_app(settings: Settings | None = None, engine: AsyncEngine | None = None) -> FastAPI:
    settings = settings or get_settings()
    insecure = settings.insecure_defaults()
    if insecure and settings.environment not in DEV_ENVIRONMENTS:
        raise RuntimeError(
            f"refusing to start in environment {settings.environment!r} with the "
            f"shipped dev value for: {', '.join(insecure)}"
        )
    engine = engine or make_engine(settings.database_url)
    sessionmaker = make_sessionmaker(engine)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.auto_create_db:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        tasks = start_scheduler(app.state, settings)
        yield
        for task in tasks:
            task.cancel()
        await engine.dispose()

    app = FastAPI(title="Fencepost Control Plane", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    setup_tracing(app, settings)
    app.state.engine = engine
    app.state.sessionmaker = sessionmaker
    app.state.emailer = make_emailer(settings)
    # Low-confidence notifications: console unless BOTH resend key + alert_from set.
    app.state.alert_emailer = make_alert_emailer(settings)
    app.state.stripe = make_stripe(settings)
    billing.bind_gateway(app)  # FakeStripe: DB persistence + webhook delivery
    app.state.notifier = HttpxNotifier(settings=settings)
    # Slack response_url updates; tests inject an httpx.AsyncClient (MockTransport).
    app.state.slack_http = None
    # Tests may inject an httpx.AsyncClient (MockTransport) for ClickHouse here.
    app.state.clickhouse_client = None

    app.add_middleware(SessionMiddleware)
    # Added last → runs first, so CORS headers are set even on auth failures.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    async def healthz():
        return {"ok": True, "service": "fencepost-control"}

    app.include_router(auth.router)
    app.include_router(internal.router)
    app.include_router(billing.webhook_router)
    app.include_router(fake_stripe.router)  # offline Stripe's hosted pages (dev/test only)
    app.include_router(actions.router)
    app.include_router(slack.router)
    app.include_router(metrics.router)

    api_v1_routers = (
        orgs.router,
        sites.router,
        keys.router,
        policies.router,
        allowlist.router,
        bots.router,
        usage.router,
        events.router,
        alerts.router,
        billing.router,
        billing.dashboard_router,
        dashboard.router,
        blocked.router,
        visibility.router,
        saved_filters.router,
    )
    for router in api_v1_routers:
        app.include_router(router, prefix="/api/v1")
    app.include_router(portfolio.router, prefix="/api/v1")
    app.include_router(benchmarks.router, prefix="/api/v1")  # benchmarks + recommendations
    app.include_router(crawl_ledger.router, prefix="/api/v1")  # pay-per-crawl beta: /monetize
    app.include_router(report.router)  # full paths: /api/v1/sites/…/report-share + /public/report
    app.include_router(report_render.router)  # /r/{token} link-preview HTML + card.svg
    app.include_router(whitelabel.router, prefix="/api/v1")  # branding + client report
    app.include_router(export.router, prefix="/api/v1")  # human-traffic export (CSV/JSON)
    app.include_router(regions.router, prefix="/api/v1")  # data region: /site/region, /org/region
    app.include_router(dashboard_org.router, prefix="/api/v1")  # Settings: team, tokens, sites
    app.include_router(dashboard_alerts.router, prefix="/api/v1")  # Alerts: rules, destinations

    return app


app = create_app()
