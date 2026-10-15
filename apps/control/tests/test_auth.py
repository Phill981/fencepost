from itsdangerous import URLSafeTimedSerializer

from tests.conftest import login


async def test_magic_link_flow_creates_user_and_trial_org(client, app):
    me = await login(client, app, "alice@example.com")
    assert me["email"] == "alice@example.com"
    assert len(me["orgs"]) == 1
    assert me["orgs"][0]["role"] == "owner"
    assert me["orgs"][0]["plan"] == "growth"  # 14-day growth trial

    org = await client.get(f"/api/v1/orgs/{me['orgs'][0]['id']}")
    assert org.status_code == 200
    assert org.json()["trial_ends_at"] is not None


async def test_magic_link_email_is_logged_not_sent(client, app):
    await client.post("/auth/magic-link", json={"email": "bob@example.com"})
    assert len(app.state.emailer.sent) == 1
    assert "auth/callback?token=" in app.state.emailer.sent[0]["body"]


async def test_callback_rejects_garbage_and_wrong_signer(client, settings):
    resp = await client.get("/auth/callback", params={"token": "garbage"})
    assert resp.status_code == 400
    forged = URLSafeTimedSerializer("wrong-secret", salt="fencepost.magic-link").dumps(
        {"email": "evil@example.com"}
    )
    resp = await client.get("/auth/callback", params={"token": forged})
    assert resp.status_code == 400


async def test_unauthenticated_requests_are_rejected(client):
    resp = await client.get("/api/v1/orgs")
    assert resp.status_code == 401


async def test_github_oauth_stubbed_when_unconfigured(client):
    resp = await client.get("/auth/github", follow_redirects=False)
    assert resp.status_code == 503
    assert "not configured" in resp.json()["detail"]


async def test_mgmt_token_auth_is_org_scoped(client, app, session_user):
    org_id = session_user["org_id"]
    created = await client.post(f"/api/v1/orgs/{org_id}/tokens", json={"name": "ci"})
    assert created.status_code == 201
    secret = created.json()["secret"]
    assert secret.startswith("fpm_")

    # a fresh client with only the Bearer token can act within the org
    import httpx

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Authorization": f"Bearer {secret}"},
    ) as api:
        orgs = await api.get("/api/v1/orgs")
        assert orgs.status_code == 200
        assert [o["id"] for o in orgs.json()] == [org_id]

        bad = await api.get("/api/v1/orgs/org_doesnotexist")
        assert bad.status_code == 403

    # token list is masked
    listed = await client.get(f"/api/v1/orgs/{org_id}/tokens")
    assert "secret" not in listed.json()[0]


async def test_member_invite_and_roles(client, app, session_user):
    org_id = session_user["org_id"]
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/members", json={"email": "teammate@example.com", "role": "member"}
    )
    assert resp.status_code == 201
    # invite email went out
    assert any("invited" in m["subject"] for m in app.state.emailer.sent)

    # the member logs in and can read but not mutate
    import httpx

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as member_client:
        await login(member_client, app, "teammate@example.com")
        sites = await member_client.get(f"/api/v1/orgs/{org_id}/sites")
        assert sites.status_code == 200
        denied = await member_client.post(
            f"/api/v1/orgs/{org_id}/sites", json={"name": "Nope"}
        )
        assert denied.status_code == 403


async def test_magic_link_sends_signup_confirmation_then_sign_in(client, app):
    await login(client, app, "carol@example.com")
    first = app.state.emailer.sent[0]
    assert first["subject"] == "Confirm your email to create your Fencepost account"
    assert first["html"] and first["html_path"]

    await client.post("/auth/magic-link", json={"email": "Carol@Example.com"})
    second = app.state.emailer.sent[-1]
    assert second["subject"] == "Sign in to Fencepost"
    assert "carol@example.com" in second["body"]
    assert "valid for 15 minutes" in second["body"]
