import os
from contextlib import asynccontextmanager

# Never read the operator's apps/control/.env (a real Resend key would send mail).
os.environ["FENCEPOST_ENV_FILE"] = ""
# The default environment is production; the suite opts into the test rules.
os.environ["FENCEPOST_ENVIRONMENT"] = "test"

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from fencepost_control.config import Settings  # noqa: E402
from fencepost_control.db import Base  # noqa: E402
from fencepost_control.main import create_app  # noqa: E402
from fencepost_control.seed import seed_bot_families  # noqa: E402
from fencepost_control.services import emailer as emailer_module  # noqa: E402
from fencepost_control.services.alerts import RecordingNotifier  # noqa: E402
from fencepost_control.services.billing import FakeStripe  # noqa: E402
from fencepost_control.services.clickhouse import reset_weight_probe  # noqa: E402
from fencepost_control.services.emailer import ConsoleEmailer  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_weight_probe():
    """The missing-sample_rate fallback is remembered per server; never across tests."""
    reset_weight_probe()
    yield
    reset_weight_probe()


@pytest.fixture(autouse=True)
def _email_outbox(tmp_path, monkeypatch):
    """Console emailers save their HTML parts under the test's tmp dir."""
    monkeypatch.setattr(emailer_module, "default_outbox", lambda: tmp_path / "emails")


@pytest.fixture
def settings() -> Settings:
    return Settings(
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


#: What a production deployment must set before the app starts at all.
PRODUCTION_REQUIRED = {
    "secret_key": "prod-secret-from-vault",
    "internal_token": "prod-internal-token",
    "billing_offline": True,
    "metrics_token": "prod-metrics-token",
}


def production_settings(**overrides) -> Settings:
    """Settings of a production deployment that passes every startup check."""
    values = {
        "_env_file": None,
        "environment": "production",
        "base_url": "https://control.example.com",
        "dashboard_url": "https://app.example.com",
        "database_url": "sqlite+aiosqlite://",
        "auto_create_db": False,
        "enable_scheduler": False,
        "resend_api_key": None,
        "stripe_secret_key": None,
        "clickhouse_url": None,
        **PRODUCTION_REQUIRED,
    }
    return Settings(**(values | overrides))


@pytest.fixture
async def app(settings):
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=settings, engine=engine)
    application.state.emailer = ConsoleEmailer()
    application.state.stripe = FakeStripe()
    application.state.notifier = RecordingNotifier()
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        await session.commit()
    yield application
    await engine.dispose()


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


COMPANY = {
    "company_name": "Acme GmbH",
    "website": "acme.example",
    "country": "AT",
    "job_role": "developer",
    "company_size": "2-10",
    "primary_goals": ["stop_ai_training"],
    "first_name": "Ada",
    "last_name": "Owner",
    "accept_terms": True,
}


async def login(
    client: httpx.AsyncClient, app, email: str = "owner@example.com", company: bool = True
) -> dict:
    """Run the magic-link flow (+ sign-up step 2 for a new account) and return /auth/me."""
    resp = await client.post("/auth/magic-link", json={"email": email})
    assert resp.status_code == 200, resp.text
    body = app.state.emailer.sent[-1]["body"]
    token = body.split("token=", 1)[1].split()[0]
    resp = await client.post("/auth/verify", json={"token": token})
    assert resp.status_code == 200, resp.text
    # Like the SPA: echo the readable CSRF cookie on state-changing requests.
    client.headers["X-CSRF-Token"] = resp.cookies[app.state.settings.csrf_cookie_name]
    me = await client.get("/auth/me")
    assert me.status_code == 200, me.text
    if company and me.json()["needs_company"]:
        done = await client.post("/auth/signup/company", json=COMPANY)
        assert done.status_code == 201, done.text
        me = await client.get("/auth/me")
    return me.json()


@pytest.fixture
async def session_user(client, app):
    """Logged-in owner with their auto-created trial org."""
    me = await login(client, app)
    return {"me": me, "org_id": me["orgs"][0]["id"]}


@pytest.fixture
async def site(client, session_user):
    resp = await client.post(
        f"/api/v1/orgs/{session_user['org_id']}/sites",
        json={"name": "Test Site", "domains": ["example.com"]},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


INTERNAL = {"X-Internal-Token": "dev-internal-token"}


@asynccontextmanager
async def user_client(app, email: str):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        me = await login(c, app, email)
        c.me = me  # type: ignore[attr-defined]
        yield c


def invite_link(app) -> str:
    body = app.state.emailer.sent[-1]["body"]
    line = next(ln for ln in body.splitlines() if "/invite/" in ln)
    return line.strip().rsplit("/invite/", 1)[1]


async def add_member(client, org_id: str, email: str, role: str) -> None:
    """Invite ``email`` and accept as that (signed-in) person: the only way in."""
    resp = await client.post(f"/api/v1/orgs/{org_id}/members", json={"email": email, "role": role})
    assert resp.status_code == 201, resp.text
    app = client._transport.app
    token = invite_link(app)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as invitee:
        await login(invitee, app, email, company=False)
        accepted = await invitee.post(
            f"/api/v1/invites/{token}/accept", json={"accept_terms": True}
        )
        assert accepted.status_code == 200, accepted.text


@pytest.fixture
async def team(app, client, session_user, site):
    """Owner (client) + an admin and a member of the owner's org, each with a client."""
    org_id = session_user["org_id"]
    await add_member(client, org_id, "admin@example.com", "admin")
    await add_member(client, org_id, "member@example.com", "member")
    q = f"?site={site['id']}"
    async with user_client(app, "admin@example.com") as admin, user_client(
        app, "member@example.com"
    ) as member:
        yield {"org_id": org_id, "site": site, "q": q, "owner": client, "admin": admin,
               "member": member, "owner_id": session_user["me"]["id"],
               "admin_id": admin.me["id"], "member_id": member.me["id"]}
