from tests.conftest import INTERNAL


async def test_create_key_returns_secret_once_and_lists_masked(client, site):
    resp = await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "live"})
    assert resp.status_code == 201
    body = resp.json()
    assert body["secret"].startswith("fp_live_")
    assert len(body["secret"]) == len("fp_live_") + 32
    assert body["prefix"] == body["secret"][:12]

    listed = await client.get(f"/api/v1/sites/{site['id']}/keys")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert "secret" not in listed.json()[0]
    assert "hash" not in listed.json()[0]
    assert listed.json()[0]["prefix"] == body["prefix"]


async def test_rotate_key_gives_old_key_24h_overlap(client, site):
    created = (await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "live"})).json()
    old_secret, old_id = created["secret"], created["id"]

    rotated = await client.post(f"/api/v1/sites/{site['id']}/keys/{old_id}/rotate")
    assert rotated.status_code == 200
    new = rotated.json()
    assert new["secret"] != old_secret
    assert new["rotated_from"] == old_id

    keys = {k["id"]: k for k in (await client.get(f"/api/v1/sites/{site['id']}/keys")).json()}
    assert keys[old_id]["expires_at"] is not None  # now + 24h overlap
    assert keys[new["id"]]["expires_at"] is None

    # both keys still resolve entitlements during the overlap window
    for secret in (old_secret, new["secret"]):
        ent = await client.get(
            "/internal/v1/entitlements", headers=INTERNAL | {"X-Fencepost-Key": secret}
        )
        assert ent.status_code == 200, ent.text
        assert ent.json()["site_id"] == site["id"]


async def test_entitlements_unknown_key_404(client):
    resp = await client.get(
        "/internal/v1/entitlements", headers=INTERNAL | {"X-Fencepost-Key": "fp_live_nope"}
    )
    assert resp.status_code == 404


async def test_entitlements_requires_internal_token(client, site):
    resp = await client.get("/internal/v1/entitlements", headers={"X-Fencepost-Key": "x"})
    assert resp.status_code == 401
    resp = await client.get(
        "/internal/v1/entitlements", headers={"X-Internal-Token": "wrong", "X-Fencepost-Key": "x"}
    )
    assert resp.status_code == 401


async def test_entitlements_updates_last_seen(client, site):
    created = (await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "test"})).json()
    ent = await client.get(
        "/internal/v1/entitlements",
        params={"host": "demo.example.com"},
        headers=INTERNAL | {"X-Fencepost-Key": created["secret"]},
    )
    assert ent.status_code == 200
    listed = (await client.get(f"/api/v1/sites/{site['id']}/keys")).json()
    assert listed[0]["last_seen_at"] is not None
    assert listed[0]["last_seen_host"] == "demo.example.com"


async def test_revoked_key_stops_resolving(client, site):
    created = (await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "live"})).json()
    resp = await client.delete(f"/api/v1/sites/{site['id']}/keys/{created['id']}")
    assert resp.status_code == 204
    ent = await client.get(
        "/internal/v1/entitlements", headers=INTERNAL | {"X-Fencepost-Key": created["secret"]}
    )
    assert ent.status_code == 404
