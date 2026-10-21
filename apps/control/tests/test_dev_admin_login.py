"""Local dev only: a FENCEPOST_ADMIN_EMAILS address signs straight into the
admin panel (no link, no TOTP). Everywhere else the endpoint does not exist
and the real admin rule (TOTP enrolled + fresh) holds."""

import pytest
from sqlalchemy import select

from fencepost_control.models import User

ADMIN = "owner@example.com"
LOCAL = "http://app.localhost:5173/_control"


def _dev(app, **overrides):
    s = app.state.settings
    for key, value in {
        "environment": "dev",
        "base_url": LOCAL,
        "admin_emails": ADMIN,
        **overrides,
    }.items():
        setattr(s, key, value)


async def test_a_listed_address_signs_straight_into_the_admin_panel(client, app):
    _dev(app)
    resp = await client.post("/admin/auth/dev-login", json={"email": " Owner@Example.com "})
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True

    session = (await client.get("/admin/v1/session")).json()
    assert session["user"]["email"] == ADMIN
    assert session["mfa_enrolled"] is True and session["mfa_fresh"] is True
    assert session["dev_login"] is True
    # A guarded admin endpoint answers without any TOTP set up.
    assert (await client.get("/admin/v1/kpis/overview")).status_code == 200

    async with app.state.sessionmaker() as db:
        user = await db.scalar(select(User).where(User.email == ADMIN))
        assert user is not None and user.is_admin and user.totp_enabled_at is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"environment": "test"},  # the suite keeps the real rule
        {"environment": "production"},
        {"environment": "staging"},
        {"base_url": "https://control.fencepost.dev"},  # dev, but not local
        {"base_url": "http://192.168.1.20:8000"},
        {"admin_emails": "someone-else@example.com"},  # not listed
        {"admin_emails": ""},
    ],
)
async def test_the_dev_login_does_not_exist_anywhere_else(client, app, overrides):
    _dev(app, **overrides)
    resp = await client.post("/admin/auth/dev-login", json={"email": ADMIN})
    assert resp.status_code == 404
    assert "set-cookie" not in resp.headers


async def test_a_suspended_admin_cannot_use_it(client, app):
    from fencepost_control.db import utcnow

    _dev(app)
    async with app.state.sessionmaker() as db:
        db.add(User(email=ADMIN, is_admin=True, suspended_at=utcnow()))
        await db.commit()
    assert (await client.post("/admin/auth/dev-login", json={"email": ADMIN})).status_code == 404


async def test_outside_dev_an_admin_without_totp_is_still_refused(client, app):
    """The bypass only applies with all three conditions; the test environment
    keeps the real rule even for a listed address on a local base URL."""
    _dev(app, environment="test")
    from tests.conftest import login

    await login(client, app, ADMIN)
    resp = await client.get("/admin/v1/kpis/overview")
    assert resp.status_code == 403
    assert resp.json()["detail"]["code"] == "mfa_not_enrolled"
