"""Data residency: every site is read only from its own region's ClickHouse.

Covers per-region client selection (settings + `_clickhouse`), single-site
dashboard reads hitting only the site's store, the multi-region portfolio
merge (each store asked only about its own sites), the immutability rule for
a site's region (keys seen by decide / events stored / store unreachable),
region on site creation and on the entitlements endpoint (→ license JWT), and
per-region background scans.
"""

import re
from datetime import datetime

import httpx
import pytest
from sqlalchemy import select, update

from fencepost_control.config import Settings
from fencepost_control.models import Org, Site
from fencepost_control.services import regions as rg
from fencepost_control.services.clickhouse import ClickHouse, RegionalClickHouse, clients_for
from fencepost_control.services.lowconf import scan_low_confidence

from .conftest import INTERNAL
from .test_portfolio import _make_app, _site_ids

EU_URL = "http://fp:pw@ch-eu:8123"
US_URL = "http://fp:pw@ch-us:8123"


def _sites_param(params: dict) -> list[str]:
    if "param_sites" in params:
        return re.findall(r"'((?:[^'\\]|\\.)*)'", params["param_sites"])
    return [params["param_site"]] if "param_site" in params else []


class RegionStores:
    """One fake ClickHouse per host. ``events[host]`` = site ids with rows there.

    Every store answers the same shapes, but with a host-specific count, so a
    response read from the wrong store is visible in the numbers.
    """

    COUNTS = {"ch-eu": 100, "ch-us": 7}

    def __init__(self, events: dict[str, set[str]], fail: set[str] = frozenset()):
        self.events = events
        self.fail = set(fail)
        self.calls: list[tuple[str, str, list[str]]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        sql = request.content.decode()
        sites = _sites_param(dict(request.url.params))
        self.calls.append((host, sql, sites))
        if host in self.fail:
            return httpx.Response(500, text="boom")
        owned = [s for s in sites if s in self.events.get(host, set())]
        c = self.COUNTS.get(host, 1)
        if "SELECT 1 AS present" in sql:
            data = [{"present": 1}] if owned else []
        elif "GROUP BY site_id, family, verified, low_score, verdict" in sql:
            data = [
                {"site_id": s, "family": "", "verified": 0, "low_score": 1, "verdict": "allow",
                 "c": c, "last_ts": "2026-10-14 11:00:00"}
                for s in owned
            ]
        else:
            data = []
        return httpx.Response(200, json={"data": data})

    def hosts_for(self, site_id: str) -> set[str]:
        return {host for host, _, sites in self.calls if site_id in sites}


# --------------------------------------------------------------------------
# Settings + client selection
# --------------------------------------------------------------------------

def _settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_single_legacy_url_is_the_eu_store():
    assert _settings(clickhouse_url=EU_URL).clickhouse_urls() == {"eu": EU_URL}
    assert _settings().clickhouse_urls() == {}


def test_per_region_urls():
    s = _settings(
        clickhouse_url="http://legacy", clickhouse_url_eu=EU_URL, clickhouse_url_us=US_URL
    )
    assert s.clickhouse_urls() == {"eu": EU_URL, "us": US_URL}
    # us alone: eu sites have no store (demo), they are never read from us.
    assert _settings(clickhouse_url_us=US_URL).clickhouse_urls() == {"us": US_URL}


async def test_regional_client_refuses_unscoped_queries():
    async def resolve(ids):
        return {}

    ch = RegionalClickHouse({"eu": ClickHouse(EU_URL)}, resolve)
    with pytest.raises(ValueError):
        await ch.rows("SELECT count() FROM events FORMAT JSON")


async def test_regional_client_skips_sites_without_a_store():
    stores = RegionStores({"ch-eu": {"a", "b"}})
    client = httpx.AsyncClient(transport=httpx.MockTransport(stores))

    async def resolve(ids):
        return {"a": "eu", "b": "us"}

    ch = RegionalClickHouse(clients_for({"eu": EU_URL}, client=client), resolve)
    rows = await ch.rows_for(
        ["a", "b"],
        "SELECT site_id, family, verified, low_score, verdict, c FROM events "
        "GROUP BY site_id, family, verified, low_score, verdict FORMAT JSON",
        lambda ids: {"sites": "[" + ",".join(f"'{i}'" for i in ids) + "]"},
    )
    # b is a us site and us has no store: it reads as empty, never from eu.
    assert [r["site_id"] for r in rows] == ["a"]
    assert stores.hosts_for("b") == set()
    await client.aclose()


# --------------------------------------------------------------------------
# Dashboard reads (lab mode)
# --------------------------------------------------------------------------

@pytest.fixture
async def lab():
    application, engine = await _make_app(open_dashboard=True, seed=True)
    ids = await _site_ids(application)
    async with application.state.sessionmaker() as session:
        await session.execute(update(Site).where(Site.id == ids[1]).values(data_region="us"))
        await session.commit()
    stores = RegionStores({"ch-eu": set(ids), "ch-us": set(ids)})  # both answer for any id
    application.state.settings.clickhouse_url = EU_URL
    application.state.settings.clickhouse_url_us = US_URL
    client = httpx.AsyncClient(transport=httpx.MockTransport(stores))
    application.state.clickhouse_client = client
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c, application, stores, ids
    await client.aclose()
    await engine.dispose()


async def test_us_site_stats_read_only_from_us_store(lab):
    c, _, stores, ids = lab
    us_site, eu_site = ids[1], ids[0]
    for path in ("/api/v1/stats/overview", "/api/v1/stats/verdicts", "/api/v1/traffic"):
        resp = await c.get(path, params={"site": us_site})
        assert resp.status_code == 200, resp.text
    assert stores.calls, "no ClickHouse query was made"
    assert {host for host, _, _ in stores.calls} == {"ch-us"}

    stores.calls.clear()
    assert (await c.get("/api/v1/stats/overview", params={"site": eu_site})).status_code == 200
    assert {host for host, _, _ in stores.calls} == {"ch-eu"}


async def test_us_site_without_us_store_never_reads_eu(lab):
    c, application, stores, ids = lab
    application.state.settings.clickhouse_url_us = None
    resp = await c.get("/api/v1/stats/overview", params={"site": ids[1]})
    assert resp.status_code == 200
    assert stores.calls == []  # demo payload; the eu store was not asked


async def test_portfolio_merges_regions_each_store_only_its_sites(lab, monkeypatch):
    c, _, stores, ids = lab
    resp = await c.get("/api/v1/portfolio", params={"range": "24h"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body.get("demo") is not True
    us_site = ids[1]
    for host, _, sites in stores.calls:
        if host == "ch-us":
            assert set(sites) <= {us_site}
        else:
            assert us_site not in sites
    by_id = {s["id"]: s for s in body["sites"]}
    # The us site's numbers come from the us store (7), the others from eu (100).
    assert by_id[us_site]["requests"] == RegionStores.COUNTS["ch-us"]
    for sid in ids:
        if sid != us_site:
            assert by_id[sid]["requests"] == RegionStores.COUNTS["ch-eu"]
    assert body["totals"]["requests"] == 7 + 100 * (len(ids) - 1)


async def test_site_region_endpoint_reports_lock_from_stored_events(lab):
    c, _, stores, ids = lab
    stores.events = {"ch-eu": set(), "ch-us": set()}
    body = (await c.get("/api/v1/site/region", params={"site": ids[2]})).json()
    assert body["region"] == "eu" and body["editable"] is True
    assert {r["id"]: r["available"] for r in body["regions"]} == {"eu": True, "us": True}

    stores.events["ch-eu"] = {ids[2]}
    body = (await c.get("/api/v1/site/region", params={"site": ids[2]})).json()
    assert body["editable"] is False and body["lockedReason"] == rg.LOCK_EVENTS
    resp = await c.put("/api/v1/site/region", params={"site": ids[2]}, json={"region": "us"})
    assert resp.status_code == 409
    assert resp.json()["detail"] == rg.LOCK_EVENTS


async def test_site_region_change_allowed_while_empty_and_fails_closed(lab):
    c, application, stores, ids = lab
    site = ids[3]
    stores.events = {"ch-eu": set(), "ch-us": set()}
    # The seeded lab keys have never been seen by decide for this site.
    resp = await c.put("/api/v1/site/region", params={"site": site}, json={"region": "us"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["region"] == "us"
    async with application.state.sessionmaker() as session:
        assert (await session.get(Site, site)).data_region == "us"

    stores.fail = {"ch-us"}  # a store that cannot answer → refuse (fail closed)
    resp = await c.put("/api/v1/site/region", params={"site": site}, json={"region": "eu"})
    assert resp.status_code == 409
    assert resp.json()["detail"] == rg.LOCK_UNKNOWN

    resp = await c.put("/api/v1/site/region", params={"site": site}, json={"region": "mars"})
    assert resp.status_code == 422


# --------------------------------------------------------------------------
# Sites API, entitlements (session auth)
# --------------------------------------------------------------------------

async def test_site_created_in_org_default_region_and_validated(client, session_user, app):
    org_id = session_user["org_id"]
    sites = f"/api/v1/orgs/{org_id}/sites"
    resp = await client.post(sites, json={"name": "A"})
    assert resp.json()["data_region"] == "eu"

    resp = await client.patch(f"/api/v1/orgs/{org_id}", json={"region": "US"})
    assert resp.status_code == 200 and resp.json()["region"] == "us"
    resp = await client.post(sites, json={"name": "B"})
    assert resp.json()["data_region"] == "us"
    resp = await client.post(sites, json={"name": "C", "data_region": "eu"})
    assert resp.json()["data_region"] == "eu"

    resp = await client.post(sites, json={"name": "D", "data_region": "mars"})
    assert resp.status_code == 422
    resp = await client.patch(f"/api/v1/orgs/{org_id}", json={"region": "mars"})
    assert resp.status_code == 422

    # A deployment with an eu store only cannot place a site in us.
    app.state.settings.clickhouse_url = EU_URL
    resp = await client.post(sites, json={"name": "E", "data_region": "us"})
    assert resp.status_code == 422
    assert "not available" in resp.json()["detail"]


async def test_entitlements_carry_region_and_first_license_locks_it(client, site, app):
    resp = await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "live"})
    assert resp.status_code == 201, resp.text
    secret = resp.json()["secret"]

    # Before the key is used the region may change (no store configured: dev).
    resp = await client.patch(f"/api/v1/sites/{site['id']}", json={"data_region": "us"})
    assert resp.status_code == 200 and resp.json()["data_region"] == "us"

    ent = await client.get(
        "/internal/v1/entitlements", headers=INTERNAL | {"X-Fencepost-Key": secret}
    )
    assert ent.status_code == 200
    assert ent.json()["region"] == "us"  # decide signs this into the license JWT

    # The key was seen: a license naming "us" exists → the region is fixed.
    resp = await client.patch(f"/api/v1/sites/{site['id']}", json={"data_region": "eu"})
    assert resp.status_code == 409
    assert resp.json()["detail"] == rg.LOCK_LICENSED
    # Re-stating the current region is a harmless no-op, and other fields still update.
    resp = await client.patch(
        f"/api/v1/sites/{site['id']}", json={"data_region": "us", "name": "Renamed"}
    )
    assert resp.status_code == 200 and resp.json()["name"] == "Renamed"
    view = (await client.get("/api/v1/site/region", params={"site": site["id"]})).json()
    assert view["editable"] is False and view["lockedReason"] == rg.LOCK_LICENSED


async def test_entitlements_default_region_for_legacy_rows(client, site, app):
    resp = await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "live"})
    secret = resp.json()["secret"]
    async with app.state.sessionmaker() as session:
        await session.execute(update(Site).where(Site.id == site["id"]).values(data_region=""))
        await session.commit()
    ent = await client.get(
        "/internal/v1/entitlements", headers=INTERNAL | {"X-Fencepost-Key": secret}
    )
    assert ent.json()["region"] == "eu"


async def test_org_default_region_endpoint(client, site, app):
    resp = await client.put(
        "/api/v1/org/region", params={"site": site["id"]}, json={"region": "us"}
    )
    assert resp.status_code == 200 and resp.json() == {"orgDefault": "us"}
    async with app.state.sessionmaker() as session:
        org = await session.get(Org, site["org_id"])
        assert org.region == "us"
        # Existing sites keep their region.
        assert (await session.get(Site, site["id"])).data_region == "eu"


# --------------------------------------------------------------------------
# Background scans run per region
# --------------------------------------------------------------------------

async def test_scans_only_touch_sites_of_their_region(lab):
    _, application, stores, ids = lab
    client = application.state.clickhouse_client
    stores.calls.clear()
    us_ch = ClickHouse(US_URL, client=client)
    async with application.state.sessionmaker() as session:
        await scan_low_confidence(
            session, us_ch, application.state.emailer, application.state.settings,
            datetime(2026, 10, 14, 12), region="us",
        )
        queried = {s for _, _, sites in stores.calls for s in sites}
        assert queried == {ids[1]}

        stores.calls.clear()
        eu_ch = ClickHouse(EU_URL, client=client)
        await scan_low_confidence(
            session, eu_ch, application.state.emailer, application.state.settings,
            datetime(2026, 10, 14, 12), region="eu",
        )
        queried = {s for _, _, sites in stores.calls for s in sites}
        active = (await session.scalars(select(Site.id).where(Site.status == "active"))).all()
        assert ids[1] not in queried
        assert queried == set(active) - {ids[1]}
