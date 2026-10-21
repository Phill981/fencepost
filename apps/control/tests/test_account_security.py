"""Account hardening: email change re-authentication, second-factor brute force and
replay, export scope, suspended orgs, stored session data and its retention."""

import asyncio
from datetime import timedelta

import httpx
from sqlalchemy import select

from fencepost_control.db import utcnow
from fencepost_control.models import AuditLog, Org, User, UserSession
from fencepost_control.services import mfa, sessions
from fencepost_control.services.jobs import run_daily_tasks
from tests.conftest import add_member, login


def _anon(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def _enable_mfa(client) -> str:
    secret = (await client.post("/auth/mfa/enroll")).json()["secret"]
    resp = await client.post(
        "/auth/mfa/activate", json={"code": mfa.code_at(secret, mfa.current_step())}
    )
    assert resp.status_code == 200, resp.text
    return secret


async def _age_sessions(app, email: str, minutes: int) -> None:
    async with app.state.sessionmaker() as db:
        user = await db.scalar(select(User).where(User.email == email))
        for row in (await db.scalars(
                select(UserSession).where(UserSession.user_id == user.id))).all():
            row.created_at = utcnow() - timedelta(minutes=minutes)
        await db.commit()


def _change_link(app, to: str) -> str:
    mail = next(m for m in reversed(app.state.emailer.sent) if m["to"] == to)
    return mail["body"].split("email-change?token=", 1)[1].split()[0]


# --- 9: email change ----------------------------------------------------------------


async def test_email_change_needs_a_recent_sign_in_without_two_factor(client, app, session_user):
    await _age_sessions(app, "owner@example.com", 60)
    resp = await client.post("/auth/email-change", json={"email": "moved@example.org"})
    assert resp.status_code == 403
    assert resp.json()["detail"]["code"] == "reauth_required"
    assert not [m for m in app.state.emailer.sent if m["to"] == "moved@example.org"]

    await login(client, app, "owner@example.com")  # a link to the current address
    resp = await client.post("/auth/email-change", json={"email": "moved@example.org"})
    assert resp.status_code == 202, resp.text


async def test_email_change_with_two_factor_needs_a_code(client, app, session_user):
    secret = await _enable_mfa(client)
    path = "/auth/email-change"
    no_code = await client.post(path, json={"email": "moved@example.org"})
    assert no_code.status_code == 403 and no_code.json()["detail"]["code"] == "reauth_mfa"
    wrong = await client.post(path, json={"email": "moved@example.org", "code": "000000"})
    assert wrong.status_code == 400
    code = mfa.code_at(secret, mfa.current_step() + 1)
    ok = await client.post(path, json={"email": "moved@example.org", "code": code})
    assert ok.status_code == 202, ok.text
    replay = await client.post(path, json={"email": "moved2@example.org", "code": code})
    assert replay.status_code == 400  # the code's step is used up


async def test_confirming_an_email_change_ends_every_other_session(client, app, session_user):
    async with _anon(app) as laptop:
        await login(laptop, app, "owner@example.com")
        assert (await laptop.get("/auth/me")).status_code == 200
        resp = await client.post("/auth/email-change", json={"email": "moved@example.org"})
        assert resp.status_code == 202, resp.text
        token = _change_link(app, "moved@example.org")
        async with _anon(app) as inbox:
            done = await inbox.post("/auth/email-change/confirm", json={"token": token})
            assert done.status_code == 200, done.text
        assert (await laptop.get("/auth/me")).status_code == 401
    assert (await client.get("/auth/me")).status_code == 401


async def test_the_confirming_browser_keeps_its_own_session(client, app, session_user):
    resp = await client.post("/auth/email-change", json={"email": "moved@example.org"})
    assert resp.status_code == 202
    token = _change_link(app, "moved@example.org")
    done = await client.post("/auth/email-change/confirm", json={"token": token})
    assert done.status_code == 200, done.text
    assert (await client.get("/auth/me")).json()["email"] == "moved@example.org"


# --- 10: second factor --------------------------------------------------------------


async def _mfa_challenge(app, c: httpx.AsyncClient, email: str) -> None:
    await c.post("/auth/magic-link", json={"email": email})
    token = app.state.emailer.sent[-1]["body"].split("token=", 1)[1].split()[0]
    resp = await c.post("/auth/verify", json={"token": token})
    assert resp.json()["mfa_required"] is True


async def test_wrong_codes_lock_code_sign_in_for_the_day_and_tell_the_user(
    client, app, session_user
):
    secret = await _enable_mfa(client)
    clock = [1_800_000_000.0]
    app.state.rate_limiter._clock = lambda: clock[0]
    async with _anon(app) as c:
        await _mfa_challenge(app, c, "owner@example.com")
        for i in range(10):
            clock[0] += 6 * 60  # past the 5-per-5-minutes window every time
            resp = await c.post("/auth/mfa/verify", json={"code": "000000"})
            assert resp.status_code == 400, (i, resp.text)
        notices = [m for m in app.state.emailer.sent
                   if m["subject"] == "Two-factor sign-in paused for your Fencepost account"]
        assert [m["to"] for m in notices] == ["owner@example.com"]
        clock[0] += 6 * 60
        good = mfa.code_at(secret, mfa.current_step())
        locked = await c.post("/auth/mfa/verify", json={"code": good})
        assert locked.status_code == 429 and "Retry-After" in locked.headers
    async with app.state.sessionmaker() as db:
        rows = (await db.scalars(select(AuditLog).where(AuditLog.action == "user.mfa_locked")))
        assert len(rows.all()) == 1


async def test_the_same_code_cannot_pass_twice_even_concurrently(client, app, session_user):
    secret = await _enable_mfa(client)
    code = mfa.code_at(secret, mfa.current_step() + 1)
    async with _anon(app) as a, _anon(app) as b:
        await _mfa_challenge(app, a, "owner@example.com")
        await _mfa_challenge(app, b, "owner@example.com")
        results = await asyncio.gather(
            a.post("/auth/mfa/verify", json={"code": code}),
            b.post("/auth/mfa/verify", json={"code": code}),
        )
    assert sorted(r.status_code for r in results) == [200, 400]


async def test_claiming_a_step_is_a_conditional_update(app, client, session_user):
    """Two requests that both read the old totp_last_step: only one claims the step."""
    from fencepost_control.api.mfa import check_second_factor

    secret = await _enable_mfa(client)
    code = mfa.code_at(secret, mfa.current_step() + 1)
    settings = app.state.settings
    async with app.state.sessionmaker() as s1, app.state.sessionmaker() as s2:
        u1 = await s1.scalar(select(User).where(User.email == "owner@example.com"))
        u2 = await s2.scalar(select(User).where(User.email == "owner@example.com"))
        assert await check_second_factor(s1, settings, u1, code) is True
        await s1.commit()
        assert await check_second_factor(s2, settings, u2, code) is False  # stale read


# --- 11: export ---------------------------------------------------------------------


async def test_export_has_only_audit_rows_of_the_users_own_orgs(client, app, session_user):
    async with app.state.sessionmaker() as db:
        stranger = Org(name="Before your time")
        db.add(stranger)
        await db.flush()
        # The address belonged to someone else in an org this user never joined.
        db.add(AuditLog(org_id=stranger.id, actor="owner@example.com", action="site.deleted",
                        target="secret-site", diff_json={}))
        db.add(AuditLog(org_id=session_user["org_id"], actor="owner@example.com",
                        action="site.created", target="mine", diff_json={}))
        await db.commit()
    data = (await client.get("/auth/export")).json()
    targets = {row["target"] for row in data["audit_log"]}
    assert "mine" in targets and "secret-site" not in targets


# --- 12: suspended orgs -------------------------------------------------------------


async def test_suspended_orgs_are_not_listed(client, app, session_user, site):
    async with _anon(app) as boss:
        boss_me = await login(boss, app, "boss@example.com")
        boss_org = boss_me["orgs"][0]["id"]
        made = await boss.post(f"/api/v1/orgs/{boss_org}/sites",
                               json={"name": "Boss site", "domains": ["boss.example"]})
        assert made.status_code == 201
        await add_member(boss, boss_org, "owner@example.com", "member")
    async with app.state.sessionmaker() as db:
        (await db.get(Org, boss_org)).suspended_at = utcnow()
        await db.commit()
    names = {s["name"] for s in (await client.get("/api/v1/sites")).json()}
    assert "Boss site" not in names and "Test Site" in names
    portfolio = (await client.get("/api/v1/portfolio")).json()
    assert "Boss site" not in str(portfolio)


async def test_only_suspended_orgs_is_a_clear_refusal(client, app, session_user):
    async with app.state.sessionmaker() as db:
        (await db.get(Org, session_user["org_id"])).suspended_at = utcnow()
        await db.commit()
    resp = await client.get("/api/v1/sites")
    assert resp.status_code == 403 and resp.json()["code"] == "org_suspended"


# --- G: stored session data and retention ------------------------------------------


async def test_sessions_store_a_device_label_not_the_user_agent(app):
    ua = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 FingerprintableExtension/9")
    async with _anon(app) as c:
        c.headers["User-Agent"] = ua
        await login(c, app, "device@example.com")
        rows = (await c.get("/auth/sessions")).json()
    assert rows[0]["device"] == {"browser": "Chrome", "os": "macOS"}
    assert rows[0]["user_agent"] == "Chrome · macOS"
    async with app.state.sessionmaker() as db:
        stored = (await db.scalars(select(UserSession.user_agent))).all()
    assert stored == ["Chrome|macOS"]


async def test_the_daily_job_purges_ended_sessions_and_old_audit_rows(app, session_user):
    now = utcnow()
    async with app.state.sessionmaker() as db:
        user = await db.scalar(select(User).where(User.email == "owner@example.com"))
        db.add_all([
            UserSession(user_id=user.id, token_hash="x" * 64, expires_at=now - timedelta(days=31)),
            UserSession(user_id=user.id, token_hash="y" * 64, expires_at=now + timedelta(days=1),
                        revoked_at=now - timedelta(days=40)),
            UserSession(user_id=user.id, token_hash="z" * 64, expires_at=now - timedelta(days=2)),
            AuditLog(org_id=session_user["org_id"], actor="x", action="old", target="t",
                     diff_json={}, at=now - timedelta(days=800)),
        ])
        await db.commit()
        report = await run_daily_tasks(
            db, app.state.stripe, app.state.emailer, app.state.notifier, now=now,
            settings=app.state.settings,
        )
        assert report["sessions_purged"] == 2 and report["audit_rows_purged"] == 1
    async with app.state.sessionmaker() as db:
        left = {r.token_hash[0] for r in (await db.scalars(select(UserSession))).all()}
    assert "x" not in left and "y" not in left and "z" in left
    assert sessions.RETENTION == timedelta(days=30)
