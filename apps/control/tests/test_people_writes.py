"""Who may change who is in an org: people only, and only through invites.

Management tokens act with admin rights for automation, but never mint further
tokens or add, promote or remove people (finding 4). The management API's
``POST /orgs/{id}/members`` sends an invite; nobody joins without accepting it
(finding 5).
"""

import httpx
from sqlalchemy import func, select

from fencepost_control.models import Membership, OrgInvite, User
from tests.conftest import invite_link, login


async def _token(team) -> str:
    resp = await team["owner"].post(
        f"/api/v1/orgs/{team['org_id']}/tokens", json={"name": "ci", "expires_in_days": 30}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["secret"]


async def test_management_tokens_cannot_mint_tokens_or_change_people(app, team):
    org, q = team["org_id"], team["q"]
    secret = await _token(team)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test",
        headers={"Authorization": f"Bearer {secret}"},
    ) as tok:
        refused = [
            await tok.post(f"/api/v1/orgs/{org}/tokens",
                           json={"name": "persist", "expires_at": "never"}),
            await tok.post(f"/api/v1/orgs/{org}/members",
                           json={"email": "evil@attacker.example", "role": "admin"}),
            await tok.patch(f"/api/v1/orgs/{org}/members/{team['member_id']}",
                            json={"role": "admin"}),
            await tok.delete(f"/api/v1/orgs/{org}/members/{team['admin_id']}"),
            await tok.post(f"/api/v1/org/tokens{q}", json={"label": "persist"}),
            await tok.post(f"/api/v1/org/invites{q}", json={"email": "evil@attacker.example"}),
            await tok.patch(f"/api/v1/org/members/{team['member_id']}{q}",
                            json={"role": "admin"}),
            await tok.delete(f"/api/v1/org/members/{team['admin_id']}{q}"),
        ]
        for resp in refused:
            assert resp.status_code == 403, (resp.request.url, resp.text)
            assert resp.json()["code"] == "humans_only"
        # Automation itself keeps working.
        assert (await tok.get(f"/api/v1/orgs/{org}/members")).status_code == 200
        sites = await tok.post(f"/api/v1/orgs/{org}/sites", json={"name": "ci", "domains": []})
        assert sites.status_code == 201
    async with app.state.sessionmaker() as s:
        roles = {m.user_id: m.role for m in (await s.scalars(
            select(Membership).where(Membership.org_id == org))).all()}
        assert roles[team["member_id"]] == "member" and team["admin_id"] in roles


async def test_management_api_add_member_only_invites(app, client, session_user):
    org = session_user["org_id"]
    resp = await client.post(
        f"/api/v1/orgs/{org}/members", json={"email": "New@Example.com", "role": "admin"}
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["email"] == "new@example.com" and body["status"] == "pending"
    async with app.state.sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(User).where(
            User.email == "new@example.com")) == 0
        assert await s.scalar(select(func.count()).select_from(OrgInvite).where(
            OrgInvite.org_id == org)) == 1
    token = invite_link(app)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as joiner:
        me = await login(joiner, app, "new@example.com", company=False)
        assert org not in [o["id"] for o in me["orgs"]]
        accepted = await joiner.post(f"/api/v1/invites/{token}/accept",
                                     json={"accept_terms": True})
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["role"] == "admin"


async def test_only_owners_invite_an_owner_through_the_management_api(team):
    resp = await team["admin"].post(
        f"/api/v1/orgs/{team['org_id']}/members", json={"email": "o@example.com", "role": "owner"}
    )
    assert resp.status_code == 403
