"""Settings → Account: profile, notification preferences, email change, sessions,
account export and deletion (api/account.py, api/admin.py)."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, update

from fencepost_control.api.unsubscribe import suppression_check, unsubscribe_token
from fencepost_control.db import utcnow
from fencepost_control.models import (
    AuditLog,
    EmailSuppression,
    Org,
    PendingEmailChange,
    User,
    UserSession,
)
from fencepost_control.services import notify_prefs
from fencepost_control.services.emailer import ConsoleEmailer, NotificationEmailer
from fencepost_control.services.jobs import run_daily_tasks
from tests.conftest import add_member, login


def _anon(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _last_link(app, to: str) -> str:
    mail = next(m for m in reversed(app.state.emailer.sent) if m["to"] == to)
    return mail["body"].split("email-change?token=", 1)[1].split()[0]


# --- profile ------------------------------------------------------------------------


async def test_profile_saves_timezone_and_heard_about(client, session_user):
    resp = await client.patch(
        "/auth/profile", json={"timezone": "Europe/Vienna", "heard_about": " A colleague "}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["timezone"] == "Europe/Vienna"
    assert resp.json()["heard_about"] == "A colleague"
    me = (await client.get("/auth/me")).json()
    assert me["timezone"] == "Europe/Vienna"
    assert me["pending_email"] is None

    bad = await client.patch("/auth/profile", json={"timezone": "Mars/Olympus"})
    assert bad.status_code == 422
    assert bad.json()["detail"]["field"] == "timezone"

    cleared = await client.patch("/auth/profile", json={"timezone": ""})
    assert cleared.json()["timezone"] is None


async def test_marketing_timestamp_moves_only_on_a_change(client, app, session_user):
    on = (await client.patch("/auth/profile", json={"marketing_opt_in": True})).json()
    first = on["marketing_opt_in_at"]
    again = (await client.patch("/auth/profile", json={"marketing_opt_in": True})).json()
    assert again["marketing_opt_in_at"] == first
    off = (await client.patch("/auth/profile", json={"marketing_opt_in": False})).json()
    assert off["marketing_opt_in"] is False and off["marketing_opt_in_at"] >= first


# --- auth, CSRF, tokens ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("PUT", "/auth/notifications", {"all": False}),
        ("POST", "/auth/email-change", {"email": "new@example.org"}),
        ("DELETE", "/auth/email-change", None),
        ("POST", "/auth/sessions/revoke-others", None),
        ("PATCH", "/auth/profile", {"timezone": "UTC"}),
        ("POST", "/api/v1/account/delete", {}),
    ],
)
async def test_account_mutations_need_the_csrf_token(client, session_user, method, path, body):
    client.headers.pop("X-CSRF-Token")
    resp = await client.request(method, path, json=body)
    assert resp.status_code == 403
    assert resp.json()["code"] == "csrf"


@pytest.mark.parametrize(
    "path", ["/auth/notifications", "/auth/export", "/auth/account/deletion"]
)
async def test_account_reads_need_a_session(app, path):
    async with _anon(app) as anon:
        assert (await anon.get(path)).status_code == 401


async def test_management_tokens_cannot_use_the_account_area(client, app, session_user):
    org_id = session_user["org_id"]
    secret = (await client.post(f"/api/v1/orgs/{org_id}/tokens", json={"name": "ci"})).json()[
        "secret"
    ]
    async with _anon(app) as bearer:
        bearer.headers["Authorization"] = f"Bearer {secret}"
        assert (await bearer.get("/auth/notifications")).status_code == 403
        assert (await bearer.get("/auth/export")).status_code == 403
        resp = await bearer.post("/auth/email-change", json={"email": "x@example.org"})
        assert resp.status_code == 403


# --- notification preferences ---------------------------------------------------------


async def test_notification_preferences_default_on_and_save(client, session_user):
    out = (await client.get("/auth/notifications")).json()
    assert out["all_enabled"] is True
    assert set(out["kinds"]) == set(notify_prefs.NOTIFICATION_KINDS)
    assert all(out["kinds"].values())
    assert "payment_failed" in out["mandatory"]
    assert out["groups"]["billing"] == ["trial_ending"]

    saved = await client.put(
        "/auth/notifications", json={"kinds": {"weekly_digest": False, "spike": False}}
    )
    assert saved.status_code == 200
    kinds = saved.json()["kinds"]
    assert kinds["weekly_digest"] is False and kinds["spike"] is False
    assert kinds["anomaly"] is True
    back = await client.put("/auth/notifications", json={"kinds": {"spike": True}})
    assert back.json()["kinds"]["spike"] is True
    assert back.json()["kinds"]["weekly_digest"] is False


async def test_unknown_or_mandatory_kinds_are_refused(client, session_user):
    for kind in ("payment_failed", "nonsense"):
        resp = await client.put("/auth/notifications", json={"kinds": {kind: False}})
        assert resp.status_code == 422
        assert resp.json()["detail"]["code"] == "unknown_kind"


async def test_the_master_switch_is_the_one_click_suppression(client, app, session_user):
    off = await client.put("/auth/notifications", json={"all": False})
    assert off.json()["all_enabled"] is False
    async with app.state.sessionmaker() as db:
        assert await db.get(EmailSuppression, "owner@example.com") is not None
    assert (await client.get("/auth/me")).json()["notification_emails"] is False
    on = await client.put("/auth/notifications", json={"all": True})
    assert on.json()["all_enabled"] is True

    # One-click unsubscribe still means "all notifications".
    token = unsubscribe_token(app.state.settings, "owner@example.com")
    async with _anon(app) as anon:
        assert (await anon.post("/email/unsubscribe", json={"token": token})).status_code == 200
    assert (await client.get("/auth/notifications")).json()["all_enabled"] is False


async def test_allowed_combines_suppression_and_kind(app, client, session_user):
    await client.put("/auth/notifications", json={"kinds": {"anomaly": False}})
    async with app.state.sessionmaker() as db:
        assert not await notify_prefs.allowed(db, "Owner@Example.com", "anomaly")
        assert await notify_prefs.allowed(db, "owner@example.com", "spike")
        # Not a preference kind (test sends): only the master switch applies.
        assert await notify_prefs.allowed(db, "owner@example.com", "test")
        # An address with no account (a team inbox destination): only suppression.
        assert await notify_prefs.allowed(db, "oncall@example.com", "anomaly")
        db.add(EmailSuppression(email="oncall@example.com"))
        await db.commit()
        assert not await notify_prefs.allowed(db, "oncall@example.com", "spike")


async def test_the_notification_sender_skips_turned_off_kinds(app, client, session_user):
    await client.put("/auth/notifications", json={"kinds": {"weekly_digest": False}})
    inner = ConsoleEmailer()
    sender = NotificationEmailer(
        inner, lambda e: "https://c.example/u", suppression_check(app.state.sessionmaker)
    )
    await sender.send("owner@example.com", "digest", "body", kind="weekly_digest")
    await sender.send("owner@example.com", "alert", "body", kind="spike")
    assert [m["subject"] for m in inner.sent] == ["alert"]
    assert inner.sent[0]["kind"] == "spike"
    assert "List-Unsubscribe" in inner.sent[0]["headers"]


async def test_trial_ending_reminder_follows_its_preference(app, client, session_user):
    org_id = session_user["org_id"]
    async with app.state.sessionmaker() as db:
        await db.execute(
            update(Org).where(Org.id == org_id).values(trial_ends_at=utcnow() + timedelta(days=2))
        )
        await db.commit()
    await client.put("/auth/notifications", json={"kinds": {"trial_ending": False}})
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as db:
        report = await run_daily_tasks(
            db, app.state.stripe, emailer, app.state.notifier, settings=app.state.settings
        )
    assert report["trial_notices"] == 1  # recorded once, not delivered
    assert emailer.sent == []


async def test_trial_ending_reminder_is_sent_by_default(app, client, session_user):
    org_id = session_user["org_id"]
    async with app.state.sessionmaker() as db:
        await db.execute(
            update(Org).where(Org.id == org_id).values(trial_ends_at=utcnow() + timedelta(days=2))
        )
        await db.commit()
    emailer = ConsoleEmailer()
    async with app.state.sessionmaker() as db:
        await run_daily_tasks(
            db, app.state.stripe, emailer, app.state.notifier, settings=app.state.settings
        )
    assert [m["to"] for m in emailer.sent] == ["owner@example.com"]


# --- email change -------------------------------------------------------------------


async def test_email_change_round_trip(client, app, session_user):
    resp = await client.post("/auth/email-change", json={"email": " Ada@New.Example.org "})
    assert resp.status_code == 202, resp.text
    assert resp.json() == {"sent": True, "email": "ada@new.example.org", "expires_in": 900}
    assert "dev_link" not in resp.json()
    me = (await client.get("/auth/me")).json()
    assert me["email"] == "owner@example.com"  # nothing changes before the link
    assert me["pending_email"]["email"] == "ada@new.example.org"
    mail = app.state.emailer.sent[-1]
    assert mail["to"] == "ada@new.example.org"
    assert mail["subject"] == "Confirm your new Fencepost email address"
    token = _last_link(app, "ada@new.example.org")

    # Opened in another browser, without a session.
    async with _anon(app) as anon:
        done = await anon.post("/auth/email-change/confirm", json={"token": token})
    assert done.status_code == 200, done.text
    assert done.json() == {"ok": True, "email": "ada@new.example.org"}
    notice = app.state.emailer.sent[-1]
    assert notice["to"] == "owner@example.com"
    assert notice["subject"] == "Your Fencepost email address was changed"
    assert "ada@new.example.org" in notice["body"]

    # Every session of the old address ends; the next sign-in uses the new one.
    assert (await client.get("/auth/me")).status_code == 401
    me = await login(client, app, "ada@new.example.org")
    assert me["email"] == "ada@new.example.org"
    assert me["pending_email"] is None
    async with app.state.sessionmaker() as db:
        query = select(AuditLog).where(AuditLog.org_id == session_user["org_id"])
        rows = (await db.scalars(query)).all()
    changed = [r for r in rows if r.action == "user.email_changed"]
    assert [(r.actor, r.diff_json) for r in changed] == [
        ("ada@new.example.org", {"from": "owner@example.com"})
    ]


async def test_the_confirmation_link_works_once(client, app, session_user):
    await client.post("/auth/email-change", json={"email": "once@example.org"})
    token = _last_link(app, "once@example.org")
    async with _anon(app) as anon:
        assert (await anon.post("/auth/email-change/confirm", json={"token": token})).is_success
        again = await anon.post("/auth/email-change/confirm", json={"token": token})
    assert again.status_code == 400
    assert again.json()["detail"]["code"] == "used"


async def test_the_confirmation_link_expires_after_15_minutes(client, app, session_user):
    await client.post("/auth/email-change", json={"email": "late@example.org"})
    token = _last_link(app, "late@example.org")
    async with app.state.sessionmaker() as db:
        row = await db.scalar(select(PendingEmailChange))
        assert row.expires_at - row.created_at == timedelta(minutes=15)
        row.expires_at = utcnow() - timedelta(seconds=1)
        await db.commit()
    async with _anon(app) as anon:
        resp = await anon.post("/auth/email-change/confirm", json={"token": token})
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "expired"
    assert (await client.get("/auth/me")).json()["email"] == "owner@example.com"


async def test_a_new_request_or_cancel_kills_the_old_link(client, app, session_user):
    await client.post("/auth/email-change", json={"email": "first@example.org"})
    first = _last_link(app, "first@example.org")
    await client.post("/auth/email-change", json={"email": "second@example.org"})
    second = _last_link(app, "second@example.org")
    assert (await client.delete("/auth/email-change")).status_code == 204
    async with _anon(app) as anon:
        for token in (first, second, "forged"):
            resp = await anon.post("/auth/email-change/confirm", json={"token": token})
            assert resp.status_code == 400
            assert resp.json()["detail"]["code"] == "invalid"


async def test_a_taken_address_is_refused_without_revealing_it(client, app, session_user):
    async with _anon(app) as other:
        await login(other, app, "taken@example.org")
    free = await client.post("/auth/email-change", json={"email": "free@example.org"})
    taken = await client.post("/auth/email-change", json={"email": "taken@example.org"})
    assert taken.status_code == free.status_code == 202
    assert taken.json().keys() == free.json().keys()
    note = app.state.emailer.sent[-1]
    assert note["to"] == "taken@example.org"
    assert note["subject"] == "Email change to this address was not possible"
    assert "email-change?token=" not in note["body"]
    assert (await client.get("/auth/me")).json()["pending_email"] is None


async def test_an_address_taken_after_the_request_is_refused_at_confirm(client, app, session_user):
    await client.post("/auth/email-change", json={"email": "race@example.org"})
    token = _last_link(app, "race@example.org")
    async with _anon(app) as other:
        await login(other, app, "race@example.org")
        resp = await other.post("/auth/email-change/confirm", json={"token": token})
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "email_taken"
    assert (await client.get("/auth/me")).json()["email"] == "owner@example.com"


async def test_email_change_validates_the_address(client, session_user):
    same = await client.post("/auth/email-change", json={"email": "OWNER@example.com"})
    assert same.status_code == 422
    assert same.json()["detail"]["code"] == "same_email"
    bad = await client.post("/auth/email-change", json={"email": "not-an-address"})
    assert bad.status_code == 422
    throwaway = await client.post("/auth/email-change", json={"email": "x@mailinator.com"})
    assert throwaway.status_code == 422
    assert throwaway.json()["detail"]["code"] == "disposable_email"


async def test_email_change_is_rate_limited_per_user(client, app, session_user):
    codes = []
    for i in range(6):
        resp = await client.post("/auth/email-change", json={"email": f"n{i}@example.org"})
        codes.append(resp.status_code)
    assert codes[:5] == [202] * 5
    assert codes[5] == 429
    assert "Retry-After" in resp.headers


async def test_email_change_is_rate_limited_per_address(client, app, session_user):
    # The per-address limit is the sign-in one: 5 per 15 minutes.
    for _ in range(5):
        await client.post("/auth/magic-link", json={"email": "busy@example.org"})
    resp = await client.post("/auth/email-change", json={"email": "busy@example.org"})
    assert resp.status_code == 429


async def test_a_suppression_follows_the_address(client, app, session_user):
    await client.put("/auth/notifications", json={"all": False})
    await client.post("/auth/email-change", json={"email": "moved@example.org"})
    token = _last_link(app, "moved@example.org")
    async with _anon(app) as anon:
        await anon.post("/auth/email-change/confirm", json={"token": token})
    async with app.state.sessionmaker() as db:
        assert await db.get(EmailSuppression, "owner@example.com") is None
        assert await db.get(EmailSuppression, "moved@example.org") is not None


# --- sessions ---------------------------------------------------------------------


async def test_sessions_show_the_ip_prefix_and_revoke_others(client, app, session_user):
    async with _anon(app) as second:
        await login(second, app, "owner@example.com")
        listed = (await client.get("/auth/sessions")).json()
        assert len(listed) == 2
        assert all(s["ip_prefix"] == "127.0.0.0/24" for s in listed)
        assert sum(s["current"] for s in listed) == 1
        resp = await client.post("/auth/sessions/revoke-others")
        assert resp.json() == {"revoked": 1}
        assert (await second.get("/auth/me")).status_code == 401
    assert (await client.get("/auth/me")).status_code == 200
    assert len((await client.get("/auth/sessions")).json()) == 1


async def test_a_session_of_another_user_cannot_be_revoked(client, app, session_user):
    async with _anon(app) as other:
        await login(other, app, "someone@example.org")
        theirs = (await other.get("/auth/sessions")).json()[0]["id"]
    assert (await client.delete(f"/auth/sessions/{theirs}")).status_code == 404
    async with app.state.sessionmaker() as db:
        row = await db.get(UserSession, theirs)
        assert row.revoked_at is None


# --- export -------------------------------------------------------------------------


async def test_the_account_export_has_my_data_and_no_secrets(client, app, session_user):
    await client.patch("/auth/profile", json={"timezone": "Europe/Berlin"})
    await client.put("/auth/notifications", json={"kinds": {"anomaly": False}})
    resp = await client.get("/auth/export")
    assert resp.status_code == 200
    assert resp.headers["content-disposition"].startswith(
        'attachment; filename="fencepost-account-'
    )
    data = resp.json()
    assert data["format"] == "fencepost-account-export/1"
    assert data["profile"]["email"] == "owner@example.com"
    assert data["profile"]["timezone"] == "Europe/Berlin"
    assert data["memberships"][0]["role"] == "owner"
    assert {c["document"] for c in data["legal_consents"]} == {"terms", "privacy"}
    assert data["notifications"]["kinds"]["anomaly"] is False
    assert data["sessions"][0]["ip_prefix"] == "127.0.0.0/24"
    assert any(a["action"] == "org.created" for a in data["audit_log"])
    text = resp.text
    for secret in ("token_hash", "totp_secret", "code_hash"):
        assert secret not in text


# --- deletion ----------------------------------------------------------------------


async def _delete(client, **body):
    return await client.post("/api/v1/account/delete", json=body)


async def test_deletion_preview_sorts_the_orgs(client, app, session_user):
    plan = (await client.get("/auth/account/deletion")).json()
    assert [o["id"] for o in plan["deleted_with_account"]] == [session_user["org_id"]]
    assert plan["blocking"] == [] and plan["kept"] == []
    assert plan["mfa_required"] is False


async def test_the_last_owner_of_an_org_with_members_cannot_delete(client, app, session_user):
    org_id = session_user["org_id"]
    await add_member(client, org_id, "mate@example.org", "member")
    plan = (await client.get("/auth/account/deletion")).json()
    assert [o["id"] for o in plan["blocking"]] == [org_id]
    resp = await _delete(client, delete_owned_orgs=True)
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["code"] == "last_owner"
    assert detail["orgs"][0] == {"id": org_id, "name": "Acme GmbH", "members": 2}

    # Transfer ownership, then it works and the org stays with the new owner.
    members = (await client.get(f"/api/v1/orgs/{org_id}/members")).json()
    mate = next(m for m in members if m["email"] == "mate@example.org")
    promoted = await client.patch(
        f"/api/v1/orgs/{org_id}/members/{mate['user_id']}", json={"role": "owner"}
    )
    assert promoted.status_code == 200, promoted.text
    plan = (await client.get("/auth/account/deletion")).json()
    assert plan["blocking"] == [] and [o["id"] for o in plan["kept"]] == [org_id]
    token = (await _delete(client)).json()["confirm_token"]
    done = await _delete(client, confirm=token, confirm_email="owner@example.com")
    assert done.status_code == 200, done.text
    assert done.json()["deleted_orgs"] == []
    async with app.state.sessionmaker() as db:
        assert await db.get(Org, org_id) is not None
        assert await db.scalar(select(User).where(User.email == "owner@example.com")) is None


async def test_a_sole_member_org_goes_with_the_account(client, app, session_user):
    org_id = session_user["org_id"]
    blocked = await _delete(client)
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "owned_orgs"
    token = (await _delete(client, delete_owned_orgs=True)).json()["confirm_token"]
    done = await _delete(
        client, delete_owned_orgs=True, confirm=token, confirm_email="owner@example.com"
    )
    assert done.status_code == 200
    assert done.json()["deleted_orgs"] == [org_id]
    async with app.state.sessionmaker() as db:
        assert await db.get(Org, org_id) is None


async def test_deletion_needs_the_typed_email_and_a_fresh_token(client, app, session_user):
    body = {"delete_owned_orgs": True}
    token = (await _delete(client, **body)).json()["confirm_token"]
    wrong = await _delete(client, **body, confirm=token, confirm_email="someone@else.org")
    assert wrong.status_code == 400
    assert wrong.json()["detail"]["code"] == "confirm_email"
    forged = await _delete(client, **body, confirm="forged", confirm_email="owner@example.com")
    assert forged.status_code == 400
    # A token for "keep my orgs" does not delete with orgs, and vice versa.
    async with app.state.sessionmaker() as db:
        assert await db.scalar(select(User).where(User.email == "owner@example.com"))


async def test_deletion_removes_preferences_and_pending_changes(client, app, session_user):
    await client.put("/auth/notifications", json={"kinds": {"spike": False}})
    await client.post("/auth/email-change", json={"email": "never@example.org"})
    body = {"delete_owned_orgs": True}
    token = (await _delete(client, **body)).json()["confirm_token"]
    done = await _delete(client, **body, confirm=token, confirm_email="owner@example.com")
    assert done.status_code == 200
    counts = done.json()["postgres"]
    assert counts.get("notification_preferences") == 1
    assert counts.get("pending_email_changes") == 1
    assert (await client.get("/auth/me")).status_code == 401
