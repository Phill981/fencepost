"""Admin panel: access (admin + fresh TOTP), KPIs on known fixtures, user/org actions, audit."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from fencepost_control.admin import kpis
from fencepost_control.db import utcnow
from fencepost_control.models import (
    AdminAudit,
    ApiKey,
    AuditLog,
    FakeStripeObject,
    Membership,
    Org,
    Site,
    UsageHourly,
    User,
    UserSession,
)
from fencepost_control.services import mfa
from tests.conftest import login

ADMIN = "boss@example.com"


@pytest.fixture
def settings(settings):
    return settings.model_copy(update={"admin_emails": ADMIN, "broadcast_worker": False})


def other_client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def enrol_totp(client) -> str:
    """Enrol + activate TOTP on the signed-in session (which counts as verified)."""
    secret = (await client.post("/auth/mfa/enroll")).json()["secret"]
    code = mfa.code_at(secret, mfa.current_step())
    resp = await client.post("/auth/mfa/activate", json={"code": code})
    assert resp.status_code == 200, resp.text
    return secret


@pytest.fixture
async def admin(client, app):
    me = await login(client, app, ADMIN)
    secret = await enrol_totp(client)
    return {"me": me, "secret": secret}


async def test_anonymous_and_non_admins_are_refused(client, app):
    assert (await client.get("/admin/v1/kpis/overview")).status_code == 401
    await login(client, app, "someone@example.com")
    resp = await client.get("/admin/v1/kpis/overview")
    assert resp.status_code == 403
    assert resp.json()["detail"]["code"] == "not_admin"
    assert (await client.get("/admin/v1/session")).status_code == 403


async def test_admin_without_totp_is_told_to_enrol(client, app):
    await login(client, app, ADMIN)
    status = (await client.get("/admin/v1/session")).json()
    assert status["mfa_enrolled"] is False and status["mfa_fresh"] is False
    resp = await client.get("/admin/v1/kpis/overview")
    assert resp.status_code == 403
    assert resp.json()["detail"]["code"] == "mfa_not_enrolled"


async def test_admin_with_totp_gets_in(client, admin):
    status = (await client.get("/admin/v1/session")).json()
    assert status["mfa_enrolled"] and status["mfa_fresh"] and status["expires_at"]
    for path in ("overview", "funnel", "revenue", "usage", "system"):
        resp = await client.get(f"/admin/v1/kpis/{path}")
        assert resp.status_code == 200, (path, resp.text)


async def test_admin_session_expires_after_8h_and_step_up_renews_it(client, app, admin):
    async with app.state.sessionmaker() as db:
        for sess in (await db.scalars(select(UserSession))).all():
            sess.mfa_verified_at = utcnow() - timedelta(hours=8, minutes=1)
        await db.commit()
    resp = await client.get("/admin/v1/users")
    assert resp.status_code == 403 and resp.json()["detail"]["code"] == "mfa_required"
    code = mfa.code_at(admin["secret"], mfa.current_step() + 1)
    resp = await client.post("/admin/v1/session/step-up", json={"code": code})
    assert resp.status_code == 200, resp.text
    assert (await client.get("/admin/v1/users")).status_code == 200


async def test_a_session_signed_in_without_totp_needs_the_step_up(client, app):
    """TOTP enabled but this session predates it (stamp cleared): no admin access."""
    await login(client, app, ADMIN)
    await enrol_totp(client)
    async with app.state.sessionmaker() as db:
        for sess in (await db.scalars(select(UserSession))).all():
            sess.mfa_verified_at = None
        await db.commit()
    resp = await client.get("/admin/v1/orgs")
    assert resp.json()["detail"]["code"] == "mfa_required"


async def test_totp_sign_in_stamps_the_session(client, app, admin):
    await client.post("/auth/logout")
    async with other_client(app) as c:
        resp = await c.post("/admin/auth/magic-link", json={"email": ADMIN})
        link = resp.json()["dev_link"]
        assert link.startswith("http://localhost:5173/admin/login/verify?token=")
        token = link.split("token=", 1)[1]
        verified = await c.post("/auth/verify", json={"token": token})
        assert verified.json()["mfa_required"] is True
        code = mfa.code_at(admin["secret"], mfa.current_step() + 1)
        done = await c.post("/auth/mfa/verify", json={"code": code})
        assert done.status_code == 200, done.text
        assert done.json()["next"] == "/admin"
        c.headers["X-CSRF-Token"] = done.json()["csrf_token"]
        assert (await c.get("/admin/v1/kpis/overview")).status_code == 200


async def test_admin_link_is_only_sent_to_admins(client, app):
    sent = len(app.state.emailer.sent)
    resp = await client.post("/admin/auth/magic-link", json={"email": "nobody@example.com"})
    assert resp.status_code == 200 and resp.json() == {"sent": True}
    assert len(app.state.emailer.sent) == sent


async def test_admin_url_is_a_cors_and_csrf_origin(settings):
    s = settings.model_copy(update={"admin_url": "https://admin.fencepost.dev"})
    assert "https://admin.fencepost.dev" in s.cors_allowed_origins
    assert "https://admin.fencepost.dev" in s.trusted_origins
    assert s.admin_origin == "https://admin.fencepost.dev"


async def test_with_an_admin_host_the_admin_api_refuses_other_origins(client, app, admin):
    """The product and the website are credentialed origins too; the admin API
    answers the admin host only (reads included)."""
    app.state.settings.admin_url = "https://admin.fencepost.dev"
    app.state.settings.dashboard_url = "https://app.fencepost.dev"
    for origin in ("https://app.fencepost.dev", "https://fencepost.dev", "https://evil.example"):
        resp = await client.get("/admin/v1/kpis/overview", headers={"Origin": origin})
        assert resp.status_code == 403, origin
        assert resp.json()["detail"]["code"] == "admin_origin"
        link = await client.post("/admin/auth/magic-link", json={"email": ADMIN},
                                 headers={"Origin": origin})
        assert link.status_code == 403
    cross = await client.get("/admin/v1/session", headers={"Sec-Fetch-Site": "same-site"})
    assert cross.status_code == 403
    ok = await client.get("/admin/v1/kpis/overview",
                          headers={"Origin": "https://admin.fencepost.dev"})
    assert ok.status_code == 200, ok.text
    # Not a browser (curl, the test client): no Origin, no Sec-Fetch-Site.
    assert (await client.get("/admin/v1/kpis/overview")).status_code == 200


async def test_without_an_admin_host_the_panel_on_the_product_origin_works(client, admin):
    resp = await client.get("/admin/v1/kpis/overview", headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 200


# --- KPIs on known fixtures ------------------------------------------------------------


async def _fixture_world(app):
    """3 users, 3 orgs: a paying starter, a growth trial, a cancelled growth."""
    now = utcnow()
    async with app.state.sessionmaker() as db:
        u1 = User(email="a@k.test", created_at=now - timedelta(days=20))
        u2 = User(email="b@k.test", created_at=now - timedelta(days=3))
        u3 = User(email="c@k.test", created_at=now - timedelta(days=1))
        db.add_all([u1, u2, u3])
        await db.flush()
        paying = Org(
            name="Paying", plan="starter", stripe_customer_id="cus_1",
            stripe_subscription_id="sub_1", subscription_status="active",
            created_at=now - timedelta(days=20),
        )
        trial = Org(
            name="Trial", plan="growth", trial_ends_at=now + timedelta(days=5),
            created_at=now - timedelta(days=3),
        )
        gone = Org(
            name="Gone", plan="growth", stripe_subscription_id="sub_2",
            subscription_status="active", cancel_at_period_end=True,
            created_at=now - timedelta(days=1),
        )
        db.add_all([paying, trial, gone])
        await db.flush()
        db.add_all([
            Membership(user_id=u1.id, org_id=paying.id, role="owner"),
            Membership(user_id=u2.id, org_id=trial.id, role="owner"),
            Membership(user_id=u3.id, org_id=gone.id, role="owner"),
        ])
        s1 = Site(org_id=paying.id, name="one", domains=["one.test"],
                  created_at=u1.created_at + timedelta(hours=2))
        s2 = Site(org_id=trial.id, name="two", domains=["two.test"],
                  created_at=u2.created_at + timedelta(hours=10))
        db.add_all([s1, s2])
        await db.flush()
        db.add_all([
            ApiKey(site_id=s1.id, prefix="p1", hash="h1", created_at=s1.created_at
                   + timedelta(hours=1), last_seen_at=now),
            ApiKey(site_id=s2.id, prefix="p2", hash="h2", created_at=s2.created_at
                   + timedelta(hours=1)),
        ])
        db.add_all([
            AuditLog(org_id=paying.id, actor="a@k.test", action="org.created", target=paying.id,
                     diff_json={"trial": True}),
            AuditLog(org_id=trial.id, actor="b@k.test", action="org.created", target=trial.id,
                     diff_json={"trial": True}),
            AuditLog(org_id=paying.id, actor="stripe", action="billing.plan_activated",
                     target=paying.id, at=u1.created_at + timedelta(hours=48)),
        ])
        hour = now.replace(minute=0, second=0, microsecond=0)
        db.add_all([
            UsageHourly(site_id=s1.id, hour=hour, decisions=450_000),
            UsageHourly(site_id=s2.id, hour=hour, decisions=1_000),
        ])
        db.add_all([
            UserSession(user_id=u1.id, token_hash="t1", expires_at=now + timedelta(days=1),
                        last_seen_at=now - timedelta(days=2)),
            UserSession(user_id=u2.id, token_hash="t2", expires_at=now + timedelta(days=1),
                        last_seen_at=now - timedelta(days=12)),
        ])
        db.add_all([
            FakeStripeObject(id="in_1", object="invoice", customer="cus_1",
                             data={"id": "in_1", "status": "paid", "total": 2900,
                                   "attempt_count": 1, "lines": {"data": [
                                       {"description": "Starter plan", "amount": 2900}]}}),
            FakeStripeObject(id="in_2", object="invoice", customer="cus_1",
                             data={"id": "in_2", "status": "open", "total": 3500,
                                   "attempt_count": 2, "lines": {"data": [
                                       {"description": "Starter plan", "amount": 2900},
                                       {"description": "Requests over the included 500,000",
                                        "amount": 600}]}}),
        ])
        await db.commit()
    return now


async def test_kpis_on_known_fixtures(app):
    now = await _fixture_world(app)
    async with app.state.sessionmaker() as db:
        ov = await kpis.overview(db, now)
        assert (ov["users"], ov["orgs"]) == (3, 3)
        assert ov["new_users_7d"] == 2 and ov["new_users_30d"] == 3
        assert (ov["active_7d"], ov["active_30d"]) == (1, 2)
        assert sum(d["users"] for d in ov["daily"]) == 3
        assert {r["key"]: r["count"] for r in ov["by_plan"]["rows"]} == {"growth": 2, "starter": 1}

        fn = await kpis.funnel(db, now)
        steps = {s["step"]: s for s in fn["total"]["steps"]}
        assert steps["signed_up"]["count"] == 3
        assert steps["first_site"]["count"] == 2
        assert steps["first_key"]["count"] == 2 and steps["first_key"]["conversion_pct"] == 100.0
        assert steps["first_event"]["count"] == 1 and steps["first_event"]["conversion_pct"] == 50.0
        assert steps["paid"]["count"] == 2  # sub_1 activated, sub_2 has a subscription
        assert fn["total"]["median_hours"]["signed_up__first_site"] == 6.0  # (2 h + 10 h) / 2
        assert fn["total"]["median_hours"]["first_site__first_key"] == 1.0
        assert fn["total"]["median_hours"]["signed_up__paid"] == 48.0

        rev = await kpis.revenue(db, now, test_mode=True)
        assert rev["mrr_cents"] == 2900 + 14900 and rev["arr_cents"] == 12 * 17800
        by_plan = {p["plan"]: p for p in rev["by_plan"]}
        assert by_plan["starter"]["subscriptions"] == 1 and by_plan["growth"]["mrr_cents"] == 14900
        assert rev["cancel_at_period_end"] == 1
        assert rev["trials"] == {"running": 1, "started": 2, "converted": 1, "expired": 0}
        assert rev["invoices"]["by_status"] == {
            "paid": {"count": 1, "amount_cents": 2900},
            "failed": {"count": 1, "amount_cents": 3500},
        }
        assert rev["invoices"]["overage_cents"] == 600
        assert rev["pay_per_crawl"]["available"] is False  # no ClickHouse configured
        live = await kpis.revenue(db, now, test_mode=False)
        assert live["invoices"]["available"] is False

        use = await kpis.usage(db, now, {})
        assert use["decisions_30d"] == 451_000
        assert {r["plan"]: r["decisions"] for r in use["by_plan"]} == {
            "starter": 450_000, "growth": 1_000,
        }
        assert use["top_sites"][0]["site"] == "one"
        assert [r["org"] for r in use["near_limit"]] == ["Paying"]  # 90 % of 500k
        assert use["near_limit"][0]["pct"] == 90.0
        assert use["crawl_ledger"]["available"] is False


async def test_registration_columns_render_as_not_collected(app):
    now = await _fixture_world(app)
    async with app.state.sessionmaker() as db:
        ov = await kpis.overview(db, now)
    for key in ("by_country", "by_company_size", "by_goal", "by_role", "by_heard_about"):
        if not hasattr(Org, "country"):
            assert ov[key]["available"] is False, key


async def test_crawl_ledger_totals_and_commission():
    def handler(request: httpx.Request) -> httpx.Response:
        sql = request.content.decode()
        assert "crawl_ledger" in sql
        return httpx.Response(200, json={"data": [
            {"outcome": "charged", "requests": 100, "micros": 200_000},
            {"outcome": "would_charge", "requests": 50, "micros": 100_000},
            {"outcome": "payment_required", "requests": 10, "micros": 20_000},
        ]})

    from fencepost_control.services.clickhouse import ClickHouse

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    out = await kpis.crawl_ledger_totals({"eu": ClickHouse("http://ch:8123", client=client)},
                                         utcnow())
    assert out["billable_micros"] == 300_000
    assert out["commission_pct"] == 15 and out["commission_micros"] == 45_000
    assert out["requests"]["charged"] == 100


async def test_system_reports_only_what_it_can_measure(client, admin):
    sysinfo = (await client.get("/admin/v1/kpis/system")).json()
    assert sysinfo["control"]["ok"] is True
    assert sysinfo["decide"]["available"] is False
    assert sysinfo["pipeline"]["available"] is False


# --- users & orgs ----------------------------------------------------------------------


async def _member(app, email="victim@example.com"):
    c = other_client(app)
    me = await login(c, app, email)
    return c, me


async def test_suspend_user_revokes_sessions_and_blocks_sign_in(client, app, admin):
    c, me = await _member(app)
    resp = await client.post(f"/admin/v1/users/{me['id']}/suspend", json={"note": "abuse"})
    assert resp.status_code == 200 and resp.json()["sessions_revoked"] >= 1
    assert (await c.get("/auth/me")).status_code == 401
    link = await c.post("/auth/magic-link", json={"email": "victim@example.com"})
    token = app.state.emailer.sent[-1]["body"].split("token=", 1)[1].split()[0]
    assert link.status_code == 200
    redeemed = await c.post("/auth/verify", json={"token": token})
    assert redeemed.status_code == 400 and redeemed.json()["detail"]["code"] == "suspended"

    assert (await client.post(f"/admin/v1/users/{me['id']}/unsuspend")).status_code == 200
    async with app.state.sessionmaker() as db:
        rows = (await db.scalars(select(AdminAudit).order_by(AdminAudit.at))).all()
    suspend = next(r for r in rows if r.action == "user.suspend")
    assert suspend.actor_email == ADMIN and suspend.note == "abuse"
    assert suspend.before_json == {"suspended_at": None}
    assert suspend.after_json["suspended_at"]
    assert any(r.action == "user.unsuspend" for r in rows)
    await c.aclose()


async def test_admin_cannot_suspend_or_delete_itself(client, admin):
    me = admin["me"]["id"]
    assert (await client.post(f"/admin/v1/users/{me}/suspend")).status_code == 409
    assert (await client.post(f"/admin/v1/users/{me}/delete", json={})).status_code == 409


async def test_suspend_org_blocks_its_api_and_suspends_sites(client, app, admin):
    c, me = await _member(app)
    org_id = me["orgs"][0]["id"]
    site = await c.post(f"/api/v1/orgs/{org_id}/sites", json={"name": "s", "domains": ["s.test"]})
    assert site.status_code == 201
    assert (await client.post(f"/admin/v1/orgs/{org_id}/suspend")).status_code == 200
    assert (await c.get(f"/api/v1/orgs/{org_id}/sites")).status_code == 403
    async with app.state.sessionmaker() as db:
        assert (await db.get(Site, site.json()["id"])).status == "suspended"
    assert (await client.post(f"/admin/v1/orgs/{org_id}/unsuspend")).json()["sites_active"]
    assert (await c.get(f"/api/v1/orgs/{org_id}/sites")).status_code == 200
    await c.aclose()


async def test_plan_override_and_trial_extension_are_audited(client, app, admin):
    c, me = await _member(app)
    org_id = me["orgs"][0]["id"]
    resp = await client.post(f"/admin/v1/orgs/{org_id}/plan", json={"plan": "agency",
                                                                      "note": "partner"})
    assert resp.json() == {"plan": "agency", "stripe_changed": False, "subscription": None}
    assert (await client.post(f"/admin/v1/orgs/{org_id}/plan", json={"plan": "x"})).status_code \
        == 422
    trial = await client.post(f"/admin/v1/orgs/{org_id}/trial", json={"days": 7})
    assert trial.status_code == 200
    detail = (await client.get(f"/admin/v1/orgs/{org_id}")).json()
    assert detail["plan"] == "agency" and detail["plan_override_at"]
    actions = [a["action"] for a in detail["audit"]]
    assert "org.plan_override" in actions and "org.extend_trial" in actions
    override = next(a for a in detail["audit"] if a["action"] == "org.plan_override")
    assert override["before"] == {"plan": "growth"}
    assert override["after"] == {"plan": "agency", "stripe": "not changed"}
    await c.aclose()


async def test_delete_user_is_two_step(client, app, admin):
    c, me = await _member(app)
    preview = (await client.post(f"/admin/v1/users/{me['id']}/delete", json={})).json()
    assert preview["confirm_required"] and preview["sole_owner_of"]
    bad = await client.post(f"/admin/v1/users/{me['id']}/delete", json={"confirm": "nope"})
    assert bad.status_code == 409
    refused = await client.post(
        f"/admin/v1/users/{me['id']}/delete", json={"confirm": preview["confirm_token"]}
    )
    assert refused.status_code == 409  # sole owner, delete_owned_orgs not set
    done = await client.post(
        f"/admin/v1/users/{me['id']}/delete",
        json={"confirm": preview["confirm_token"], "delete_owned_orgs": True},
    )
    assert done.status_code == 200, done.text
    async with app.state.sessionmaker() as db:
        assert await db.get(User, me["id"]) is None
        q = select(AdminAudit).where(AdminAudit.action == "user.delete")
        rows = (await db.scalars(q)).all()
        assert rows and rows[0].before_json["email"] == "victim@example.com"
    await c.aclose()


async def test_lists_details_and_revoke_sessions(client, app, admin):
    c, me = await _member(app)
    users = (await client.get("/admin/v1/users")).json()["rows"]
    row = next(u for u in users if u["id"] == me["id"])
    assert row["orgs"][0]["role"] == "owner" and row["last_seen_at"]
    detail = (await client.get(f"/admin/v1/users/{me['id']}")).json()
    assert detail["sessions"] and detail["sessions"][0]["live"]
    assert detail["pending_reaccept"] == []
    orgs = (await client.get("/admin/v1/orgs")).json()["rows"]
    assert any(o["owner"] == "victim@example.com" for o in orgs)
    resp = await client.post(f"/admin/v1/users/{me['id']}/revoke-sessions")
    assert resp.json()["revoked"] >= 1
    assert (await c.get("/auth/me")).status_code == 401
    sent = len(app.state.emailer.sent)
    assert (await client.post(f"/admin/v1/users/{me['id']}/resend-link")).status_code == 200
    assert len(app.state.emailer.sent) == sent + 1
    await c.aclose()


async def test_toggle_admin_never_removes_the_last_admin(client, app, admin):
    c, me = await _member(app)
    assert (await client.post(f"/admin/v1/users/{me['id']}/admin", json={"is_admin": True})).json()
    resp = await client.post(f"/admin/v1/users/{me['id']}/admin", json={"is_admin": False})
    assert resp.status_code == 200
    resp = await client.post(f"/admin/v1/users/{admin['me']['id']}/admin", json={"is_admin": False})
    assert resp.status_code == 409
    await c.aclose()



async def test_admin_links_are_limited_per_address(client, app, admin):
    from fencepost_control.services.ratelimit import RateLimiter

    app.state.rate_limiter = RateLimiter("")
    app.state.settings.rate_limit_login_per_email = 2
    async with other_client(app) as c:
        for _ in range(2):
            resp = await c.post("/admin/auth/magic-link", json={"email": ADMIN})
            assert resp.status_code == 200
        assert (await c.post("/admin/auth/magic-link", json={"email": ADMIN})).status_code == 429
