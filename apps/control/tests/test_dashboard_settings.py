"""Dashboard Settings API (api/dashboard_org.py) and the team rules (services/team.py).

Covers: /org/me, invites (console email only, resend, revoke, accept-invite
for a signed-in user with the invited address), role changes and removals with
last-owner protection — through the dashboard API and the session API — mgmt
tokens with optional expiry (secret shown once), org rename, site rename /
typed-confirm delete with cascade, and the paged audit log.
"""

from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select

from fencepost_control.db import utcnow
from fencepost_control.models import (
    AlertDestination,
    AlertEvent,
    AlertRule,
    ApiKey,
    Membership,
    OrgInvite,
    Policy,
    Site,
)
from tests.conftest import login


@asynccontextmanager
async def user_client(app, email: str):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        me = await login(c, app, email)
        c.me = me  # type: ignore[attr-defined]
        yield c


def invite_link(app) -> str:
    body = app.state.emailer.sent[-1]["body"]
    line = next(ln for ln in body.splitlines() if "/invite/" in ln)
    return line.strip().rsplit("/invite/", 1)[1]


async def add_member(client, org_id: str, email: str, role: str) -> None:
    resp = await client.post(f"/api/v1/orgs/{org_id}/members", json={"email": email, "role": role})
    assert resp.status_code == 201, resp.text


@pytest.fixture
async def team(app, client, session_user, site):
    """Owner (client) + an admin and a member of the owner's org, each with a client."""
    org_id = session_user["org_id"]
    await add_member(client, org_id, "admin@example.com", "admin")
    await add_member(client, org_id, "member@example.com", "member")
    q = f"?site={site['id']}"
    async with user_client(app, "admin@example.com") as admin, user_client(
        app, "member@example.com"
    ) as member:
        yield {"org_id": org_id, "site": site, "q": q, "owner": client, "admin": admin,
               "member": member, "owner_id": session_user["me"]["id"],
               "admin_id": admin.me["id"], "member_id": member.me["id"]}


# --------------------------------------------------------------------------
# Me + members
# --------------------------------------------------------------------------

async def test_me_reports_the_role_in_the_selected_sites_org(team):
    me = (await team["owner"].get(f"/api/v1/org/me{team['q']}")).json()
    assert me["role"] == "owner" and me["open"] is False and me["orgId"] == team["org_id"]
    assert (await team["admin"].get(f"/api/v1/org/me{team['q']}")).json()["role"] == "admin"
    assert (await team["member"].get(f"/api/v1/org/me{team['q']}")).json()["role"] == "member"


async def test_members_list_marks_you_and_orders_by_role(team):
    rows = (await team["member"].get(f"/api/v1/org/members{team['q']}")).json()
    assert [r["role"] for r in rows] == ["owner", "admin", "member"]
    assert [r["you"] for r in rows] == [False, False, True]


async def test_unauthenticated_settings_calls_are_rejected(client, team):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=client._transport.app), base_url="http://test"
    ) as anon:
        assert (await anon.get(f"/api/v1/org/members{team['q']}")).status_code == 401
        assert (await anon.post(f"/api/v1/org/invites{team['q']}",
                                json={"email": "x@example.com"})).status_code == 401


# --------------------------------------------------------------------------
# Invites
# --------------------------------------------------------------------------

async def test_invite_goes_to_the_console_emailer_and_is_listed(app, team):
    resp = await team["owner"].post(
        f"/api/v1/org/invites{team['q']}", json={"email": "New@Example.com", "role": "admin"}
    )
    assert resp.status_code == 201, resp.text
    invite = resp.json()
    assert invite["email"] == "new@example.com" and invite["status"] == "pending"
    mail = app.state.emailer.sent[-1]
    assert mail["to"] == "new@example.com" and "invited" in mail["subject"]
    assert "http://localhost:5173/invite/fpi_" in mail["body"]
    assert "owner@example.com invited new@example.com" in mail["body"]

    listed = (await team["owner"].get(f"/api/v1/org/invites{team['q']}")).json()
    assert [i["email"] for i in listed] == ["new@example.com"]
    assert "token" not in listed[0] and "tokenHash" not in listed[0]

    again = await team["owner"].post(f"/api/v1/org/invites{team['q']}",
                                     json={"email": "new@example.com"})
    assert again.status_code == 409 and "pending invite" in again.json()["detail"]
    member = await team["owner"].post(f"/api/v1/org/invites{team['q']}",
                                      json={"email": "admin@example.com"})
    assert member.status_code == 409 and "already a member" in member.json()["detail"]
    bad = await team["owner"].post(f"/api/v1/org/invites{team['q']}",
                                   json={"email": "not-an-email"})
    assert bad.status_code == 422


async def test_member_cannot_invite_and_admin_cannot_invite_an_owner(team):
    denied = await team["member"].post(f"/api/v1/org/invites{team['q']}",
                                       json={"email": "x@example.com"})
    assert denied.status_code == 403 and "admins and owners" in denied.json()["detail"]
    assert (await team["member"].get(f"/api/v1/org/invites{team['q']}")).status_code == 403

    owner_invite = await team["admin"].post(
        f"/api/v1/org/invites{team['q']}", json={"email": "boss@example.com", "role": "owner"}
    )
    assert owner_invite.status_code == 403 and "owners" in owner_invite.json()["detail"]
    ok = await team["admin"].post(
        f"/api/v1/org/invites{team['q']}", json={"email": "peer@example.com", "role": "admin"}
    )
    assert ok.status_code == 201


async def test_resend_rotates_the_link_and_revoke_kills_it(app, team):
    created = (await team["owner"].post(f"/api/v1/org/invites{team['q']}",
                                        json={"email": "late@example.com"})).json()
    first = invite_link(app)
    resent = await team["owner"].post(f"/api/v1/org/invites/{created['id']}/resend{team['q']}")
    assert resent.status_code == 200
    second = invite_link(app)
    assert first != second
    assert (await team["owner"].get(f"/api/v1/invites/{first}")).status_code == 404
    preview = (await team["owner"].get(f"/api/v1/invites/{second}")).json()
    assert preview["status"] == "pending" and preview["email"] == "late@example.com"

    gone = await team["owner"].delete(f"/api/v1/org/invites/{created['id']}{team['q']}")
    assert gone.status_code == 204
    assert (await team["owner"].get(f"/api/v1/org/invites{team['q']}")).json() == []
    assert (await team["owner"].get(f"/api/v1/invites/{second}")).json()["status"] == "revoked"
    resend_revoked = await team["owner"].post(
        f"/api/v1/org/invites/{created['id']}/resend{team['q']}"
    )
    assert resend_revoked.status_code == 409


async def test_accept_invite_needs_the_invited_signed_in_user(app, team):
    await team["owner"].post(f"/api/v1/org/invites{team['q']}",
                             json={"email": "joiner@example.com", "role": "admin"})
    token = invite_link(app)
    preview = (await team["owner"].get(f"/api/v1/invites/{token}")).json()
    assert preview["role"] == "admin" and preview["orgName"]

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as anon:
        assert (await anon.post(f"/api/v1/invites/{token}/accept")).status_code == 401

    wrong = await team["member"].post(f"/api/v1/invites/{token}/accept")
    assert wrong.status_code == 403 and "joiner@example.com" in wrong.json()["detail"]

    async with user_client(app, "joiner@example.com") as joiner:
        accepted = await joiner.post(f"/api/v1/invites/{token}/accept")
        assert accepted.status_code == 200, accepted.text
        assert accepted.json() == {
            "orgId": team["org_id"], "orgName": preview["orgName"], "role": "admin"
        }
        again = await joiner.post(f"/api/v1/invites/{token}/accept")  # idempotent for them
        assert again.status_code == 200
        me = (await joiner.get(f"/api/v1/org/me{team['q']}")).json()
        assert me["role"] == "admin"
    assert (await team["owner"].get(f"/api/v1/invites/{token}")).json()["status"] == "accepted"
    assert (await team["owner"].get(f"/api/v1/org/invites{team['q']}")).json() == []


async def test_expired_invite_cannot_be_accepted(app, team):
    created = (await team["owner"].post(f"/api/v1/org/invites{team['q']}",
                                        json={"email": "slow@example.com"})).json()
    token = invite_link(app)
    async with app.state.sessionmaker() as s:
        invite = await s.get(OrgInvite, created["id"])
        invite.expires_at = invite.expires_at - timedelta(days=8)
        await s.commit()
    async with user_client(app, "slow@example.com") as slow:
        resp = await slow.post(f"/api/v1/invites/{token}/accept")
    assert resp.status_code == 410 and "expired" in resp.json()["detail"]


# --------------------------------------------------------------------------
# Roles + removal (last-owner protection)
# --------------------------------------------------------------------------

async def test_owner_changes_roles_admin_cannot_touch_owners(team):
    q = team["q"]
    promoted = await team["owner"].patch(f"/api/v1/org/members/{team['member_id']}{q}",
                                         json={"role": "admin"})
    assert promoted.status_code == 200 and promoted.json()["role"] == "admin"
    back = await team["admin"].patch(f"/api/v1/org/members/{team['member_id']}{q}",
                                     json={"role": "member"})
    assert back.status_code == 200  # admins manage member <-> admin

    to_owner = await team["admin"].patch(f"/api/v1/org/members/{team['member_id']}{q}",
                                         json={"role": "owner"})
    assert to_owner.status_code == 403
    demote_owner = await team["admin"].patch(f"/api/v1/org/members/{team['owner_id']}{q}",
                                             json={"role": "admin"})
    assert demote_owner.status_code == 403
    by_member = await team["member"].patch(f"/api/v1/org/members/{team['admin_id']}{q}",
                                           json={"role": "member"})
    assert by_member.status_code == 403
    bogus = await team["owner"].patch(f"/api/v1/org/members/{team['admin_id']}{q}",
                                      json={"role": "viewer"})
    assert bogus.status_code == 422


async def test_last_owner_can_be_neither_demoted_nor_removed(team):
    q = team["q"]
    demote_self = await team["owner"].patch(f"/api/v1/org/members/{team['owner_id']}{q}",
                                            json={"role": "admin"})
    assert demote_self.status_code == 409 and "only owner" in demote_self.json()["detail"]
    remove_self = await team["owner"].delete(f"/api/v1/org/members/{team['owner_id']}{q}")
    assert remove_self.status_code == 409

    # With a second owner the first may step down.
    await team["owner"].patch(f"/api/v1/org/members/{team['admin_id']}{q}", json={"role": "owner"})
    stepped = await team["owner"].patch(f"/api/v1/org/members/{team['owner_id']}{q}",
                                        json={"role": "admin"})
    assert stepped.status_code == 200
    # ...and now the remaining owner is protected in turn.
    last = await team["admin"].delete(f"/api/v1/org/members/{team['admin_id']}{q}")
    assert last.status_code == 409


async def test_removal_rules(app, team):
    q = team["q"]
    assert (await team["member"].delete(
        f"/api/v1/org/members/{team['admin_id']}{q}")).status_code == 403
    assert (await team["admin"].delete(
        f"/api/v1/org/members/{team['owner_id']}{q}")).status_code == 403
    removed = await team["admin"].delete(f"/api/v1/org/members/{team['member_id']}{q}")
    assert removed.status_code == 204
    emails = [m["email"] for m in (await team["owner"].get(f"/api/v1/org/members{q}")).json()]
    assert "member@example.com" not in emails
    assert (await team["owner"].delete(
        f"/api/v1/org/members/{team['member_id']}{q}")).status_code == 404


async def test_session_api_enforces_the_same_owner_rules(team):
    org = team["org_id"]
    owner, admin = team["owner"], team["admin"]
    owner_path = f"/api/v1/orgs/{org}/members/{team['owner_id']}"
    last = await owner.patch(owner_path, json={"role": "admin"})
    assert last.status_code == 409
    assert (await owner.delete(owner_path)).status_code == 409
    assert (await admin.patch(owner_path, json={"role": "member"})).status_code == 403
    assert (await admin.post(f"/api/v1/orgs/{org}/members",
                             json={"email": "o2@example.com", "role": "owner"})).status_code == 403
    ok = await admin.patch(f"/api/v1/orgs/{org}/members/{team['member_id']}",
                           json={"role": "admin"})
    assert ok.status_code == 200 and ok.json()["role"] == "admin"


async def test_mgmt_token_acts_as_admin_and_cannot_touch_owners(app, team):
    created = await team["owner"].post(f"/api/v1/org/tokens{team['q']}", json={"label": "ci"})
    secret = created.json()["secret"]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test",
                                 headers={"Authorization": f"Bearer {secret}"}) as api:
        me = (await api.get(f"/api/v1/org/me{team['q']}")).json()
        assert me["role"] == "admin" and me["userId"] is None
        resp = await api.delete(f"/api/v1/org/members/{team['owner_id']}{team['q']}")
        assert resp.status_code == 403
        accept = await api.post("/api/v1/invites/fpi_whatever/accept")
        assert accept.status_code == 403


# --------------------------------------------------------------------------
# Management tokens
# --------------------------------------------------------------------------

async def test_token_create_shows_secret_once_with_optional_expiry(app, team):
    q = team["q"]
    resp = await team["admin"].post(f"/api/v1/org/tokens{q}",
                                    json={"label": " terraform  ", "expiresInDays": 90})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["secret"].startswith("fpm_")
    tok = body["token"]
    assert tok["label"] == "terraform"
    assert tok["expiresAt"] == (utcnow().date() + timedelta(days=90)).isoformat()
    assert body["secret"].startswith(tok["prefix"].rstrip("…"))

    never = (await team["admin"].post(f"/api/v1/org/tokens{q}",
                                      json={"label": "ci", "expiresInDays": None})).json()
    assert never["token"]["expiresAt"] is None
    # Omitted: the default lifetime (FENCEPOST_MGMT_TOKEN_DEFAULT_DAYS = 90), never "never".
    dflt = (await team["admin"].post(f"/api/v1/org/tokens{q}", json={"label": "dflt"})).json()
    assert dflt["token"]["expiresAt"] == (utcnow().date() + timedelta(days=90)).isoformat()

    listed = (await team["admin"].get(f"/api/v1/org/tokens{q}")).json()
    assert [t["label"] for t in listed] == ["terraform", "ci", "dflt"]
    assert all("secret" not in t for t in listed)

    dup = await team["admin"].post(f"/api/v1/org/tokens{q}", json={"label": "terraform"})
    assert dup.status_code == 409
    odd = await team["admin"].post(f"/api/v1/org/tokens{q}",
                                   json={"label": "x", "expiresInDays": 7})
    assert odd.status_code == 422
    blank = await team["admin"].post(f"/api/v1/org/tokens{q}", json={"label": "   "})
    assert blank.status_code == 422


async def test_member_cannot_see_or_create_tokens(team):
    q = team["q"]
    assert (await team["member"].get(f"/api/v1/org/tokens{q}")).status_code == 403
    assert (await team["member"].post(f"/api/v1/org/tokens{q}",
                                      json={"label": "x"})).status_code == 403


async def test_revoked_token_stops_working(app, team):
    q = team["q"]
    body = (await team["owner"].post(f"/api/v1/org/tokens{q}", json={"label": "tmp"})).json()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test",
                                 headers={"Authorization": f"Bearer {body['secret']}"}) as api:
        assert (await api.get(f"/api/v1/org/settings{q}")).status_code == 200
        assert (await team["owner"].delete(
            f"/api/v1/org/tokens/{body['token']['id']}{q}")).status_code == 204
        assert (await api.get(f"/api/v1/org/settings{q}")).status_code == 401
    assert (await team["owner"].delete(
        f"/api/v1/org/tokens/{body['token']['id']}{q}")).status_code == 404


async def test_session_api_token_expiry_and_duplicate(team):
    org = team["org_id"]
    resp = await team["owner"].post(f"/api/v1/orgs/{org}/tokens",
                                    json={"name": "deploy", "expires_in_days": 30})
    assert resp.status_code == 201 and resp.json()["expires_at"] is not None
    listed = (await team["owner"].get(f"/api/v1/orgs/{org}/tokens")).json()
    assert listed[0]["expires_at"] is not None
    dup = await team["owner"].post(f"/api/v1/orgs/{org}/tokens", json={"name": "deploy"})
    assert dup.status_code == 409


# --------------------------------------------------------------------------
# Org + sites
# --------------------------------------------------------------------------

async def test_org_rename(team):
    q = team["q"]
    resp = await team["admin"].patch(f"/api/v1/org/settings{q}", json={"orgName": "  Acme  Inc "})
    assert resp.status_code == 200 and resp.json()["orgName"] == "Acme Inc"
    assert (await team["member"].patch(f"/api/v1/org/settings{q}",
                                       json={"orgName": "Nope"})).status_code == 403
    assert (await team["admin"].patch(f"/api/v1/org/settings{q}",
                                      json={"orgName": "  "})).status_code == 422


async def test_site_rename_and_typed_confirm_delete_with_cascade(app, team):
    q, sid = team["q"], team["site"]["id"]
    sites = (await team["member"].get(f"/api/v1/org/sites{q}")).json()
    assert [s["id"] for s in sites] == [sid]
    assert set(sites[0]) == {"id", "name", "domain", "domains", "status", "dataRegion",
                             "createdAt"}

    renamed = await team["admin"].patch(f"/api/v1/org/sites/{sid}{q}", json={"name": "Docs"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Docs"
    assert (await team["member"].patch(f"/api/v1/org/sites/{sid}{q}",
                                       json={"name": "x"})).status_code == 403

    # Give the site children in several tables.
    owner = team["owner"]
    assert (await owner.post(f"/api/v1/sites/{sid}/keys", json={"type": "test"})).status_code == 201
    await owner.put(f"/api/v1/policy{q}", json={"default_mode": "monitor"})
    dest = (await owner.post(f"/api/v1/alerts/destinations{q}",
                             json={"kind": "email", "target": "ops@example.com"})).json()
    rule = (await owner.post(f"/api/v1/alerts/rules{q}",
                             json={"kind": "spike", "destinations": [dest["id"]]})).json()
    async with app.state.sessionmaker() as s:
        s.add(AlertEvent(rule_id=rule["id"], site_id=sid, kind="spike", message="m", payload={}))
        await s.commit()

    admin_try = await team["admin"].request("DELETE", f"/api/v1/org/sites/{sid}{q}",
                                            json={"confirm": "Docs"})
    assert admin_try.status_code == 403  # deleting sites is owner-only
    wrong = await owner.request("DELETE", f"/api/v1/org/sites/{sid}{q}", json={"confirm": "docs"})
    assert wrong.status_code == 422 and '"Docs"' in wrong.json()["detail"]
    missing = await owner.request("DELETE", f"/api/v1/org/sites/{sid}{q}")
    assert missing.status_code == 422
    done = await owner.request("DELETE", f"/api/v1/org/sites/{sid}{q}", json={"confirm": "Docs"})
    assert done.status_code == 204, done.text

    async with app.state.sessionmaker() as s:
        assert await s.get(Site, sid) is None
        for model in (ApiKey, Policy, AlertRule, AlertEvent, AlertDestination):
            count = await s.scalar(
                select(func.count()).select_from(model).where(model.site_id == sid)
            )
            assert count == 0, model.__name__
        # Org and memberships are untouched.
        assert await s.scalar(select(func.count()).select_from(Membership)) >= 3


async def test_audit_log_pages_and_is_admin_only(team):
    q = team["q"]
    for i in range(4):
        await team["owner"].patch(f"/api/v1/org/settings{q}", json={"orgName": f"Org {i}"})
    first = (await team["admin"].get(f"/api/v1/org/audit{q}&limit=2")).json()
    assert first["limit"] == 2 and first["offset"] == 0 and len(first["rows"]) == 2
    assert first["total"] >= 4
    assert first["rows"][0]["action"] == "org.updated"
    assert first["rows"][0]["diff"]["name"]["to"] == "Org 3"
    second = (await team["admin"].get(f"/api/v1/org/audit{q}&limit=2&offset=2")).json()
    assert {r["id"] for r in second["rows"]}.isdisjoint({r["id"] for r in first["rows"]})
    assert (await team["member"].get(f"/api/v1/org/audit{q}")).status_code == 403
