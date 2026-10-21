"""DPA tooling: site purge, org/user deletion, org export (API + CLI).

The database enforces foreign keys here (SQLite does not by default), so a
deletion that leaves a dangling reference fails like it would on Postgres.
"""

import io
import json
import os
import zipfile

import httpx
import pytest
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.models import ApiKey, AuditLog, Membership, Org, Policy, Site, User
from fencepost_control.seed import seed_bot_families
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.emailer import ConsoleEmailer
from tests.conftest import add_member, login
from tests.test_policies_api import DRAFT

EU = "http://ch-eu:8123/?database=fencepost"
US = "http://ch-us:8123/?database=fencepost"


class FakeStores:
    """Records every statement per ClickHouse host; answers SELECTs with canned rows."""

    def __init__(self, missing: set[str] = frozenset(), fail: set[str] = frozenset()):
        self.calls: list[tuple[str, str, dict]] = []
        self.missing = missing
        self.fail = fail

    def __call__(self, request: httpx.Request) -> httpx.Response:
        sql = request.content.decode()
        params = dict(request.url.params)
        self.calls.append((request.url.host, sql, params))
        if sql.startswith("ALTER TABLE"):
            table = sql.split()[2]
            if table in self.missing:
                return httpx.Response(
                    404, text=f"Code: 60. DB::Exception: Table fencepost.{table} does not "
                    "exist. (UNKNOWN_TABLE)"
                )
            if table in self.fail:
                return httpx.Response(500, text="Code: 241. MEMORY_LIMIT_EXCEEDED")
            return httpx.Response(200, text="")
        rows = [{"day": "2026-10-14", "family": "gptbot", "verdict": "block", "requests": 7}]
        return httpx.Response(200, json={"data": rows})

    def alters(self, host: str | None = None) -> list[tuple[str, str]]:
        return [
            (sql.split()[2], params.get("param_site"))
            for h, sql, params in self.calls
            if sql.startswith("ALTER") and (host is None or h == host)
        ]


@pytest.fixture
async def app(settings):
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _fk_on(dbapi_conn, _record):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    settings.clickhouse_url = EU
    settings.clickhouse_url_us = US
    application = create_app(settings=settings, engine=engine)
    application.state.emailer = ConsoleEmailer()
    application.state.stripe = FakeStripe()
    application.state.notifier = RecordingNotifier()
    application.state.stores = FakeStores()
    application.state.clickhouse_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: application.state.stores(r))
    )
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        await session.commit()
    yield application
    await application.state.clickhouse_client.aclose()
    await engine.dispose()


async def _populate(client, site_id: str) -> None:
    sid = site_id
    assert (await client.post(f"/api/v1/sites/{sid}/keys", json={"type": "live"})).is_success
    assert (await client.put(f"/api/v1/sites/{sid}/policy/draft", json=DRAFT)).is_success
    assert (await client.post(f"/api/v1/sites/{sid}/policy/compile")).is_success
    assert (
        await client.post(f"/api/v1/sites/{sid}/allowlist", json={"kind": "ua", "value": "x"})
    ).is_success
    rule = {"kind": "spike", "threshold": 3.0,
            "destinations": [{"type": "email", "to": "owner@example.com"}]}
    assert (await client.post(f"/api/v1/sites/{sid}/alert-rules", json=rule)).is_success


async def _count(app, model, *where) -> int:
    async with app.state.sessionmaker() as db:
        return await db.scalar(select(func.count()).select_from(model).where(*where))


def _anon(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


# --- site purge -------------------------------------------------------------


async def test_site_purge_is_two_step_and_deletes_everywhere(client, app, site):
    await _populate(client, site["id"])
    url = f"/api/v1/sites/{site['id']}/purge"
    preview = (await client.post(url, json={})).json()
    assert preview["confirm_required"] is True
    will = preview["will_delete"]
    assert will["sites"] == 1 and will["api_keys"] == 1 and will["route_rules"] >= 1
    assert app.state.stores.calls == []  # a preview never touches anything
    assert await _count(app, Site, Site.id == site["id"]) == 1

    assert (await client.post(url, json={"confirm": "forged"})).status_code == 400
    resp = await client.post(url, json={"confirm": preview["confirm_token"]})
    assert resp.status_code == 200, resp.text
    receipt = resp.json()
    assert receipt["analytics"]["region"] == "eu"
    assert receipt["analytics"]["tables"] == {
        "events": "scheduled", "events_hourly": "scheduled",
        "crawl_ledger": "scheduled", "features": "scheduled",
    }
    assert app.state.stores.alters("ch-eu") == [
        (t, site["id"]) for t in ("events", "events_hourly", "crawl_ledger", "features")
    ]
    assert app.state.stores.alters("ch-us") == []
    assert await _count(app, Site, Site.id == site["id"]) == 0
    assert await _count(app, ApiKey) == 0
    assert await _count(app, Policy) == 0
    assert await _count(app, AuditLog, AuditLog.action == "site.purged") == 1


async def test_confirm_token_is_bound_to_scope_and_target(client, app, session_user, site):
    other = (
        await client.post(
            f"/api/v1/orgs/{session_user['org_id']}/sites", json={"name": "B", "domains": []}
        )
    ).json()
    token = (await client.post(f"/api/v1/sites/{site['id']}/purge", json={})).json()[
        "confirm_token"
    ]
    resp = await client.post(f"/api/v1/sites/{other['id']}/purge", json={"confirm": token})
    assert resp.status_code == 400
    resp = await client.post(
        f"/api/v1/sites/{site['id']}/purge", json={"scope": "analytics", "confirm": token}
    )
    assert resp.status_code == 400


async def test_us_site_is_purged_only_in_the_us_store(client, app, session_user):
    us = (
        await client.post(
            f"/api/v1/orgs/{session_user['org_id']}/sites",
            json={"name": "US", "domains": [], "data_region": "us"},
        )
    ).json()
    url = f"/api/v1/sites/{us['id']}/purge"
    token = (await client.post(url, json={"scope": "analytics"})).json()["confirm_token"]
    resp = await client.post(url, json={"scope": "analytics", "confirm": token})
    assert resp.json()["analytics"]["region"] == "us"
    assert len(app.state.stores.alters("ch-us")) == 4
    assert app.state.stores.alters("ch-eu") == []
    assert await _count(app, Site, Site.id == us["id"]) == 1  # analytics-only keeps the site


async def test_missing_tables_are_absent_other_errors_abort(client, app, site):
    app.state.stores.missing = {"features", "crawl_ledger"}
    url = f"/api/v1/sites/{site['id']}/purge"
    token = (await client.post(url, json={"scope": "analytics"})).json()["confirm_token"]
    tables = (await client.post(url, json={"scope": "analytics", "confirm": token})).json()[
        "analytics"
    ]["tables"]
    assert tables["features"] == "absent" and tables["events"] == "scheduled"

    app.state.stores.fail = {"events_hourly"}
    token = (await client.post(url, json={})).json()["confirm_token"]
    resp = await client.post(url, json={"confirm": token})
    assert resp.status_code == 502
    # The store's own error text stays in the log, not in the owner's answer.
    assert "MEMORY_LIMIT" not in resp.text and "Code: 241" not in resp.text
    assert resp.json()["code"] == "store_refused_purge"
    assert await _count(app, Site, Site.id == site["id"]) == 1  # retryable: nothing deleted


async def test_delete_site_endpoint_respects_foreign_keys(client, app, site):
    await _populate(client, site["id"])
    # The fixture really enforces FKs: the old plain row delete fails.
    from sqlalchemy import delete
    from sqlalchemy.exc import IntegrityError

    async with app.state.sessionmaker() as db:
        with pytest.raises(IntegrityError):
            await db.execute(delete(Site).where(Site.id == site["id"]))

    resp = await client.delete(f"/api/v1/sites/{site['id']}")
    assert resp.status_code == 204, resp.text
    assert await _count(app, Site) == 0
    assert len(app.state.stores.alters()) == 4


async def test_tokens_and_non_owners_are_refused(client, app, session_user, site):
    org_id = session_user["org_id"]
    secret = (await client.post(f"/api/v1/orgs/{org_id}/tokens", json={"name": "t"})).json()[
        "secret"
    ]
    async with _anon(app) as c:
        c.headers["Authorization"] = f"Bearer {secret}"
        assert (await c.post(f"/api/v1/sites/{site['id']}/purge", json={})).status_code == 403
        assert (await c.post(f"/api/v1/orgs/{org_id}/delete", json={})).status_code == 403
        assert (await c.get(f"/api/v1/orgs/{org_id}/export")).status_code == 403
    await add_member(client, org_id, "adm@example.com", "admin")
    async with _anon(app) as c:
        await login(c, app, "adm@example.com")
        assert (await c.post(f"/api/v1/sites/{site['id']}/purge", json={})).status_code == 403
        assert (await c.post(f"/api/v1/orgs/{org_id}/delete", json={})).status_code == 403


# --- org deletion -----------------------------------------------------------


async def test_delete_org_cancels_billing_and_removes_everything(client, app, session_user, site):
    org_id = session_user["org_id"]
    await _populate(client, site["id"])
    async with app.state.sessionmaker() as db:
        org = await db.get(Org, org_id)
        org.stripe_customer_id, org.stripe_subscription_id = "cus_1", "sub_1"
        await db.commit()
    url = f"/api/v1/orgs/{org_id}/delete"
    preview = (await client.post(url, json={})).json()
    assert preview["will_delete"]["orgs"] == 1 and preview["will_delete"]["memberships"] == 1
    resp = await client.post(url, json={"confirm": preview["confirm_token"]})
    assert resp.status_code == 200, resp.text
    assert app.state.stripe.cancelled == ["sub_1"]
    assert await _count(app, Org) == 0
    assert await _count(app, Membership) == 0
    assert await _count(app, AuditLog) == 0
    assert len(app.state.stores.alters()) == 4
    assert await _count(app, User) == 1  # accounts are the user's, not the org's


async def test_stripe_failure_keeps_the_org(client, app, session_user):
    class Refusing(FakeStripe):
        async def cancel_subscription(self, subscription_id):
            raise RuntimeError("stripe down")

    app.state.stripe = Refusing()
    org_id = session_user["org_id"]
    async with app.state.sessionmaker() as db:
        (await db.get(Org, org_id)).stripe_subscription_id = "sub_x"
        await db.commit()
    url = f"/api/v1/orgs/{org_id}/delete"
    token = (await client.post(url, json={})).json()["confirm_token"]
    assert (await client.post(url, json={"confirm": token})).status_code == 502
    assert await _count(app, Org) == 1


# --- account deletion -------------------------------------------------------


async def test_account_delete_requires_owned_orgs_flag(client, app, session_user):
    resp = await client.post("/api/v1/account/delete", json={})
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["code"] == "owned_orgs"
    assert [o["id"] for o in detail["orgs"]] == [session_user["org_id"]]


async def test_account_delete_pseudonymises_and_ends_sessions(client, app, session_user):
    # A second org owned by someone else, where our user is a member.
    async with _anon(app) as other:
        other_me = await login(other, app, "boss@example.com")
        boss_org = other_me["orgs"][0]["id"]
        await add_member(other, boss_org, "owner@example.com", "member")
    body = {"delete_owned_orgs": True}
    token = (await client.post("/api/v1/account/delete", json=body)).json()["confirm_token"]
    resp = await client.post(
        "/api/v1/account/delete",
        json=body | {"confirm": token, "confirm_email": "Owner@Example.com "},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["deleted_orgs"] == [session_user["org_id"]]
    assert (await client.get("/auth/me")).status_code == 401
    assert await _count(app, User, User.email == "owner@example.com") == 0
    async with app.state.sessionmaker() as db:
        rows = (await db.scalars(select(AuditLog).where(AuditLog.org_id == boss_org))).all()
    assert all("owner@example.com" not in (r.actor + r.target) for r in rows)
    assert any(r.action == "user.deleted" for r in rows)


# --- export -----------------------------------------------------------------


async def test_export_json_leaves_out_secrets(client, app, session_user, site):
    await _populate(client, site["id"])
    org_id = session_user["org_id"]
    resp = await client.get(f"/api/v1/orgs/{org_id}/export", params={"analytics": "1"})
    assert resp.status_code == 200
    assert "attachment" in resp.headers["content-disposition"]
    data = resp.json()
    tables = data["tables"]
    assert tables["orgs"][0]["id"] == org_id
    assert tables["sites"][0]["id"] == site["id"]
    assert "hash" not in tables["api_keys"][0]
    assert tables["users"][0]["email"] == "owner@example.com"
    assert data["analytics"][site["id"]]["daily"][0]["family"] == "gptbot"
    assert await _count(app, AuditLog, AuditLog.action == "org.exported") == 1


async def test_export_zip(client, app, session_user, site):
    resp = await client.get(
        f"/api/v1/orgs/{session_user['org_id']}/export", params={"format": "zip"}
    )
    assert resp.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(resp.content))
    manifest = json.loads(zf.read("manifest.json"))
    assert "sites.json" in manifest["files"]
    assert json.loads(zf.read("sites.json"))[0]["id"] == site["id"]


# --- CLI --------------------------------------------------------------------


def test_cli_export_and_purge(tmp_path, monkeypatch):
    import asyncio

    from fencepost_control import cli
    from fencepost_control.config import get_settings

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'cli.db'}"
    monkeypatch.setenv("FENCEPOST_DATABASE_URL", db_url)
    for var in ("FENCEPOST_CLICKHOUSE_URL", "FENCEPOST_CLICKHOUSE_URL_EU",
                "FENCEPOST_CLICKHOUSE_URL_US", "FENCEPOST_STRIPE_SECRET_KEY"):
        monkeypatch.delenv(var, raising=False)
    get_settings.cache_clear()

    async def setup():
        engine = create_async_engine(db_url)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        from fencepost_control.db import make_sessionmaker

        async with make_sessionmaker(engine)() as db:
            org = Org(name="Acme")
            db.add(org)
            await db.flush()
            db.add(Site(id="site_cli", org_id=org.id, name="S", domains=[]))
            await db.commit()
            org_id = org.id
        await engine.dispose()
        return org_id

    try:
        org_id = asyncio.run(setup())
        out = tmp_path / "export.zip"
        assert cli.main(["admin", "export-org", org_id, "-o", str(out)]) == 0
        assert "sites.json" in zipfile.ZipFile(out).namelist()
        monkeypatch.setattr("builtins.input", lambda _prompt: "wrong")
        assert cli.main(["admin", "purge-site", "site_cli"]) == 1  # not confirmed
        assert cli.main(["admin", "purge-site", "site_cli", "--yes"]) == 0
        assert cli.main(["admin", "purge-site", "site_cli", "--yes"]) == 1  # gone
    finally:
        get_settings.cache_clear()
        os.environ.pop("FENCEPOST_DATABASE_URL", None)


async def test_a_confirm_token_works_once(client, app, site):
    """Analytics-only purge keeps the site, so the same token could be replayed."""
    url = f"/api/v1/sites/{site['id']}/purge"
    token = (await client.post(url, json={"scope": "analytics"})).json()["confirm_token"]
    first = await client.post(url, json={"scope": "analytics", "confirm": token})
    assert first.status_code == 200, first.text
    again = await client.post(url, json={"scope": "analytics", "confirm": token})
    assert again.status_code == 400


async def test_a_typo_in_the_typed_confirmation_does_not_burn_the_token(client, app, session_user):
    org_id = session_user["org_id"]
    body = {"delete_owned_orgs": True}
    token = (await client.post("/api/v1/account/delete", json=body)).json()["confirm_token"]
    typo = await client.post("/api/v1/account/delete",
                             json=body | {"confirm": token, "confirm_email": "nope@example.com"})
    assert typo.status_code == 400
    done = await client.post("/api/v1/account/delete",
                             json=body | {"confirm": token, "confirm_email": "owner@example.com"})
    assert done.status_code == 200, done.text
    assert org_id
