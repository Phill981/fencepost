"""CSRF, server-side sessions, cookie flags, rate limits, token expiry, TOTP MFA."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import update

from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.main import create_app
from fencepost_control.models import MgmtToken, UserSession
from fencepost_control.services import mfa
from fencepost_control.services.ratelimit import RateLimited, RateLimiter
from tests.conftest import login


def _anon(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


# --- CSRF -------------------------------------------------------------------


async def test_session_mutation_without_csrf_token_is_refused(client, session_user):
    org_id = session_user["org_id"]
    token = client.headers.pop("X-CSRF-Token")
    resp = await client.post(f"/api/v1/orgs/{org_id}/sites", json={"name": "x", "domains": []})
    assert resp.status_code == 403
    assert resp.json()["code"] == "csrf"
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/sites",
        json={"name": "x", "domains": []},
        headers={"X-CSRF-Token": "0" * 64},
    )
    assert resp.status_code == 403
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/sites",
        json={"name": "x", "domains": []},
        headers={"X-CSRF-Token": token},
    )
    assert resp.status_code == 201, resp.text


async def test_reads_need_no_csrf_token(client, session_user):
    client.headers.pop("X-CSRF-Token")
    assert (await client.get("/auth/me")).status_code == 200


async def test_untrusted_origin_is_refused_even_with_token(client, session_user):
    org_id = session_user["org_id"]
    body = {"name": "x", "domains": []}
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/sites", json=body, headers={"Origin": "https://evil.example"}
    )
    assert resp.status_code == 403
    assert "Cross-origin" in resp.json()["detail"]
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/sites", json=body, headers={"Sec-Fetch-Site": "cross-site"}
    )
    assert resp.status_code == 403
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/sites", json=body, headers={"Origin": "http://localhost:5173"}
    )
    assert resp.status_code == 201, resp.text


async def test_csrf_endpoint_returns_the_cookie_token(client, app, session_user):
    token = (await client.get("/auth/csrf")).json()["token"]
    assert token == client.headers["X-CSRF-Token"]
    async with _anon(app) as anon:
        assert (await anon.get("/auth/csrf")).json() == {"token": None}


async def test_bearer_and_signed_endpoints_are_exempt(client, app, session_user):
    org_id = session_user["org_id"]
    secret = (await client.post(f"/api/v1/orgs/{org_id}/tokens", json={"name": "ci"})).json()[
        "secret"
    ]
    client.headers.pop("X-CSRF-Token")
    # The cookie is still on the client; Bearer requests ignore it and need no token.
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/sites",
        json={"name": "via-token", "domains": []},
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert resp.status_code == 201, resp.text
    # Stripe webhook keeps working with a session cookie present (own signature).
    resp = await client.post("/webhooks/stripe", content=b'{"type": "ping", "data": {}}')
    assert resp.status_code != 403


async def test_requests_without_session_cookie_are_not_csrf_checked(app):
    async with _anon(app) as anon:
        resp = await anon.post("/auth/magic-link", json={"email": "a@example.com"})
        assert resp.status_code == 200


async def test_settings_writes_need_the_token(client, session_user, site):
    token = client.headers.pop("X-CSRF-Token")
    q = f"?site={site['id']}"
    for method, path in (
        ("POST", "/api/v1/invites/whatever/accept"),
        ("DELETE", f"/api/v1/org/sites/{site['id']}{q}"),
        ("POST", f"/api/v1/org/tokens{q}"),
    ):
        resp = await client.request(method, path, json={})
        assert resp.status_code == 403 and resp.json()["code"] == "csrf", path
    client.headers["X-CSRF-Token"] = token


async def test_new_routes_are_covered_automatically(app, client, session_user):
    @app.post("/api/v1/brand-new-endpoint")
    async def _new():
        return {"ok": True}

    client.headers.pop("X-CSRF-Token")
    assert (await client.post("/api/v1/brand-new-endpoint")).status_code == 403


# --- cookies ----------------------------------------------------------------


async def test_dev_cookie_flags(client, app):
    await client.post("/auth/magic-link", json={"email": "c@example.com"})
    token = app.state.emailer.sent[-1]["body"].split("token=", 1)[1].split()[0]
    resp = await client.get("/auth/callback", params={"token": token}, follow_redirects=False)
    cookies = resp.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("fp_session="))
    csrf = next(c for c in cookies if c.startswith("fp_csrf="))
    assert "HttpOnly" in session and "SameSite=lax" in session and "Path=/" in session
    assert "HttpOnly" not in csrf
    assert "Secure" not in session  # plain http in dev


def test_production_cookie_names_use_host_prefix():
    s = Settings(_env_file=None, environment="production")
    assert s.secure_cookies
    assert s.session_cookie_name == "__Host-fp_session"
    assert s.csrf_cookie_name == "__Host-fp_csrf"
    assert Settings(_env_file=None).session_cookie_name == "fp_session"


async def test_production_cookies_are_secure_host_cookies():
    app = create_app(
        settings=Settings(
            _env_file=None,
            environment="production",
            secret_key="prod-secret",
            internal_token="prod-internal",
            database_url="sqlite+aiosqlite://",
            auto_create_db=False,
        )
    )
    from fastapi import Response

    from fencepost_control.api.auth import _set_session_cookie

    response = Response()
    _set_session_cookie(response, app.state.settings, "sid-1")
    cookies = response.headers.getlist("set-cookie")
    assert all(c.startswith("__Host-") for c in cookies)
    assert all("Secure" in c and "Path=/" in c and "Domain" not in c for c in cookies)


# --- sessions ---------------------------------------------------------------


async def test_logout_invalidates_a_copied_cookie(client, app, session_user):
    copied = dict(client.cookies)
    csrf = client.headers["X-CSRF-Token"]
    assert (await client.post("/auth/logout")).status_code == 204
    async with _anon(app) as thief:
        thief.cookies.update(copied)
        thief.headers["X-CSRF-Token"] = csrf
        assert (await thief.get("/auth/me")).status_code == 401


async def test_logout_everywhere(app):
    async with _anon(app) as a, _anon(app) as b:
        await login(a, app, "multi@example.com")
        await login(b, app, "multi@example.com")
        sessions = (await a.get("/auth/sessions")).json()
        assert len(sessions) == 2
        assert sum(s["current"] for s in sessions) == 1
        resp = await b.post("/auth/logout-all")
        assert resp.status_code == 204
        assert resp.headers["X-Revoked-Sessions"] == "2"
        assert (await a.get("/auth/me")).status_code == 401
        assert (await b.get("/auth/me")).status_code == 401


async def test_revoke_one_other_session(app):
    async with _anon(app) as a, _anon(app) as b:
        await login(a, app, "two@example.com")
        await login(b, app, "two@example.com")
        other = next(s for s in (await a.get("/auth/sessions")).json() if not s["current"])
        assert (await a.delete(f"/auth/sessions/{other['id']}")).status_code == 204
        assert (await b.get("/auth/me")).status_code == 401
        assert (await a.get("/auth/me")).status_code == 200
        assert (await a.delete(f"/auth/sessions/{other['id']}")).status_code == 404


async def test_expired_session_is_refused(client, app, session_user):
    async with app.state.sessionmaker() as db:
        await db.execute(update(UserSession).values(expires_at=utcnow() - timedelta(seconds=1)))
        await db.commit()
    assert (await client.get("/auth/me")).status_code == 401


async def test_legacy_user_id_cookie_is_refused(app, session_user):
    from fencepost_control.services.security import sign_session

    legacy = sign_session(app.state.settings.secret_key, {"user_id": session_user["me"]["id"]})
    async with _anon(app) as c:
        c.cookies.set("fp_session", legacy)
        assert (await c.get("/auth/me")).status_code == 401


# --- rate limits ------------------------------------------------------------


async def test_memory_limiter_window():
    limiter = RateLimiter()
    now = [1000.0]
    limiter._clock = lambda: now[0]
    for _ in range(3):
        await limiter.check("t", "k", 3, 60)
    with pytest.raises(RateLimited) as err:
        await limiter.check("t", "k", 3, 60)
    assert 1 <= err.value.retry_after <= 60
    await limiter.check("t", "other", 3, 60)  # keys are independent
    now[0] += 60
    await limiter.check("t", "k", 3, 60)  # a new window


async def test_redis_errors_fall_back_to_memory():
    class Broken:
        async def incr(self, *a):
            raise ConnectionError("down")

    limiter = RateLimiter()
    limiter.redis = Broken()
    await limiter.check("t", "k", 1, 60)
    with pytest.raises(RateLimited):
        await limiter.check("t", "k", 1, 60)


async def test_redis_counters_are_used_when_configured():
    calls = []

    class FakeRedis:
        async def incr(self, key, window_s, now):
            calls.append(key)
            return len(calls)

    limiter = RateLimiter()
    limiter.redis = FakeRedis()
    await limiter.check("t", "k", 1, 60)
    with pytest.raises(RateLimited):
        await limiter.check("t", "k", 1, 60)
    assert len(calls) == 2 and calls[0].startswith("fp:rl:t:k:")


async def test_magic_link_rate_limited_per_email(app):
    async with _anon(app) as c:
        limit = app.state.settings.rate_limit_login_per_email
        for _ in range(limit):
            assert (await c.post("/auth/magic-link", json={"email": "x@example.com"})).is_success
        resp = await c.post("/auth/magic-link", json={"email": "X@example.com"})
        assert resp.status_code == 429
        assert int(resp.headers["Retry-After"]) > 0
        # Another address from the same IP still works.
        assert (await c.post("/auth/magic-link", json={"email": "y@example.com"})).is_success


async def test_login_rate_limited_per_ip(app):
    app.state.settings.rate_limit_login_per_ip = 3
    async with _anon(app) as c:
        for i in range(3):
            await c.post("/auth/magic-link", json={"email": f"u{i}@example.com"})
        resp = await c.get("/auth/callback", params={"token": "bogus"})
        assert resp.status_code == 429
        assert "Retry-After" in resp.headers


async def test_management_api_rate_limited_per_token(client, app, session_user):
    org_id = session_user["org_id"]
    secret = (await client.post(f"/api/v1/orgs/{org_id}/tokens", json={"name": "rl"})).json()[
        "secret"
    ]
    app.state.settings.rate_limit_api_per_minute = 2
    async with _anon(app) as c:
        c.headers["Authorization"] = f"Bearer {secret}"
        assert (await c.get("/api/v1/orgs")).status_code == 200
        assert (await c.get("/api/v1/orgs")).status_code == 200
        resp = await c.get("/api/v1/orgs")
        assert resp.status_code == 429
        assert "Retry-After" in resp.headers


async def test_session_api_rate_limited_per_session(client, app, session_user):
    from fencepost_control.services.ratelimit import RateLimiter

    app.state.rate_limiter = RateLimiter("", enabled=True)  # forget the sign-in's calls
    app.state.settings.rate_limit_api_per_minute = 1
    assert (await client.get("/api/v1/orgs")).status_code == 200
    assert (await client.get("/api/v1/orgs")).status_code == 429


# --- management token expiry -----------------------------------------------


async def test_new_tokens_default_to_90_days(client, session_user):
    org_id = session_user["org_id"]
    created = (await client.post(f"/api/v1/orgs/{org_id}/tokens", json={"name": "d"})).json()
    assert created["expires_at"] is not None
    listed = (await client.get(f"/api/v1/orgs/{org_id}/tokens")).json()
    exp = listed[0]["expires_at"]
    assert exp[:10] == (utcnow() + timedelta(days=90)).date().isoformat()


async def test_token_expiry_options(client, session_user):
    org_id = session_user["org_id"]
    url = f"/api/v1/orgs/{org_id}/tokens"
    never = (await client.post(url, json={"name": "n", "expires_at": "never"})).json()
    assert never["expires_at"] is None
    days = (await client.post(url, json={"name": "d7", "expires_in_days": 7})).json()
    assert days["expires_at"][:10] == (utcnow() + timedelta(days=7)).date().isoformat()
    past = await client.post(url, json={"name": "p", "expires_at": "2020-01-01T00:00:00Z"})
    assert past.status_code == 422
    both = await client.post(url, json={"name": "b", "expires_at": "never", "expires_in_days": 1})
    assert both.status_code == 422


async def test_expired_token_is_refused(client, app, session_user):
    org_id = session_user["org_id"]
    secret = (await client.post(f"/api/v1/orgs/{org_id}/tokens", json={"name": "e"})).json()[
        "secret"
    ]
    async with _anon(app) as c:
        c.headers["Authorization"] = f"Bearer {secret}"
        assert (await c.get("/api/v1/orgs")).status_code == 200
        async with app.state.sessionmaker() as db:
            await db.execute(
                update(MgmtToken).values(expires_at=utcnow() - timedelta(minutes=1))
            )
            await db.commit()
        resp = await c.get("/api/v1/orgs")
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Management token expired"


# --- MFA --------------------------------------------------------------------


def test_totp_rfc6238_vector():
    # RFC 6238 appendix B, SHA1 secret "12345678901234567890", T=59 → 94287082 (8 digits).
    import base64

    secret = base64.b32encode(b"12345678901234567890").decode()
    assert mfa.code_at(secret, 59 // 30) == "287082"
    assert mfa.verify_code(secret, "287082", now=59) == 1
    assert mfa.verify_code(secret, "287082", last_step=1, now=59) is None  # replay
    assert mfa.verify_code(secret, "28708", now=59) is None


def test_secret_encryption_round_trip():
    stored = mfa.encrypt_secret("k1", "JBSWY3DPEHPK3PXP")
    assert "JBSWY3DPEHPK3PXP" not in stored
    assert mfa.decrypt_secret("k1", stored) == "JBSWY3DPEHPK3PXP"
    assert mfa.decrypt_secret("other-key", stored) is None


async def _enable_mfa(client) -> tuple[str, list[str]]:
    enroll = (await client.post("/auth/mfa/enroll")).json()
    assert enroll["otpauth_uri"].startswith("otpauth://totp/Fencepost%3A")
    assert enroll["qr_svg"].startswith("data:image/svg+xml")
    secret = enroll["secret"]
    code = mfa.code_at(secret, mfa.current_step())
    resp = await client.post("/auth/mfa/activate", json={"code": code})
    assert resp.status_code == 200, resp.text
    return secret, resp.json()["recovery_codes"]


async def test_mfa_enroll_activate_and_login(client, app, session_user):
    assert (await client.post("/auth/mfa/activate", json={"code": "123456"})).status_code == 409
    secret, codes = await _enable_mfa(client)
    assert len(codes) == 10
    status = (await client.get("/auth/mfa")).json()
    assert status == {"enabled": True, "pending": False, "recovery_codes_remaining": 10}
    assert (await client.get("/auth/me")).json()["mfa_enabled"] is True

    async with _anon(app) as c:
        await c.post("/auth/magic-link", json={"email": "owner@example.com"})
        token = app.state.emailer.sent[-1]["body"].split("token=", 1)[1].split()[0]
        resp = await c.get("/auth/callback", params={"token": token}, follow_redirects=False)
        assert resp.status_code == 302
        assert "/login/verify?mfa=1&next=" in resp.headers["location"]
        assert "fp_session" not in resp.cookies  # no session before the second factor
        assert (await c.get("/auth/me")).status_code == 401
        assert (await c.post("/auth/mfa/verify", json={"code": "000000"})).status_code == 400
        code = mfa.code_at(secret, mfa.current_step() + 1)  # drift of one step is accepted
        resp = await c.post("/auth/mfa/verify", json={"code": code})
        assert resp.status_code == 200, resp.text
        assert (await c.get("/auth/me")).status_code == 200


async def test_mfa_recovery_code_is_single_use(client, app, session_user):
    _, codes = await _enable_mfa(client)

    async def second_step(code: str) -> int:
        async with _anon(app) as c:
            await c.post("/auth/magic-link", json={"email": "owner@example.com"})
            token = app.state.emailer.sent[-1]["body"].split("token=", 1)[1].split()[0]
            await c.get("/auth/callback", params={"token": token}, follow_redirects=False)
            return (await c.post("/auth/mfa/verify", json={"code": code})).status_code

    assert await second_step(codes[0].upper()) == 200
    assert await second_step(codes[0]) == 400
    assert (await client.get("/auth/mfa")).json()["recovery_codes_remaining"] == 9


async def test_mfa_verify_needs_a_challenge(app):
    async with _anon(app) as c:
        assert (await c.post("/auth/mfa/verify", json={"code": "123456"})).status_code == 401


async def test_mfa_attempts_are_rate_limited(client, app, session_user):
    await _enable_mfa(client)  # activation is attempt 1 of 5
    for _ in range(4):
        resp = await client.post("/auth/mfa/disable", json={"code": "000000"})
        assert resp.status_code == 400
    assert (await client.post("/auth/mfa/disable", json={"code": "000000"})).status_code == 429


async def test_mfa_disable_and_audit(client, app, session_user):
    secret, _ = await _enable_mfa(client)
    code = mfa.code_at(secret, mfa.current_step() + 1)
    assert (await client.post("/auth/mfa/disable", json={"code": code})).status_code == 204
    assert (await client.get("/auth/mfa")).json()["enabled"] is False
    audit = (await client.get(f"/api/v1/orgs/{session_user['org_id']}/audit")).json()
    actions = [a["action"] for a in audit]
    assert "user.mfa_enabled" in actions and "user.mfa_disabled" in actions


async def test_mfa_is_refused_for_tokens(client, app, session_user):
    org_id = session_user["org_id"]
    secret = (await client.post(f"/api/v1/orgs/{org_id}/tokens", json={"name": "m"})).json()[
        "secret"
    ]
    async with _anon(app) as c:
        resp = await c.post("/auth/mfa/enroll", headers={"Authorization": f"Bearer {secret}"})
        assert resp.status_code == 403


async def test_mfa_gates_link_verify(client, app, session_user):
    secret, _ = await _enable_mfa(client)
    async with _anon(app) as c:
        await c.post("/auth/magic-link", json={"email": "owner@example.com", "next": "/bots"})
        token = app.state.emailer.sent[-1]["body"].split("token=", 1)[1].split()[0]
        resp = await c.post("/auth/verify", json={"token": token})
        assert resp.status_code == 200
        assert resp.json()["mfa_required"] is True
        assert "csrf_token" not in resp.json()
        assert (await c.get("/auth/me")).status_code == 401
        code = mfa.code_at(secret, mfa.current_step() + 1)
        done = (await c.post("/auth/mfa/verify", json={"code": code})).json()
        assert done["next"] == "/bots" and done["csrf_token"]
        me = (await c.get("/auth/me")).json()
        assert me["csrf_token"] == done["csrf_token"]


async def test_sign_in_steps_refuse_foreign_origins(app):
    async with _anon(app) as c:
        resp = await c.post(
            "/auth/magic-link",
            json={"email": "a@example.com"},
            headers={"Origin": "https://evil.example"},
        )
        assert resp.status_code == 403
        resp = await c.post(
            "/auth/verify", json={"token": "x"}, headers={"Sec-Fetch-Site": "cross-site"}
        )
        assert resp.status_code == 403


async def test_signup_rate_limited_per_email(app):
    body = {"email": "s@example.com", "first_name": "S", "last_name": "T", "accept_terms": True}
    async with _anon(app) as c:
        for _ in range(app.state.settings.rate_limit_login_per_email):
            assert (await c.post("/auth/signup", json=body)).status_code == 200
        assert (await c.post("/auth/signup", json=body)).status_code == 429
