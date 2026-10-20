"""Website and product on two origins (FENCEPOST_SITE_URL + FENCEPOST_DASHBOARD_URL).

Everything that leads into the product (sign-in links, invites, Checkout and
portal returns, email buttons) uses the app origin; the website's pages (the
Impressum / privacy footer, public report share URLs) use the site origin; CORS
and the CSRF origin check accept both.
"""

import pytest

from fencepost_control.config import Settings
from fencepost_control.services.billing import FakeStripe
from tests.conftest import login

SITE = "https://fencepost.dev"
APP = "https://app.fencepost.dev"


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
        base_url="https://control.fencepost.dev",
        dashboard_url=APP,
        site_url=f"{SITE}/",
        cors_origins="",
    )


def test_both_origins_are_cors_and_csrf_trusted(settings):
    assert settings.cors_allowed_origins == [APP, SITE]
    assert {APP, SITE} <= settings.trusted_origins
    assert settings.public_site_url == SITE


def test_one_origin_by_default():
    single = Settings(_env_file=None, dashboard_url="https://app.example.com/", site_url="",
                      cors_origins="https://app.example.com")
    assert single.public_site_url == "https://app.example.com"
    assert single.cors_allowed_origins == ["https://app.example.com"]


@pytest.mark.parametrize("origin", [SITE, APP])
async def test_cors_preflight_allows_site_and_app(client, origin):
    resp = await client.options(
        "/auth/me",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == origin
    assert resp.headers["access-control-allow-credentials"] == "true"


async def test_cors_refuses_other_origins(client):
    resp = await client.options(
        "/auth/me",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in resp.headers


@pytest.mark.parametrize("origin", [SITE, APP])
async def test_sign_in_is_accepted_from_both_origins(client, origin):
    resp = await client.post(
        "/auth/magic-link", json={"email": "a@example.com"}, headers={"Origin": origin}
    )
    assert resp.status_code == 200, resp.text


async def test_sign_in_from_another_origin_is_refused(client):
    resp = await client.post(
        "/auth/magic-link", json={"email": "a@example.com"},
        headers={"Origin": "https://evil.example"},
    )
    assert resp.status_code == 403


async def test_magic_link_and_footer(client, app):
    resp = await client.post("/auth/magic-link", json={"email": "owner@example.com"})
    assert resp.json()["dev_link"].startswith(f"{APP}/login/verify?token=")
    mail = app.state.emailer.sent[-1]
    assert f"{APP}/login/verify?token=" in mail["body"]
    assert f"{SITE}/legal/imprint" in mail["html"]
    assert f"{SITE}/legal/privacy" in mail["html"]
    assert f"{APP}/legal" not in mail["html"]


async def test_mutation_with_session_from_the_app_origin(client, app, session_user):
    org_id = session_user["org_id"]
    resp = await client.patch(
        f"/api/v1/orgs/{org_id}", json={"name": "Renamed"}, headers={"Origin": APP}
    )
    assert resp.status_code == 200, resp.text


async def test_checkout_and_portal_return_to_the_app(client, app, session_user, monkeypatch):
    seen: dict[str, str] = {}
    stripe: FakeStripe = app.state.stripe
    checkout, portal = stripe.create_checkout_session, stripe.create_portal_session

    async def spy_checkout(customer, org_id, plan, success_url, cancel_url):
        seen.update(success=success_url, cancel=cancel_url)
        return await checkout(customer, org_id, plan, success_url, cancel_url)

    async def spy_portal(customer, return_url, plan=None):
        seen["portal"] = return_url
        return await portal(customer, return_url, plan=plan)

    monkeypatch.setattr(stripe, "create_checkout_session", spy_checkout)
    monkeypatch.setattr(stripe, "create_portal_session", spy_portal)
    org_id = session_user["org_id"]
    resp = await client.post(f"/api/v1/orgs/{org_id}/billing/checkout", json={"plan": "starter"})
    assert resp.status_code == 200, resp.text
    assert seen["success"].startswith(f"{APP}/billing?status=success")
    assert seen["cancel"].startswith(f"{APP}/")
    resp = await client.post(f"/api/v1/orgs/{org_id}/billing/portal", json={})
    assert resp.status_code == 200, resp.text
    assert seen["portal"] == f"{APP}/billing?status=portal"


async def test_invite_link_is_on_the_app(client, app, site):
    resp = await client.post(
        f"/api/v1/org/invites?site={site['id']}", json={"email": "new@example.com"}
    )
    assert resp.status_code == 201, resp.text
    assert f"{APP}/invite/fpi_" in app.state.emailer.sent[-1]["body"]


async def test_public_report_url_is_on_the_site(client, site):
    resp = await client.post(f"/api/v1/sites/{site['id']}/report-share", json={"range": "7d"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["url"].startswith(f"{SITE}/r/")


async def test_second_login_uses_app_links(client, app):
    me = await login(client, app, "second@example.com")
    assert me["email"] == "second@example.com"
