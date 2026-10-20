"""Per-user language: users.locale, PATCH /auth/me, and every email in the recipient's language."""

from datetime import timedelta

import httpx
import pytest

from fencepost_control.models import Org, User
from fencepost_control.services import locale as loc
from fencepost_control.services.jobs import run_daily_tasks
from tests.conftest import login


def _token(app) -> str:
    return app.state.emailer.sent[-1]["body"].split("token=", 1)[1].split()[0]


async def _user(app, email: str) -> User | None:
    from sqlalchemy import select

    async with app.state.sessionmaker() as s:
        return await s.scalar(select(User).where(User.email == email))


# --- resolution ---


@pytest.mark.parametrize(
    ("raw", "want"),
    [("de", "de"), ("de-AT", "de"), ("DE_ch", "de"), ("en-GB", "en"), ("fr", None), (None, None)],
)
def test_normalize(raw, want):
    assert loc.normalize(raw) == want


def test_accept_language_honours_q_values_and_skips_unsupported():
    assert loc.from_accept_language("fr-FR,fr;q=0.9,de;q=0.8,en;q=0.7") == "de"
    assert loc.from_accept_language("en;q=0.5, de-AT") == "de"
    assert loc.from_accept_language("fr, it;q=0.8") is None
    assert loc.from_accept_language("de;q=0") is None
    assert loc.from_accept_language("") is None


def test_pick_takes_the_first_supported_else_english():
    assert loc.pick(None, "fr", "de-AT") == "de"
    assert loc.pick(None, None) == "en"


# --- /auth/me ---


async def test_me_reports_and_patch_sets_and_clears_the_locale(client, app, session_user):
    assert session_user["me"]["locale"] is None
    resp = await client.patch("/auth/me", json={"locale": "de"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["locale"] == "de"
    assert (await client.get("/auth/me")).json()["locale"] == "de"
    assert (await _user(app, "owner@example.com")).locale == "de"

    # An empty body changes nothing; null goes back to "follow the browser".
    assert (await client.patch("/auth/me", json={})).json()["locale"] == "de"
    assert (await client.patch("/auth/me", json={"locale": None})).json()["locale"] is None

    assert (await client.patch("/auth/me", json={"locale": "fr"})).status_code == 422


async def test_patch_me_needs_a_session(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as anon:
        assert (await anon.patch("/auth/me", json={"locale": "de"})).status_code in (401, 403)


# --- auth emails ---


async def test_signup_in_german_sends_german_mail_and_the_account_keeps_the_language(client, app):
    resp = await client.post(
        "/auth/signup",
        json={
            "email": "neu@example.com",
            "first_name": "Ada",
            "last_name": "Neu",
            "accept_terms": True,
            "locale": "de",
        },
    )
    assert resp.status_code == 200, resp.text
    mail = app.state.emailer.sent[-1]
    assert mail["subject"] == "Bestätigen Sie Ihr Fencepost-Konto"
    assert "Hallo Ada" in mail["body"] and "Impressum" in mail["body"]
    assert 'lang="de"' in mail["html"]

    await client.get("/auth/callback", params={"token": _token(app)}, follow_redirects=False)
    assert (await _user(app, "neu@example.com")).locale == "de"


async def test_magic_link_follows_accept_language_for_a_new_address(client, app):
    resp = await client.post(
        "/auth/magic-link",
        json={"email": "fremd@example.com"},
        headers={"Accept-Language": "de-AT,de;q=0.9,en;q=0.5"},
    )
    assert resp.status_code == 200
    assert app.state.emailer.sent[-1]["subject"] == "Bestätigen Sie Ihr Fencepost-Konto"


async def test_without_any_language_hint_mail_is_english_and_nothing_is_stored(client, app):
    await client.post("/auth/magic-link", json={"email": "plain@example.com"})
    assert app.state.emailer.sent[-1]["subject"] == "Confirm your Fencepost account"
    await client.get("/auth/callback", params={"token": _token(app)}, follow_redirects=False)
    assert (await _user(app, "plain@example.com")).locale is None


async def test_the_users_own_choice_beats_the_request_locale(client, app, session_user):
    await client.patch("/auth/me", json={"locale": "de"})
    await client.post("/auth/magic-link", json={"email": "owner@example.com", "locale": "en"})
    mail = app.state.emailer.sent[-1]
    assert mail["subject"] == "Bei Fencepost anmelden"
    assert "Benachrichtigungen verwalten" not in mail["body"]  # transactional


# --- invites + owner emails ---


async def test_invite_uses_the_inviters_locale_for_a_new_address(client, app, site):
    q = f"?site={site['id']}"
    resp = await client.post(
        f"/api/v1/org/invites{q}", json={"email": "gast@example.com", "locale": "de"}
    )
    assert resp.status_code == 201, resp.text
    mail = app.state.emailer.sent[-1]
    assert mail["to"] == "gast@example.com"
    assert mail["subject"] == "Einladung zu Acme GmbH auf Fencepost"
    assert "Rolle Mitglied" in mail["body"]

    invite_id = resp.json()["id"]
    resend = await client.post(f"/api/v1/org/invites/{invite_id}/resend{q}", json={"locale": "en"})
    assert resend.status_code == 200, resend.text
    assert app.state.emailer.sent[-1]["subject"].startswith("You've been invited")


async def test_trial_ending_email_is_in_the_owners_language(client, app, session_user):
    await client.patch("/auth/me", json={"locale": "de"})
    async with app.state.sessionmaker() as s:
        org = await s.get(Org, session_user["org_id"])
        now = org.trial_ends_at - timedelta(days=2)
        await run_daily_tasks(
            s, app.state.stripe, app.state.emailer, app.state.notifier, now=now
        )
    (mail,) = [m for m in app.state.emailer.sent if "Testphase" in m["subject"]]
    assert mail["subject"] == "Ihre Fencepost-Testphase für Acme GmbH endet in 2 Tagen"
    assert "Free-Tarif" in mail["body"]


async def test_alert_destinations_get_the_owners_language(app, session_user, client):
    from fencepost_control.services.alert_config import with_locales

    await client.patch("/auth/me", json={"locale": "de"})
    site = (
        await client.post(
            f"/api/v1/orgs/{session_user['org_id']}/sites",
            json={"name": "Test Site", "domains": ["example.com"]},
        )
    ).json()
    await login(client, app, "kollege@example.com")
    async with app.state.sessionmaker() as s:
        dests = await with_locales(
            s,
            site["id"],
            [
                {"type": "email", "to": "ops@elsewhere.example"},
                {"type": "email", "to": "kollege@example.com"},
                {"type": "slack", "url": "https://hooks.slack.com/services/x"},
            ],
        )
    # No account, or an account without a choice of its own: the owner's language;
    # Slack (and webhooks) always the owner's.
    assert [d.get("locale") for d in dests] == ["de", "de", "de"]
