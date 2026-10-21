import hashlib

import pytest

from fencepost_control.config import Settings
from fencepost_control.main import create_app
from tests.conftest import INTERNAL


def _settings(**overrides) -> Settings:
    base = {
        "_env_file": None,
        "database_url": "sqlite+aiosqlite://",
        "auto_create_db": False,
        "enable_scheduler": False,
    }
    return Settings(**(base | overrides))


@pytest.mark.parametrize("environment", ["production", "staging"])
def test_refuses_dev_secrets_outside_dev(environment):
    with pytest.raises(RuntimeError) as err:
        create_app(settings=_settings(environment=environment))
    assert "FENCEPOST_SECRET_KEY" in str(err.value)
    assert "FENCEPOST_INTERNAL_TOKEN" in str(err.value)


def test_refuses_one_remaining_dev_secret():
    with pytest.raises(RuntimeError) as err:
        create_app(settings=_settings(environment="production", secret_key="s3cret-from-vault"))
    assert "FENCEPOST_INTERNAL_TOKEN" in str(err.value)
    assert "FENCEPOST_SECRET_KEY" not in str(err.value)


def test_refuses_empty_secret_outside_dev():
    with pytest.raises(RuntimeError):
        create_app(
            settings=_settings(environment="production", secret_key="", internal_token="tok-1")
        )


def test_starts_with_real_secrets_in_production():
    create_app(
        settings=_settings(
            environment="production", secret_key="s3cret-from-vault", internal_token="tok-1"
        )
    )


@pytest.mark.parametrize("environment", ["dev", "test"])
def test_dev_secrets_allowed_in_dev(environment):
    create_app(settings=_settings(environment=environment))


async def test_entitlements_key_in_header(client, site):
    created = (await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "test"})).json()
    resp = await client.get(
        "/internal/v1/entitlements", headers=INTERNAL | {"X-Fencepost-Key": created["secret"]}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["site_id"] == site["id"]


async def test_entitlements_header_wins_over_query(client, site):
    created = (await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "test"})).json()
    resp = await client.get(
        "/internal/v1/entitlements",
        params={"key": "fp_test_wrong"},
        headers=INTERNAL | {"X-Fencepost-Key": created["secret"]},
    )
    assert resp.status_code == 200, resp.text


async def test_entitlements_without_key_422(client):
    resp = await client.get("/internal/v1/entitlements", headers=INTERNAL)
    assert resp.status_code == 422


async def test_internal_token_missing_or_empty_401(client):
    for headers in ({}, {"X-Internal-Token": ""}, {"X-Internal-Token": "dev-internal-tokenX"}):
        resp = await client.get("/internal/v1/entitlements", params={"key": "x"}, headers=headers)
        assert resp.status_code == 401


async def test_entitlements_by_key_hash_sees_a_revocation(client, site):
    """decide re-checks a license JWT by its key hash (claim kh); a revoked key answers 404."""
    created = (await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "test"})).json()
    kh = hashlib.sha256(created["secret"].encode()).hexdigest()
    by_hash = INTERNAL | {"X-Fencepost-Key-Hash": kh}
    ok = await client.get("/internal/v1/entitlements", headers=by_hash)
    assert ok.status_code == 200, ok.text
    assert ok.json()["site_id"] == site["id"]
    assert ok.json()["domains"] == ["example.com"]

    revoke = await client.delete(f"/api/v1/sites/{site['id']}/keys/{created['id']}")
    assert revoke.status_code == 204
    gone = await client.get("/internal/v1/entitlements", headers=by_hash)
    assert gone.status_code == 404


async def test_entitlements_rejects_a_malformed_key_hash(client):
    resp = await client.get(
        "/internal/v1/entitlements", headers=INTERNAL | {"X-Fencepost-Key-Hash": "abc"}
    )
    assert resp.status_code == 422
