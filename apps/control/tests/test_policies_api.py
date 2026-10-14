from tests.conftest import INTERNAL

DRAFT = {
    "default_mode": "monitor",
    "default_actions": {"ai_training": "block", "ai_search": "limit"},
    "routes": [{"pattern": "/blog/*", "mode": "enforce", "actions": {"ai_training": "block"}}],
    "allowlist": [{"kind": "ua", "value": "UptimeRobot"}],
}


async def test_draft_then_compile_bumps_version_and_audits(client, site, session_user):
    sid = site["id"]
    put = await client.put(f"/api/v1/sites/{sid}/policy/draft", json=DRAFT)
    assert put.status_code == 200

    first = await client.post(f"/api/v1/sites/{sid}/policy/compile")
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 1
    compiled = first.json()["compiled_json"]
    assert compiled["site"] == sid
    assert compiled["routes"][0]["pattern"] == "/blog/*"
    assert compiled["allowlist"] == [{"kind": "ua", "value": "UptimeRobot"}]

    second = await client.post(f"/api/v1/sites/{sid}/policy/compile", json=DRAFT)
    assert second.json()["version"] == 2

    current = await client.get(f"/api/v1/sites/{sid}/policy")
    assert current.json()["version"] == 2

    audit = await client.get(f"/api/v1/orgs/{session_user['org_id']}/audit")
    actions = [row["action"] for row in audit.json()]
    assert actions.count("policy.compiled") == 2


async def test_compile_without_draft_400(client, site):
    resp = await client.post(f"/api/v1/sites/{site['id']}/policy/compile")
    assert resp.status_code == 400


async def test_compile_invalid_draft_422_with_errors(client, site):
    bad = {"routes": [{"pattern": "no-slash", "actions": {"ai_training": "block"}}]}
    resp = await client.post(f"/api/v1/sites/{site['id']}/policy/compile", json=bad)
    assert resp.status_code == 422


async def test_internal_policy_endpoint_serves_latest_compiled(client, site):
    sid = site["id"]
    await client.post(f"/api/v1/sites/{sid}/policy/compile", json=DRAFT)

    resp = await client.get(f"/internal/v1/policies/{sid}", headers=INTERNAL)
    assert resp.status_code == 200
    assert resp.json()["site"] == sid
    assert resp.json()["version"] == 1
    assert resp.json()["default_actions"]["ai_training"] == "block"

    missing = await client.get("/internal/v1/policies/site_nope", headers=INTERNAL)
    assert missing.status_code == 404


async def test_get_policy_before_any_compile_404(client, site):
    resp = await client.get(f"/api/v1/sites/{site['id']}/policy")
    assert resp.status_code == 404
