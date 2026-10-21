"""Two-step registration: validation, consents, company step, admins, GitHub, profile."""

import base64
import hashlib
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import select

from fencepost_control.api import auth as auth_api
from fencepost_control.config import Settings
from fencepost_control.main import create_app
from fencepost_control.models import LegalConsent, Membership, Org, User
from fencepost_control.seed import seed_admins, seed_demo
from fencepost_control.services import legal
from fencepost_control.services import signup as su
from tests.conftest import COMPANY, login

REPO = Path(__file__).resolve().parents[3]


def _token(app) -> str:
    return app.state.emailer.sent[-1]["body"].split("token=", 1)[1].split()[0]


STEP1 = {
    "email": "Grace@Example.com",
    "first_name": "Grace",
    "last_name": "Hopper",
    "accept_terms": True,
}
STEP2 = {k: v for k, v in COMPANY.items() if k not in ("first_name", "last_name", "accept_terms")}


async def _step1(client, app, **overrides) -> dict:
    resp = await client.post(
        "/auth/signup",
        json={**STEP1, **overrides},
        headers={"user-agent": "Mozilla/5.0 test", "x-forwarded-for": "203.0.113.77"},
    )
    assert resp.status_code == 200, resp.text
    verified = await client.post("/auth/verify", json={"token": _token(app)})
    assert verified.status_code == 200, verified.text
    client.headers["X-CSRF-Token"] = verified.json()["csrf_token"]
    return verified.json()


# --- pure validation ----------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Ada@Example.COM ", "ada@example.com"),
        ("jane@Bücher.example", "jane@xn--bcher-kva.example"),
        ("x@XN--BCHER-KVA.example", "x@xn--bcher-kva.example"),
    ],
)
def test_emails_are_trimmed_lowercased_and_idna(raw, expected):
    assert su.normalize_email(raw) == expected


@pytest.mark.parametrize("raw", ["", "nope", "a@", "@b.com", "a b@c.com"])
def test_malformed_emails_are_refused(raw):
    with pytest.raises(su.SignupError) as err:
        su.normalize_email(raw)
    assert err.value.code == "invalid_email"


def test_disposable_domains_and_their_subdomains():
    assert su.is_disposable("x@mailinator.com")
    assert su.is_disposable("x@eu.mailinator.com")
    assert not su.is_disposable("x@notmailinator.com")
    assert not su.is_disposable("x@example.com")


@pytest.mark.parametrize(
    ("country", "raw", "expected"),
    [
        ("AT", "ATU12345678", "ATU12345678"),
        ("AT", "u 1234 5678", "ATU12345678"),
        ("DE", "DE123456789", "DE123456789"),
        ("DE", "123.456.789", "DE123456789"),
        ("GR", "EL123456789", "EL123456789"),
        ("GR", "123456789", "EL123456789"),
        ("FR", "FRXX123456789", "FRXX123456789"),
        ("NL", "NL123456789B01", "NL123456789B01"),
        ("IE", "IE1234567WA", "IE1234567WA"),
        ("IE", "IE1A23456B", "IE1A23456B"),
        ("ES", "ESX1234567X", "ESX1234567X"),
        ("SE", "SE123456789001", "SE123456789001"),
        ("BE", "BE0123456789", "BE0123456789"),
        ("CH", "CHE-123.456.789 MWST", "CHE123456789MWST"),
        ("GB", "GB123456789", "GB123456789"),
        ("PL", "", None),
        ("US", None, None),
    ],
)
def test_vat_ids_match_the_countrys_format(country, raw, expected):
    assert su.normalize_vat(country, raw) == expected


@pytest.mark.parametrize(
    ("country", "raw", "code"),
    [
        ("AT", "AT12345678", "vat_format"),  # the U is part of the Austrian format
        ("DE", "DE12345678", "vat_format"),
        ("NL", "NL123456789", "vat_format"),
        ("FR", "FRIO123456789", "vat_format"),  # I and O are never used
        ("SE", "SE123456789012", "vat_format"),
        ("DE", "ATU12345678", "vat_format"),  # another country's number
        ("US", "123456789", "vat_unsupported"),
    ],
)
def test_vat_ids_with_a_wrong_format_are_refused(country, raw, code):
    with pytest.raises(su.SignupError) as err:
        su.normalize_vat(country, raw)
    assert (err.value.field, err.value.code) == ("vat_id", code)


def test_every_eu_country_has_a_vat_pattern_and_is_a_country():
    assert su.EU_COUNTRIES <= set(su.VAT_PATTERNS)
    assert su.EU_COUNTRIES <= su.COUNTRIES
    assert len(su.COUNTRIES) == 249


def test_websites_become_bare_domains():
    assert su.normalize_website("https://WWW.Example.com/de?x=1") == "www.example.com"
    assert su.normalize_website("shop.example.co.uk:8443") == "shop.example.co.uk"
    assert su.normalize_website("bücher.example") == "xn--bcher-kva.example"
    for bad in ("", "localhost", "http://", "exa mple.com", "-x.com"):
        with pytest.raises(su.SignupError):
            su.normalize_website(bad)


def test_ip_prefix_never_keeps_the_address():
    assert su.ip_prefix("203.0.113.77") == "203.0.113.0/24"
    assert su.ip_prefix("2001:db8:aa:bb::1") == "2001:db8:aa::/48"
    assert su.ip_prefix("::ffff:198.51.100.9") == "198.51.100.0/24"
    assert su.ip_prefix("unknown") is None


def test_region_follows_the_country():
    assert su.suggested_region("AT") == "eu"
    assert su.suggested_region("US") == "us"
    assert su.suggested_region("BR") == "us"
    assert su.suggested_region("JP") == "eu"


def test_names_split_for_github():
    assert su.split_name("Grace Brewster Hopper") == ("Grace Brewster", "Hopper")
    assert su.split_name("Linus") == ("Linus", None)
    assert su.split_name(None) == (None, None)


# --- step 1 -------------------------------------------------------------------


async def test_step1_stores_nothing_until_the_link_is_opened(client, app):
    resp = await client.post("/auth/signup", json=STEP1)
    assert resp.status_code == 200
    async with app.state.sessionmaker() as db:
        assert (await db.scalars(select(User))).all() == []
        assert (await db.scalars(select(LegalConsent))).all() == []


async def test_opening_the_link_creates_the_user_with_consent_rows(client, app):
    app.state.settings.trusted_proxy_hops = 1
    verified = await _step1(client, app, marketing_opt_in=True)
    assert verified["created"] is True
    assert verified["next"].startswith("/signup/company")
    async with app.state.sessionmaker() as db:
        user = await db.scalar(select(User).where(User.email == "grace@example.com"))
        assert user.email_verified_at is not None
        assert user.marketing_opt_in is True and user.marketing_opt_in_at is not None
        rows = (await db.scalars(select(LegalConsent).where(LegalConsent.user_id == user.id))).all()
        assert sorted(r.document for r in rows) == ["privacy", "terms"]
        for row in rows:
            assert row.version == legal.current_version(row.document)
            assert row.source == "signup"
            assert row.ip_prefix == "203.0.113.0/24"
            assert row.user_agent_hash == hashlib.sha256(b"Mozilla/5.0 test").hexdigest()
            assert "203.0.113.77" not in (row.ip_prefix or "")
        assert (await db.scalars(select(Membership))).all() == []


async def test_newsletter_is_off_by_default(client, app):
    await _step1(client, app)
    me = (await client.get("/auth/me")).json()
    assert me["marketing_opt_in"] is False
    assert me["needs_company"] is True and me["consent_missing"] is False


async def test_disposable_addresses_are_refused_unless_turned_off(client, app):
    resp = await client.post("/auth/signup", json={**STEP1, "email": "a@yopmail.com"})
    assert resp.status_code == 422
    assert resp.json()["detail"] == {
        "code": "disposable_email",
        "field": "email",
        "message": resp.json()["detail"]["message"],
    }
    link = await client.post("/auth/magic-link", json={"email": "a@yopmail.com"})
    assert link.status_code == 422
    app.state.settings.block_disposable_emails = False
    assert (
        await client.post("/auth/signup", json={**STEP1, "email": "a@yopmail.com"})
    ).status_code == 200


async def test_step1_field_errors_name_the_field(client):
    resp = await client.post("/auth/signup", json={**STEP1, "accept_terms": False})
    assert resp.json()["detail"]["field"] == "accept_terms"
    resp = await client.post("/auth/signup", json={**STEP1, "first_name": "  "})
    assert resp.json()["detail"]["field"] == "first_name"


# --- step 2 -------------------------------------------------------------------


async def test_step2_creates_the_trial_org_with_company_details(client, app):
    await _step1(client, app)
    done = await client.post(
        "/auth/signup/company",
        json={**STEP2, "country": "us", "website": "https://Shop.Example.com/", "vat_id": ""},
    )
    assert done.status_code == 201, done.text
    assert done.json()["org"]["region"] == "us"  # the country's suggestion
    me = (await client.get("/auth/me")).json()
    org = me["orgs"][0]
    assert (org["name"], org["plan"], org["country"], org["website"], org["vat_id"]) == (
        "Acme GmbH", "growth", "US", "shop.example.com", None,
    )
    assert me["job_role"] == "developer" and org["company_size"] == "2-10"
    again = await client.post("/auth/signup/company", json=STEP2)
    assert again.status_code == 409


@pytest.mark.parametrize(
    ("bad", "field"),
    [
        ({"country": "XX"}, "country"),
        ({"website": "not a domain"}, "website"),
        ({"country": "DE", "vat_id": "DE1"}, "vat_id"),
        ({"company_name": "   "}, "company_name"),
    ],
)
async def test_step2_explains_which_field_is_wrong(client, app, bad, field):
    await _step1(client, app)
    resp = await client.post("/auth/signup/company", json={**STEP2, **bad})
    assert resp.status_code == 422
    assert resp.json()["detail"]["field"] == field


@pytest.mark.parametrize(
    "bad", [{"job_role": "ceo"}, {"company_size": "5"}, {"primary_goals": ["world_peace"]}]
)
async def test_step2_choices_come_from_the_fixed_lists(client, app, bad):
    await _step1(client, app)
    assert (await client.post("/auth/signup/company", json={**STEP2, **bad})).status_code == 422


async def test_step2_needs_a_session(client):
    assert (await client.post("/auth/signup/company", json=STEP2)).status_code == 401


async def test_a_sign_in_link_account_gives_names_and_consent_in_step2(client, app):
    me = await login(client, app, "linkonly@example.com", company=False)
    assert me["needs_company"] is True and me["consent_missing"] is True
    no_terms = await client.post("/auth/signup/company", json={**STEP2, "first_name": "L"})
    assert no_terms.json()["detail"]["field"] == "accept_terms"
    no_name = await client.post("/auth/signup/company", json={**STEP2, "accept_terms": True})
    assert no_name.json()["detail"]["field"] == "first_name"
    done = await client.post("/auth/signup/company", json=COMPANY)
    assert done.status_code == 201
    me = (await client.get("/auth/me")).json()
    assert me["consent_missing"] is False and me["name"] == "Ada Owner"


# --- admins -------------------------------------------------------------------


async def test_admin_emails_grant_is_admin_on_creation_and_sign_in(client, app):
    app.state.settings.admin_emails = " Boss@Example.com , other@example.com"
    me = await login(client, app, "boss@example.com")
    assert me["is_admin"] is True
    plain = await login(client, app, "member@example.com")
    assert plain["is_admin"] is False
    app.state.settings.admin_emails = "member@example.com"
    assert (await login(client, app, "member@example.com"))["is_admin"] is True


async def test_the_seed_grants_admins_and_owns_the_lab_org(app):
    async with app.state.sessionmaker() as db:
        db.add(User(email="ops@example.com"))
        await db.flush()
        assert await seed_admins(db, {"ops@example.com", "nobody@example.com"}) == [
            "ops@example.com"
        ]
        info = await seed_demo(db, "ops@example.com")
        await db.commit()
        assert info["owner"] == "ops@example.com"
        org = await db.scalar(select(Org).where(Org.name == "Demo Org"))
        owner = await db.scalar(select(User).where(User.email == "ops@example.com"))
        assert owner.is_admin and await db.get(Membership, (owner.id, org.id))
        # No owner given → no account at all, and certainly no demo login.
        assert await db.scalar(select(User).where(User.email.like("%fencepost.dev"))) is None


async def test_the_seed_without_admins_creates_no_user(app):
    async with app.state.sessionmaker() as db:
        info = await seed_demo(db)
        await db.commit()
        assert info["owner"] is None
        assert (await db.scalars(select(User))).all() == []


# --- GitHub -------------------------------------------------------------------


GITHUB_EXCHANGES: list[httpx.Request] = []


def _state(start: httpx.Response) -> str:
    return parse_qs(urlsplit(start.headers["location"]).query)["state"][0]


def _fake_github(monkeypatch, name="Grace Hopper", email="gh@example.com"):
    GITHUB_EXCHANGES.clear()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            GITHUB_EXCHANGES.append(request)
            return httpx.Response(200, json={"access_token": "gho_x"})
        if request.url.path == "/user/emails":
            return httpx.Response(200, json=[{"email": email, "primary": True, "verified": True}])
        if request.url.path == "/user":
            return httpx.Response(200, json={"name": name})
        return httpx.Response(404)

    real = httpx.AsyncClient

    def client(*args, **kwargs):
        kwargs.setdefault("transport", httpx.MockTransport(handler))
        return real(*args, **kwargs)

    monkeypatch.setattr(auth_api.httpx, "AsyncClient", client)


@pytest.fixture
async def gh_client(settings, monkeypatch):
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import StaticPool

    from fencepost_control.db import Base
    from fencepost_control.services.emailer import ConsoleEmailer

    s = settings.model_copy(update={"github_client_id": "id", "github_client_secret": "sec"})
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=s, engine=engine)
    application.state.emailer = ConsoleEmailer()
    _fake_github(monkeypatch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="http://test"
    ) as c:
        yield c, application
    await engine.dispose()


async def test_github_sign_up_stores_consent_with_source_github(gh_client):
    c, application = gh_client
    start = await c.get(
        "/auth/github",
        params={"next": "/onboarding", "accept_terms": "1", "marketing": "1"},
        follow_redirects=False,
    )
    assert start.status_code == 307 and auth_api.GITHUB_SIGNUP_COOKIE in start.cookies
    done = await c.get("/auth/github/callback", params={"code": "c", "state": _state(start)},
                       follow_redirects=False)
    assert done.status_code == 302
    assert done.headers["location"] == "http://localhost:5173/signup/company?next=%2Fonboarding"
    async with application.state.sessionmaker() as db:
        user = await db.scalar(select(User).where(User.email == "gh@example.com"))
        assert (user.first_name, user.last_name) == ("Grace", "Hopper")
        assert user.marketing_opt_in is True and user.email_verified_at is not None
        rows = (await db.scalars(select(LegalConsent))).all()
        assert {r.source for r in rows} == {"github"} and len(rows) == 2


async def test_github_from_the_login_page_leaves_consent_to_step2(gh_client):
    c, application = gh_client
    start = await c.get("/auth/github", follow_redirects=False)
    await c.get("/auth/github/callback", params={"code": "c", "state": _state(start)},
                follow_redirects=False)
    async with application.state.sessionmaker() as db:
        assert (await db.scalars(select(LegalConsent))).all() == []


async def test_github_callback_needs_the_state_this_browser_started_with(gh_client):
    """Login CSRF: a callback URL with someone else's code must not sign us in."""
    c, application = gh_client
    for params in ({"code": "attacker"}, {"code": "attacker", "state": "guess"}):
        resp = await c.get("/auth/github/callback", params=params, follow_redirects=False)
        assert resp.status_code == 400 and resp.json()["code"] == "github_state"
    start = await c.get("/auth/github", follow_redirects=False)
    wrong = await c.get("/auth/github/callback", params={"code": "c", "state": "x" + _state(start)},
                        follow_redirects=False)
    assert wrong.status_code == 400
    c.cookies.delete(auth_api.GITHUB_STATE_COOKIE)  # another browser: no state cookie
    other = await c.get("/auth/github/callback", params={"code": "c", "state": _state(start)},
                        follow_redirects=False)
    assert other.status_code == 400
    assert GITHUB_EXCHANGES == []  # no code was ever exchanged
    async with application.state.sessionmaker() as db:
        assert (await db.scalars(select(User))).all() == []


async def test_github_round_trip_uses_pkce_and_an_encoded_redirect_uri(gh_client):
    c, _ = gh_client
    start = await c.get("/auth/github", follow_redirects=False)
    query = parse_qs(urlsplit(start.headers["location"]).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == ["http://localhost:8000/auth/github/callback"]
    assert "redirect_uri=http%3A%2F%2Flocalhost%3A8000%2Fauth%2Fgithub%2Fcallback" in (
        start.headers["location"])
    done = await c.get("/auth/github/callback", params={"code": "c", "state": _state(start)},
                       follow_redirects=False)
    assert done.status_code == 302
    sent = parse_qs(GITHUB_EXCHANGES[0].content.decode())
    verifier = sent["code_verifier"][0]
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    assert digest.decode().rstrip("=") == query["code_challenge"][0]
    # The state is single use: the cookie is gone after the round trip.
    again = await c.get("/auth/github/callback", params={"code": "c", "state": _state(start)},
                        follow_redirects=False)
    assert again.status_code == 400


# --- profile + company editing ------------------------------------------------


async def test_profile_edits_and_newsletter_timestamp(client, session_user):
    me = session_user["me"]
    assert me["marketing_opt_in"] is False
    resp = await client.patch(
        "/auth/profile",
        json={"first_name": "Ada", "last_name": "Lovelace", "job_role": "founder",
              "marketing_opt_in": True},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["name"] == "Ada Lovelace" and body["job_role"] == "founder"
    assert body["marketing_opt_in"] is True and body["marketing_opt_in_at"]
    assert (await client.patch("/auth/profile", json={"job_role": "ceo"})).status_code == 422
    assert (await client.patch("/auth/profile", json={"first_name": " "})).status_code == 422


async def test_company_edits_are_validated_like_step2(client, session_user):
    org_id = session_user["org_id"]
    ok = await client.patch(
        f"/api/v1/orgs/{org_id}",
        json={"country": "DE", "vat_id": "de 123456789", "company_size": "51-200",
              "primary_goals": ["clean_analytics"], "website": "https://new.example/"},
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert (body["country"], body["vat_id"], body["website"]) == (
        "DE", "DE123456789", "new.example",
    )
    # A new country re-checks the stored VAT ID.
    moved = await client.patch(f"/api/v1/orgs/{org_id}", json={"country": "FR"})
    assert moved.status_code == 422 and moved.json()["detail"]["field"] == "vat_id"
    cleared = await client.patch(f"/api/v1/orgs/{org_id}", json={"country": "FR", "vat_id": ""})
    assert cleared.status_code == 200 and cleared.json()["vat_id"] is None


async def test_the_org_export_carries_profile_and_consents(client, app, session_user):
    resp = await client.post(
        "/auth/signup", json={**STEP1, "email": "owner@example.com"}
    )  # existing account: plain sign-in link, no new consent rows
    assert resp.status_code == 200
    from fencepost_control.services import dataops

    async with app.state.sessionmaker() as db:
        org = await db.get(Org, session_user["org_id"])
        data = await dataops.export_org(db, {}, org)
    user = data["tables"]["users"][0]
    assert user["first_name"] == "Ada" and user["last_name"] == "Owner"
    assert {c["document"] for c in user["legal_consents"]} == {"terms", "privacy"}
    assert "ip_prefix" in user["legal_consents"][0]
    assert data["tables"]["orgs"][0]["country"] == "AT"


# --- the demo paths are gone ----------------------------------------------------


def test_open_dashboard_is_off_by_default_and_refused_outside_dev():
    assert Settings(_env_file=None).open_dashboard is False
    with pytest.raises(RuntimeError, match="test fixture"):
        create_app(
            Settings(
                _env_file=None,
                environment="production",
                secret_key="prod-secret",
                internal_token="prod-token",
                open_dashboard=True,
            )
        )


def test_no_lab_or_deployment_turns_open_mode_on():
    for path in (
        "sim/docker-compose.yml",
        "sim/Makefile",
        "deploy/coolify/docker-compose.yml",
        "tests/e2e/playwright.config.ts",
        "scripts/dev-split.sh",
    ):
        assert "OPEN_DASHBOARD" not in (REPO / path).read_text(), path


def test_resend_key_without_a_sender_refuses_to_start():
    with pytest.raises(RuntimeError, match="FENCEPOST_EMAIL_FROM"):
        create_app(Settings(_env_file=None, environment="test", resend_api_key="re_x"))


# --- invitees skip the company step but accept the terms ------------------------


async def test_an_invitee_joins_without_step2_and_accepts_the_terms(client, app, session_user):
    import httpx as _httpx

    from tests.conftest import invite_link

    org_id = session_user["org_id"]
    sites = await client.post(
        f"/api/v1/orgs/{org_id}/sites", json={"name": "S", "domains": ["s.example"]}
    )
    q = f"?site={sites.json()['id']}"
    sent = await client.post(f"/api/v1/org/invites{q}", json={"email": "new@example.com"})
    assert sent.status_code in (200, 201), sent.text
    token = invite_link(app)

    async with _httpx.AsyncClient(
        transport=_httpx.ASGITransport(app=app), base_url="http://test"
    ) as joiner:
        await joiner.post(
            "/auth/magic-link", json={"email": "new@example.com", "next": f"/invite/{token}"}
        )
        verified = await joiner.post("/auth/verify", json={"token": _token(app)})
        assert verified.json()["next"] == f"/invite/{token}"  # not the company step
        joiner.headers["X-CSRF-Token"] = verified.json()["csrf_token"]
        refused = await joiner.post(f"/api/v1/invites/{token}/accept")
        assert refused.status_code == 422
        assert refused.json()["detail"]["code"] == "terms_required"
        ok = await joiner.post(f"/api/v1/invites/{token}/accept", json={"accept_terms": True})
        assert ok.status_code == 200, ok.text
        me = (await joiner.get("/auth/me")).json()
        assert me["needs_company"] is False and me["consent_missing"] is False
