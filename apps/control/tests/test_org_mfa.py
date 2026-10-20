"""Org-wide "require two-factor" (services/org_mfa.py, PUT /api/v1/org/mfa-requirement).

The enforcement is server-side: after the grace period a member without TOTP
is refused (403 ``org_mfa_required``) on the dashboard API, the session API
and the site list, while /auth/me and /auth/mfa/* stay open so they can enrol.
"""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from fencepost_control.models import AuditLog, Org
from fencepost_control.services import mfa
from tests.test_dashboard_settings import add_member, user_client


@pytest.fixture
async def team(app, client, session_user, site):
    """Owner (client) + an admin and a member without two-factor."""
    org_id = session_user["org_id"]
    await add_member(client, org_id, "admin@example.com", "admin")
    await add_member(client, org_id, "member@example.com", "member")
    async with user_client(app, "admin@example.com") as admin, user_client(
        app, "member@example.com"
    ) as member:
        yield {"org_id": org_id, "q": f"?site={site['id']}", "owner": client,
               "admin": admin, "member": member}


async def _enable_totp(c: httpx.AsyncClient) -> None:
    secret = (await c.post("/auth/mfa/enroll")).json()["secret"]
    code = mfa.code_at(secret, mfa.current_step())
    resp = await c.post("/auth/mfa/activate", json={"code": code})
    assert resp.status_code == 200, resp.text


async def _require(c, q: str, required: bool = True, grace: int = 0) -> httpx.Response:
    return await c.put(
        f"/api/v1/org/mfa-requirement{q}", json={"required": required, "graceDays": grace}
    )


async def _actions(app, org_id: str) -> list[str]:
    async with app.state.sessionmaker() as db:
        rows = await db.scalars(
            select(AuditLog.action).where(AuditLog.org_id == org_id).order_by(AuditLog.id)
        )
        return list(rows)


async def _blocked(c, team) -> list[int]:
    """Status codes of a cross-section of org-scoped calls."""
    q = team["q"]
    return [
        (await c.get(f"/api/v1/stats/overview{q}&range=24h")).status_code,
        (await c.get(f"/api/v1/org/members{q}")).status_code,
        (await c.get("/api/v1/sites")).status_code,  # no ?site=: the caller's orgs
        (await c.get(f"/api/v1/orgs/{team['org_id']}/sites")).status_code,  # session API
        (await c.get("/api/v1/portfolio")).status_code,
    ]


async def test_only_an_owner_with_totp_can_require_it(team):
    owner, admin = team["owner"], team["admin"]
    resp = await _require(admin, team["q"])
    assert resp.status_code == 403
    resp = await _require(owner, team["q"])
    assert resp.status_code == 409 and resp.json()["code"] == "org_mfa_self_first"
    await _enable_totp(owner)
    resp = await _require(owner, team["q"], grace=3)
    assert resp.status_code == 422  # only 0, 7 or 14 days
    resp = await _require(owner, team["q"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mfaRequired"] is True and body["mfaGraceDays"] == 0
    assert body["mfaDeadline"] == body["mfaRequiredAt"]


async def test_members_without_totp_are_limited_to_enrolment(app, team):
    owner, member = team["owner"], team["member"]
    await _enable_totp(owner)
    before = len(app.state.emailer.sent)
    assert (await _require(owner, team["q"])).status_code == 200

    # The admin and the member (no TOTP) were told; the owner was not.
    mails = app.state.emailer.sent[before:]
    assert sorted(m["to"] for m in mails) == ["admin@example.com", "member@example.com"]
    assert all("requires two-factor authentication" in m["subject"] for m in mails)
    assert "/settings#two-factor" in mails[0]["body"]
    assert "Set it up by" not in mails[0]["body"]  # no grace period
    actions = await _actions(app, team["org_id"])
    assert "org.mfa_required" in actions and "org.mfa_required_notified" in actions

    # Server-enforced on every kind of org-scoped call.
    statuses = await _blocked(member, team)
    assert statuses == [403] * len(statuses), statuses
    refusal = await member.get(f"/api/v1/org/members{team['q']}")
    assert refusal.json()["code"] == "org_mfa_required"
    # The owner (with TOTP) is unaffected.
    assert (await owner.get(f"/api/v1/org/members{team['q']}")).status_code == 200

    # Enrolment and the session stay open.
    me = (await member.get("/auth/me")).json()
    assert me["mfa_restricted"] is True and me["mfa_enabled"] is False
    assert me["orgs"][0]["mfa_required"] is True and me["orgs"][0]["mfa_restricted"] is True
    assert (await member.get("/auth/mfa")).status_code == 200
    await _enable_totp(member)
    me = (await member.get("/auth/me")).json()
    assert me["mfa_restricted"] is False and me["mfa_deadline"] is None
    statuses = await _blocked(member, team)
    assert 403 not in statuses, statuses  # the portfolio is plan-gated (402) on a trial

    # The members list shows who has two-factor.
    listed = (await owner.get(f"/api/v1/org/members{team['q']}")).json()
    flags = {m["email"]: m["mfaEnabled"] for m in listed}
    assert flags == {
        "owner@example.com": True,
        "admin@example.com": False,
        "member@example.com": True,
    }


async def test_grace_period_then_lockout(app, team):
    owner, member = team["owner"], team["member"]
    await _enable_totp(owner)
    resp = await _require(owner, team["q"], grace=7)
    assert resp.json()["mfaGraceDays"] == 7
    mail = app.state.emailer.sent[-1]["body"]
    assert "Set it up by" in mail

    me = (await member.get("/auth/me")).json()
    assert me["mfa_restricted"] is False and me["mfa_deadline"] == resp.json()["mfaDeadline"]
    assert (await member.get(f"/api/v1/org/members{team['q']}")).status_code == 200

    # Eight days later the grace period is over.
    async with app.state.sessionmaker() as db:
        org = await db.get(Org, team["org_id"])
        org.mfa_required_at -= timedelta(days=8)
        await db.commit()
    assert (await member.get(f"/api/v1/org/members{team['q']}")).status_code == 403
    assert (await member.get("/auth/me")).json()["mfa_restricted"] is True

    # Turning it off lifts the restriction and is audited.
    off = await _require(owner, team["q"], required=False)
    assert off.json()["mfaRequired"] is False and off.json()["mfaDeadline"] is None
    assert (await member.get(f"/api/v1/org/members{team['q']}")).status_code == 200
    assert "org.mfa_not_required" in await _actions(app, team["org_id"])


async def test_management_tokens_are_not_affected(app, team):
    owner = team["owner"]
    created = await owner.post(f"/api/v1/org/tokens{team['q']}", json={"label": "ci"})
    secret = created.json()["secret"]
    await _enable_totp(owner)
    assert (await _require(owner, team["q"])).status_code == 200
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers={"Authorization": f"Bearer {secret}"}
    ) as api:
        assert (await api.get(f"/api/v1/org/members{team['q']}")).status_code == 200
        assert (await api.get(f"/api/v1/orgs/{team['org_id']}/sites")).status_code == 200
        # A token is not a signed-in owner: it cannot change the requirement.
        assert (await _require(api, team["q"], required=False)).status_code == 403


async def test_owner_who_turns_totp_off_is_limited_too(app, team):
    owner = team["owner"]
    secret = (await owner.post("/auth/mfa/enroll")).json()["secret"]
    step = mfa.current_step()
    await owner.post("/auth/mfa/activate", json={"code": mfa.code_at(secret, step)})
    assert (await _require(owner, team["q"])).status_code == 200
    resp = await owner.post("/auth/mfa/disable", json={"code": mfa.code_at(secret, step + 1)})
    assert resp.status_code == 204
    assert (await owner.get(f"/api/v1/org/members{team['q']}")).status_code == 403
    assert (await owner.get("/auth/me")).json()["mfa_restricted"] is True
