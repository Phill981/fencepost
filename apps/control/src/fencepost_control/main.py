"""FastAPI app factory for the Fencepost control plane."""

import asyncio
import contextlib
import logging
import re
from collections.abc import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.exceptions import HTTPException as StarletteHTTPException

from fencepost_control.admin import api as admin_panel
from fencepost_control.admin import logbuffer
from fencepost_control.api import (
    account,
    actions,
    admin,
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
    mfa,
    orgs,
    policies,
    portfolio,
    public,
    regions,
    report,
    report_render,
    saved_filters,
    sites,
    slack,
    unsubscribe,
    usage,
    visibility,
    whitelabel,
)
from fencepost_control.config import DEV_ENVIRONMENTS, Settings, get_settings
from fencepost_control.db import Base, make_engine, make_sessionmaker
from fencepost_control.errors import coded
from fencepost_control.middleware import SecurityHeadersMiddleware, SessionCsrfMiddleware
from fencepost_control.services import broadcast, legal, table_publisher
from fencepost_control.services.alerts import HttpxNotifier
from fencepost_control.services.billing import billing_mode, make_stripe
from fencepost_control.services.emailer import (
    NotificationEmailer,
    make_alert_emailer,
    make_emailer,
)
from fencepost_control.services.jobs import start_scheduler
from fencepost_control.services.ratelimit import RateLimiter
from fencepost_control.services.telemetry import setup_tracing

logging.basicConfig(level=logging.INFO)

_SECRET_PARAM = re.compile(r"([?&](?:token|t|key|code|state)=)[^&\s]+")


class RedactSecretParams(logging.Filter):
    """Access-log lines without the secrets some links carry in the query string."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) >= 3:
            args = list(record.args)
            if isinstance(args[2], str):
                args[2] = _SECRET_PARAM.sub(r"\1[redacted]", args[2])
                record.args = tuple(args)
        return True


logging.getLogger("uvicorn.access").addFilter(RedactSecretParams())


def create_app(settings: Settings | None = None, engine: AsyncEngine | None = None) -> FastAPI:
    settings = settings or get_settings()
    insecure = settings.insecure_defaults()
    if insecure and settings.environment not in DEV_ENVIRONMENTS:
        raise RuntimeError(
            f"refusing to start in environment {settings.environment!r} with the "
            f"shipped dev value for: {', '.join(insecure)}"
        )
    if settings.open_dashboard and settings.environment not in DEV_ENVIRONMENTS:
        raise RuntimeError("FENCEPOST_OPEN_DASHBOARD is a test fixture; refusing to start with it")
    if settings.webhook_allow_private and settings.environment not in DEV_ENVIRONMENTS:
        raise RuntimeError(
            "FENCEPOST_WEBHOOK_ALLOW_PRIVATE is a test fixture; refusing to start with it"
        )
    dev = settings.environment in DEV_ENVIRONMENTS
    if not dev and settings.metrics_enabled and not settings.metrics_token:
        raise RuntimeError(
            "FENCEPOST_METRICS_TOKEN is empty: /metrics would list every tenant's sites "
            "to anyone. Set a token (openssl rand -hex 32) or FENCEPOST_METRICS_ENABLED=0"
        )
    if settings.resend_api_key and not settings.email_from:
        raise RuntimeError(
            "FENCEPOST_RESEND_API_KEY is set but FENCEPOST_EMAIL_FROM is empty: set the "
            'sender, e.g. "Fencepost <login@mail.example.com>" on a domain verified in Resend'
        )
    if not dev and not settings.resend_api_key:
        logging.getLogger("fencepost.email").warning(
            "no FENCEPOST_RESEND_API_KEY: emails are not sent%s",
            " and are written to the log in full (FENCEPOST_CONSOLE_EMAILER_UNSAFE=1)"
            if settings.console_emailer_unsafe
            else "; sign-in links are not logged either (FENCEPOST_CONSOLE_EMAILER_UNSAFE=1 "
            "logs them for a first-account bootstrap)",
        )
    billing_setup = billing_mode(settings)  # raises on an unsafe billing setup
    logging.getLogger("fencepost.billing").info("billing: %s", billing_setup)
    from fencepost_control.admin.access import _local_host

    if settings.environment == "dev" and settings.admin_email_list and _local_host(
        settings.base_url
    ):
        logging.getLogger("fencepost.admin").warning(
            "DEV admin login is on: %s sign into the admin panel without a link or TOTP",
            ", ".join(sorted(settings.admin_email_list)),
        )
    engine = engine or make_engine(settings.database_url)
    sessionmaker = make_sessionmaker(engine)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.auto_create_db:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        # Legal versions + company profile into this process's caches, then
        # pick up broadcasts a restart interrupted.
        try:
            async with sessionmaker() as db:
                await legal.refresh_versions(db)
                await legal.load_company(db)
            await broadcast.resume_all(app.state)
        except Exception:
            logging.getLogger("fencepost.legal").exception("legal startup tasks failed")
        tasks = start_scheduler(app.state, settings)
        tables = None
        if table_publisher.enabled(settings):
            tables = table_publisher.PublishScheduler(sessionmaker, settings)
            tables.start()
        app.state.table_publisher = tables
        yield
        if tables is not None:
            await tables.stop()
        for task in tasks:
            task.cancel()
        # Let them unwind before the engine goes (a pass may be mid-query).
        await asyncio.gather(*tasks, return_exceptions=True)
        await engine.dispose()

    # The interactive API docs (and the schema they load) only in dev/test:
    # Swagger pulls its assets from a CDN on the origin that holds the cookies.
    docs = {} if dev else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="Fencepost Control Plane", version="0.1.0", lifespan=lifespan, **docs)
    logbuffer.install()
    app.state.settings = settings
    setup_tracing(app, settings)
    app.state.engine = engine
    app.state.sessionmaker = sessionmaker
    app.state.emailer = make_emailer(settings)
    # Notifications: console unless BOTH resend key + alert_from are set; always
    # with one-click unsubscribe and the suppression list (api/unsubscribe.py).
    app.state.alert_emailer = NotificationEmailer(
        make_alert_emailer(settings),
        lambda email: unsubscribe.unsubscribe_url(settings, email),
        unsubscribe.suppression_check(sessionmaker),
    )
    app.state.stripe = make_stripe(settings)
    billing.bind_gateway(app)  # FakeStripe: DB persistence + webhook delivery
    # Slack posts and generic webhooks (notifier.webhooks, SSRF-guarded).
    app.state.notifier = HttpxNotifier(settings=settings)
    # Slack response_url updates; tests inject an httpx.AsyncClient (MockTransport).
    app.state.slack_http = None
    # Tests may inject an httpx.AsyncClient (MockTransport) for ClickHouse here.
    app.state.clickhouse_client = None
    app.state.rate_limiter = RateLimiter(settings.redis_url, enabled=settings.rate_limit_enabled)

    # Refusals keep their English ``detail``; known texts also get a stable
    # ``code`` + ``params`` the dashboard translates (errors.py).
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            {"detail": exc.detail, **coded(exc.detail)},
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        body: dict = {"detail": jsonable_encoder(errors)}
        if errors:
            loc = [str(p) for p in errors[0].get("loc", ()) if p not in ("body", "query", "path")]
            body["code"] = "invalid_field"
            body["params"] = {"field": loc[-1] if loc else ""}
        return JSONResponse(body, status_code=422)

    # Session parsing + CSRF for every route, including ones added later.
    app.add_middleware(SessionCsrfMiddleware)
    # Security headers on every response, refusals included.
    app.add_middleware(SecurityHeadersMiddleware, settings=settings)
    # Added last → runs first, so CORS headers are set even on auth failures.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    async def healthz():
        return {"ok": True, "service": "fencepost-control"}

    app.include_router(auth.router)
    app.include_router(account.router)  # Settings → Account: email change, prefs, export
    app.include_router(mfa.router)
    app.include_router(internal.router)
    app.include_router(billing.webhook_router)
    app.include_router(fake_stripe.router)  # offline Stripe's hosted pages (dev/test only)
    app.include_router(actions.router)
    app.include_router(slack.router)
    app.include_router(metrics.router)
    app.include_router(unsubscribe.router)  # one-click unsubscribe (signed token)
    app.include_router(public.router)  # website: Scraper Radar, agency inquiry (rate limited)
    # Admin panel (/admin/v1, /admin/auth), public legal texts, re-acceptance.
    app.include_router(admin_panel.router)
    app.include_router(admin_panel.auth_router)
    app.include_router(admin_panel.public_router)
    app.include_router(admin_panel.consent_router)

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
    app.include_router(admin.router, prefix="/api/v1")  # DPA: purge/delete/export (owner-only)

    return app


app = create_app()
