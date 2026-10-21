"""Sign-up, single-use sign-in links, the dev-only link gate, /auth/config, next= paths."""

from urllib.parse import unquote

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.models import Membership, Org, User
from fencepost_control.services import plans
from fencepost_control.services.accounts import (
    DEFAULT_NEXT,
    create_org_with_owner,
    dev_links_enabled,
    issue_link_token,
    safe_next,
)
from fencepost_control.services.emailer import ConsoleEmailer
from tests.conftest import COMPANY, PRODUCTION_REQUIRED, login


def _token(app) -> str:
    return app.state.emailer.sent[-1]["body"].split("token=", 1)[1].split()[0]


async def _app_with(settings, **overrides):
    """An app whose settings differ from the fixture (environment, GitHub, ...)."""
    s = settings.model_copy(update=overrides)
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=s, engine=engine)
    application.state.emailer = ConsoleEmailer()
    return application, engine


# --- next= validation ---


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "overview",
        "https://evil.example/",
        "http:/evil.example",
        "//evil.example/x",
        "/\\evil.example",
        "/\\/evil.example",
        "\\\\evil.example",
        "/\t/evil.example",
        "/\n/evil.example",
        "/ /evil.example",
        "javascript:alert(1)",
        "/login",
        "/login/verify?token=x",
        "/signup?next=/x",
        "/" + "a" * 2001,
    ],
)
def test_safe_next_rejects_anything_off_origin_or_looping(raw):
    assert safe_next(raw) == DEFAULT_NEXT


@pytest.mark.parametrize(
    "raw", ["/overview", "/traffic?range=7d&site=site_1", "/bots#gptbot", "/onboarding", "/loginx"]
)
def test_safe_next_keeps_same_origin_paths(raw):
    assert safe_next(raw) == raw


# --- dev-link gate ---


@pytest.mark.parametrize(
    ("environment", "resend", "expected"),
    [
        ("dev", None, True),
        ("test", None, True),
        ("dev", "re_configured", False),  # real delivery configured → links only by email
        ("production", None, False),
        ("staging", None, False),
        ("Dev", None, False),
        ("", None, False),
    ],
)
def test_dev_links_gate(settings, environment, resend, expected):
    s = settings.model_copy(update={"environment": environment, "resend_api_key": resend})
    assert dev_links_enabled(s) is expected


async def test_dev_link_is_returned_in_test_environment(client, app):
    resp = await client.post("/auth/magic-link", json={"email": "dev@example.com"})
    body = resp.json()
    assert body["sent"] is True
    assert body["dev_link"].startswith("http://localhost:5173/login/verify?token=")
    assert body["dev_link"].endswith(_token(app))


@pytest.mark.parametrize("environment", ["production", "staging"])
async def test_dev_link_never_returned_outside_dev(settings, environment):
    app, engine = await _app_with(
        settings, environment=environment, **PRODUCTION_REQUIRED
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            for path, payload in (
                ("/auth/magic-link", {"email": "p@example.com"}),
                (
                    "/auth/signup",
                    {"email": "q@example.com", "first_name": "Q", "last_name": "R",
                     "accept_terms": True},
                ),
            ):
                resp = await c.post(path, json=payload)
                assert resp.status_code == 200, resp.text
                assert resp.json() == {"sent": True}
                assert "token=" not in resp.text
            assert (await c.get("/auth/config")).json()["dev_links"] is False
    finally:
        await engine.dispose()


# --- /auth/config ---


async def test_auth_config_defaults(client):
    resp = await client.get("/auth/config")
    assert resp.status_code == 200
    assert resp.json() == {
        "github": False,
        "environment": "test",
        "dev_links": True,
        "block_disposable_emails": True,
    }


async def test_auth_config_reports_github_without_secrets(settings):
    app, engine = await _app_with(
        settings,
        github_client_id="gh-client-id",
        github_client_secret="gh-client-secret-value",
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            resp = await c.get("/auth/config")
            assert "open_dashboard" not in resp.json()
            assert resp.json()["github"] is True
            for secret in ("gh-client-id", "gh-client-secret-value", "test-secret"):
                assert secret not in resp.text

            gh = await c.get("/auth/github", params={"next": "//evil.example"},
                             follow_redirects=False)
            assert gh.status_code == 307
            assert unquote(gh.cookies.get("fp_next")) == DEFAULT_NEXT
            gh = await c.get("/auth/github", params={"next": "/bots"}, follow_redirects=False)
            assert unquote(gh.cookies.get("fp_next")) == "/bots"
    finally:
        await engine.dispose()


# --- verify: single use, expiry, next ---


async def test_verify_sets_session_and_returns_next(client, app):
    await login(client, app, "v@example.com")
    client.cookies.clear()
    await client.post(
        "/auth/magic-link", json={"email": "v@example.com", "next": "/traffic?range=7d"}
    )
    resp = await client.post("/auth/verify", json={"token": _token(app)})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body.pop("csrf_token")  # for a dashboard on another origin
    assert body == {"ok": True, "next": "/traffic?range=7d", "created": False}
    assert "fp_session" in resp.cookies
    me = await client.get("/auth/me")
    assert me.json()["email"] == "v@example.com"


async def test_verify_never_returns_an_off_origin_next(client, app):
    await login(client, app, "o@example.com")
    await client.post("/auth/magic-link", json={"email": "o@example.com", "next": "//evil.example"})
    resp = await client.post("/auth/verify", json={"token": _token(app)})
    assert resp.json()["next"] == DEFAULT_NEXT


async def test_link_works_exactly_once(client, app):
    await client.post("/auth/magic-link", json={"email": "once@example.com"})
    token = _token(app)
    assert (await client.post("/auth/verify", json={"token": token})).status_code == 200
    again = await client.post("/auth/verify", json={"token": token})
    assert again.status_code == 400
    assert again.json()["detail"]["code"] == "used"
    preview = await client.post("/auth/verify/preview", json={"token": token},
                                headers={"X-CSRF-Token": client.cookies["fp_csrf"]})
    assert preview.status_code == 400 and preview.json()["detail"]["code"] == "used"


async def test_expired_and_invalid_links(client, app):
    await client.post("/auth/magic-link", json={"email": "late@example.com"})
    token = _token(app)
    app.state.settings.magic_link_max_age = -1
    expired = await client.post("/auth/verify", json={"token": token})
    assert expired.status_code == 400
    assert expired.json()["detail"]["code"] == "expired"
    garbage = await client.post("/auth/verify", json={"token": "garbage"})
    assert garbage.json()["detail"]["code"] == "invalid"


async def test_token_without_nonce_is_invalid(client, app):
    from fencepost_control.services.security import magic_link_serializer

    legacy = magic_link_serializer("test-secret").dumps({"email": "old@example.com"})
    resp = await client.post("/auth/verify", json={"token": legacy})
    assert resp.json()["detail"]["code"] == "invalid"


async def test_get_callback_never_redeems_it_hands_over_to_the_confirm_page(app):
    """Login CSRF: a link opened by a GET (an <img>, a prefetch, a forwarded
    link) must not sign the browser in; only POST /auth/verify redeems."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        await c.post("/auth/magic-link", json={"email": "cb@example.com", "next": "/bots"})
        token = _token(app)
        resp = await c.get("/auth/callback", params={"token": token}, follow_redirects=False)
        assert resp.status_code == 302
        assert resp.headers["location"] == f"http://localhost:5173/login/verify?token={token}"
        assert not [h for h in resp.headers.get_list("set-cookie") if "fp_session" in h]
        assert (await c.get("/auth/me")).status_code == 401
        # The confirm step shows whose account the link opens, without using it up.
        preview = await c.post("/auth/verify/preview", json={"token": token})
        assert preview.json() == {"email": "cb@example.com", "signup": False}
        done = await c.post("/auth/verify", json={"token": token})
        assert done.status_code == 200
        assert done.json()["next"] == "/signup/company?next=%2Fbots"


async def test_preview_reports_signup_links_and_bad_tokens(client, app):
    resp = await client.post("/auth/signup", json={
        "email": "fresh@example.com", "first_name": "F", "last_name": "R", "accept_terms": True})
    assert resp.status_code == 200, resp.text
    preview = await client.post("/auth/verify/preview", json={"token": _token(app)})
    assert preview.json() == {"email": "fresh@example.com", "signup": True}
    bad = await client.post("/auth/verify/preview", json={"token": "garbage"})
    assert bad.status_code == 400 and bad.json()["detail"]["code"] == "invalid"


# --- sign-up ---


async def test_signup_creates_user_org_owner_and_trial(client, app):
    resp = await client.post(
        "/auth/signup",
        json={"email": " Founder@Example.com ", "first_name": "Ada", "last_name": "Founder",
              "accept_terms": True, "next": "/onboarding"},
    )
    assert resp.status_code == 200, resp.text
    assert app.state.emailer.sent[-1]["subject"] == "Confirm your Fencepost account"
    assert app.state.emailer.sent[-1]["to"] == "founder@example.com"
    # nothing exists before the address is proven
    async with app.state.sessionmaker() as db:
        from sqlalchemy import select

        assert await db.scalar(select(User).where(User.email == "founder@example.com")) is None

    verified = await client.post("/auth/verify", json={"token": _token(app)})
    # The account exists now, the org does not: step 2 comes first.
    assert {k: v for k, v in verified.json().items() if k != "csrf_token"} == {
        "ok": True, "next": "/signup/company?next=%2Fonboarding", "created": True
    }
    client.headers["X-CSRF-Token"] = verified.json()["csrf_token"]
    me = (await client.get("/auth/me")).json()
    assert me["email"] == "founder@example.com"
    assert me["name"] == "Ada Founder"
    assert (me["first_name"], me["last_name"]) == ("Ada", "Founder")
    assert me["needs_company"] is True and me["consent_missing"] is False
    assert me["email_verified_at"] and me["orgs"] == []

    done = await client.post(
        "/auth/signup/company",
        json={"company_name": "Acme Labs", "website": "https://www.Acme.example/en",
              "country": "DE", "vat_id": "DE 123 456 789", "job_role": "cto",
              "company_size": "11-50", "primary_goals": ["stop_ai_training", "monetize"]},
    )
    assert done.status_code == 201, done.text
    assert done.json()["next"] == "/onboarding"
    me = (await client.get("/auth/me")).json()
    assert me["needs_company"] is False and me["job_role"] == "cto"
    assert me["orgs"] == [
        {"id": me["orgs"][0]["id"], "name": "Acme Labs", "plan": "growth",
         "features": plans.entitlements("growth"), "role": "owner",
         "sites": 0, "intended_plan": None, "trial_ends_at": me["orgs"][0]["trial_ends_at"],
         "subscribed": False, "region": "eu", "country": "DE", "vat_id": "DE123456789",
         "website": "www.acme.example", "company_size": "11-50",
         "primary_goals": ["stop_ai_training", "monetize"],
         "mfa_required": False, "mfa_deadline": None, "mfa_restricted": False}
    ]
    assert me["orgs"][0]["trial_ends_at"].endswith("Z")
    org = (await client.get(f"/api/v1/orgs/{me['orgs'][0]['id']}")).json()
    assert org["trial_ends_at"] is not None
    assert org["intended_plan"] is None


# --- the plan picked on the pricing page travels with the sign-up link ---


async def test_signup_carries_the_chosen_plan_to_the_first_org(client, app):
    resp = await client.post(
        "/auth/signup",
        json={"email": "starter@example.com", "first_name": "S", "last_name": "T",
              "accept_terms": True, "plan": "starter", "next": "/onboarding"},
    )
    assert resp.status_code == 200, resp.text
    # The intent lives in the signed link, not in this browser: the link may be
    # opened elsewhere and must still end in the Starter checkout.
    verified = await client.post("/auth/verify", json={"token": _token(app)})
    assert verified.json()["next"] == "/signup/company?plan=starter&next=%2Fonboarding"
    client.headers["X-CSRF-Token"] = verified.json()["csrf_token"]
    company = {k: v for k, v in COMPANY.items() if k not in ("accept_terms",)}
    done = await client.post("/auth/signup/company", json={**company, "plan": "starter"})
    assert done.status_code == 201, done.text
    me = (await client.get("/auth/me")).json()
    assert me["orgs"][0]["intended_plan"] == "starter"
    assert me["orgs"][0]["plan"] == "growth"  # the trial still applies, the intent is separate
    org_id = me["orgs"][0]["id"]
    assert (await client.get(f"/api/v1/orgs/{org_id}")).json()["intended_plan"] == "starter"

    # The wizard's plan step can change the choice; the billed plan is untouched.
    patched = await client.patch(f"/api/v1/orgs/{org_id}", json={"intended_plan": "agency"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["intended_plan"] == "agency" and patched.json()["plan"] == "growth"
    assert (
        await client.patch(f"/api/v1/orgs/{org_id}", json={"intended_plan": "enterprise"})
    ).status_code == 422


async def test_signup_refuses_unknown_plans(client):
    resp = await client.post(
        "/auth/signup",
        json={"email": "p@example.com", "first_name": "P", "last_name": "Q",
              "accept_terms": True, "plan": "enterprise"},
    )
    assert resp.status_code == 422


async def test_signup_with_a_plan_for_an_existing_account_lands_in_its_checkout(client, app):
    me = await login(client, app, "returning@example.com")
    resp = await client.post(
        "/auth/signup",
        json={"email": "returning@example.com", "first_name": "R", "last_name": "S",
              "accept_terms": True, "plan": "agency", "next": "/onboarding"},
    )
    assert resp.status_code == 200
    assert set(resp.json()) == {"sent", "dev_link"}  # still indistinguishable from a new address
    verified = await client.post("/auth/verify", json={"token": _token(app)})
    assert verified.json() == {
        **{k: v for k, v in verified.json().items() if k == "csrf_token"},
        "ok": True, "next": "/billing?checkout=agency", "created": False,
    }
    after = (await client.get("/auth/me")).json()
    assert [o["id"] for o in after["orgs"]] == [o["id"] for o in me["orgs"]]
    assert after["orgs"][0]["intended_plan"] is None  # no new org, nothing stored

    # Free carries no checkout: the plain sign-in path applies.
    await client.post(
        "/auth/signup",
        json={"email": "returning@example.com", "first_name": "R", "last_name": "S",
              "accept_terms": True, "plan": "free", "next": "/onboarding"},
    )
    assert (await client.post("/auth/verify", json={"token": _token(app)})).json()["next"] == (
        "/onboarding"
    )


async def test_signup_requires_terms_and_names(client):
    base = {"email": "t@example.com", "first_name": "T", "last_name": "U", "accept_terms": True}
    for bad in (
        {"accept_terms": False},
        {"first_name": "   "},
        {"last_name": ""},
        {"email": "nope"},
        {"email": "x@mailinator.com"},
    ):
        resp = await client.post("/auth/signup", json={**base, **bad})
        assert resp.status_code == 422, bad


async def test_signup_for_existing_account_only_signs_in(client, app):
    me = await login(client, app, "known@example.com")
    resp = await client.post(
        "/auth/signup",
        json={"email": "known@example.com", "first_name": "K", "last_name": "L",
              "accept_terms": True},
    )
    assert resp.status_code == 200
    assert set(resp.json()) == {"sent", "dev_link"}  # same shape as for a new address
    assert app.state.emailer.sent[-1]["subject"] == "Sign in to Fencepost"
    verified = await client.post("/auth/verify", json={"token": _token(app)})
    assert verified.json()["created"] is False
    after = (await client.get("/auth/me")).json()
    assert [o["id"] for o in after["orgs"]] == [o["id"] for o in me["orgs"]]


async def test_me_counts_sites_per_org(client, session_user, site):
    me = (await client.get("/auth/me")).json()
    assert me["orgs"][0]["sites"] == 1


# --- first org gets the trial, later ones do not ---


async def test_only_a_users_first_org_starts_a_trial(client, app, session_user, settings):
    second = await client.post("/api/v1/orgs", json={"name": "Side project"})
    assert second.status_code == 201
    assert second.json()["plan"] == "free"
    assert second.json()["trial_ends_at"] is None

    async with app.state.sessionmaker() as db:
        user = User(email="orgless@example.com")
        db.add(user)
        await db.flush()
        org = await create_org_with_owner(db, settings, user, "First")
        await db.commit()
        assert org.plan == "growth" and org.trial_ends_at is not None
        role = await db.get(Membership, (user.id, org.id))
        assert role.role == "owner"
        assert (await db.get(Org, org.id)).name == "First"


def test_issued_tokens_carry_a_sanitised_next(settings):
    from fencepost_control.services.security import magic_link_serializer

    token = issue_link_token(settings, " A@B.com ", "https://evil.example")
    data = magic_link_serializer(settings.secret_key).loads(token)
    assert data["email"] == "a@b.com"
    assert data["next"] == DEFAULT_NEXT
    assert len(data["nonce"]) >= 24
