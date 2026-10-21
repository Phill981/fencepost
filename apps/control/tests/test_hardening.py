import hashlib
from pathlib import Path

import pytest

from fencepost_control.config import Settings
from fencepost_control.main import create_app
from tests.conftest import INTERNAL, PRODUCTION_REQUIRED, production_settings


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
    create_app(settings=production_settings())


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


async def test_entitlements_no_longer_take_the_key_from_the_query(client, site):
    """A secret in the URL ends up in access logs; only the header counts."""
    created = (await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "test"})).json()
    resp = await client.get(
        "/internal/v1/entitlements", params={"key": created["secret"]}, headers=INTERNAL
    )
    assert resp.status_code == 422


async def test_entitlements_without_key_422(client):
    resp = await client.get("/internal/v1/entitlements", headers=INTERNAL)
    assert resp.status_code == 422


async def test_internal_token_missing_or_empty_401(client):
    for headers in ({}, {"X-Internal-Token": ""}, {"X-Internal-Token": "dev-internal-tokenX"}):
        resp = await client.get(
            "/internal/v1/entitlements", headers=headers | {"X-Fencepost-Key": "x"}
        )
        assert resp.status_code == 401


# --- fail closed: production unless dev/test is asked for ---------------------


def test_the_default_environment_is_production(monkeypatch):
    monkeypatch.delenv("FENCEPOST_ENVIRONMENT", raising=False)
    s = Settings(_env_file=None)
    assert s.environment == "production"
    assert s.secure_cookies and s.session_cookie_name == "__Host-fp_session"
    assert s.cors_origin_list == []
    # Shipped dev secrets: the app does not even start.
    with pytest.raises(RuntimeError, match="FENCEPOST_SECRET_KEY"):
        create_app(settings=s)


async def test_without_an_environment_no_sign_in_link_leaks_into_the_response(monkeypatch):
    import httpx

    from fencepost_control.services import accounts

    monkeypatch.delenv("FENCEPOST_ENVIRONMENT", raising=False)
    s = Settings(_env_file=None, **{k: v for k, v in PRODUCTION_REQUIRED.items()})
    assert accounts.dev_links_enabled(s) is False
    app = create_app(settings=s.model_copy(update={"database_url": "sqlite+aiosqlite://"}))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://test"
    ) as c:
        assert (await c.get("/auth/config")).json()["dev_links"] is False


def test_local_runs_opt_into_dev_explicitly():
    root = Path(__file__).parents[3]
    assert 'FENCEPOST_ENVIRONMENT="${FENCEPOST_ENVIRONMENT:-dev}"' in (
        root / "scripts/dev-split.sh").read_text()
    assert "FENCEPOST_ENVIRONMENT: dev" in (root / "sim/docker-compose.yml").read_text()
    assert "FENCEPOST_ENVIRONMENT: 'test'" in (root / "tests/e2e/playwright.config.ts").read_text()
    assert "FENCEPOST_ENVIRONMENT: production" in (
        root / "deploy/coolify/docker-compose.yml").read_text()


async def test_api_docs_are_dev_only():
    import httpx

    for settings, open_ in ((production_settings(), False), (_settings(environment="test"), True)):
        app = create_app(settings=settings)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            for path in ("/docs", "/redoc", "/openapi.json"):
                status = (await c.get(path)).status_code
                assert (status == 200) is open_, (path, status)


async def test_security_headers_on_api_and_html_pages(client, app):
    api = await client.get("/healthz")
    assert api.headers["x-content-type-options"] == "nosniff"
    assert api.headers["x-frame-options"] == "DENY"
    assert api.headers["referrer-policy"] == "no-referrer"
    assert "strict-transport-security" not in api.headers  # http base_url
    assert "content-security-policy" not in api.headers
    pages = 0
    for path in ("/actions/low-confidence?token=bogus", "/slack/action?token=bogus"):
        page = await client.get(path)
        assert page.headers["content-type"].startswith("text/html"), path
        pages += 1
        csp = page.headers["content-security-policy"]
        assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp, path
        assert page.headers["x-frame-options"] == "DENY"
    assert pages == 2
    refused = await client.get("/api/v1/orgs")  # 401 still carries them
    assert refused.headers["x-content-type-options"] == "nosniff"


async def test_hsts_when_the_control_plane_is_served_over_https():
    import httpx

    app = create_app(settings=production_settings())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://test"
    ) as c:
        resp = await c.get("/healthz")
    assert resp.headers["strict-transport-security"] == "max-age=31536000"


async def test_a_page_with_its_own_csp_keeps_it():
    import httpx
    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse

    from fencepost_control.middleware import SecurityHeadersMiddleware

    inner = FastAPI()

    @inner.get("/own")
    async def own():
        return HTMLResponse("<p>x</p>", headers={"Content-Security-Policy": "script-src 'self'"})

    inner.add_middleware(SecurityHeadersMiddleware, settings=_settings(environment="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=inner), base_url="http://test"
    ) as c:
        resp = await c.get("/own")
    assert resp.headers["content-security-policy"] == "script-src 'self'"
    assert resp.headers["x-frame-options"] == "DENY"


def test_access_log_redacts_secret_query_params():
    import logging

    from fencepost_control.main import RedactSecretParams

    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4:5", "GET", "/actions/low-confidence?token=abc.def&x=1", "1.1", 200), None,
    )
    RedactSecretParams().filter(record)
    assert record.getMessage() == (
        '1.2.3.4:5 - "GET /actions/low-confidence?token=[redacted]&x=1 HTTP/1.1" 200'
    )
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
