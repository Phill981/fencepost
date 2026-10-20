"""Data-subject requests by IP prefix (services/dsr.py; owner API + admin panel).

The ClickHouse stores are tests/chfake.TableStore: raw rows per table, the
SELECTs the service sends executed against them, lightweight DELETE applied.
"""

from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from fencepost_control.models import AdminAudit, AuditLog
from fencepost_control.services.dsr import PrefixError, normalize_prefix
from tests.chfake import TableStore, event
from tests.test_admin_panel import ADMIN, enrol_totp
from tests.test_dashboard_settings import user_client

EU = "http://ch-eu:8123/?database=fencepost"
US = "http://ch-us:8123/?database=fencepost"
T0 = datetime(2026, 10, 18, 12, 0, 0)
SUBJECT = "203.0.113.0/24"


@pytest.fixture
def settings(settings):
    return settings.model_copy(update={"admin_emails": ADMIN, "broadcast_worker": False})


def test_prefix_normalisation_matches_what_decide_stores():
    assert normalize_prefix(" 203.0.113.77 ") == SUBJECT
    assert normalize_prefix("203.0.113.9/24") == SUBJECT
    assert normalize_prefix("::ffff:203.0.113.5") == SUBJECT
    assert normalize_prefix("2001:DB8:1:2::5") == "2001:db8:1::/48"
    assert normalize_prefix("2001:db8:1::/48") == "2001:db8:1::/48"
    for bad in ("", "nope", "203.0.113.0/16", "2001:db8::/64", "999.1.1.1"):
        with pytest.raises(PrefixError):
            normalize_prefix(bad)


def _ledger(rid: str, site: str) -> dict:
    return {"ts": T0, "site_id": site, "request_id": rid, "outcome": "charged"}


def _rows(site: str) -> dict[str, list[dict]]:
    """Two requests from the subject's /24, one from elsewhere, one on another site."""
    return {
        "events": [
            event(T0, site_id=site, request_id="r1", ip_prefix=SUBJECT),
            event(T0 + timedelta(hours=2), site_id=site, request_id="r2", ip_prefix=SUBJECT),
            event(T0, site_id=site, request_id="r3", ip_prefix="198.51.100.0/24"),
            event(T0, site_id="site_other", request_id="r4", ip_prefix=SUBJECT),
        ],
        "crawl_ledger": [_ledger("r1", site), _ledger("r3", site), _ledger("r4", "site_other")],
        "features": [{"ts": T0, "site_id": site, "request_id": "r2"}],
    }


@pytest.fixture
def stores(app):
    """EU + US stores; tests fill them once the site ids are known."""
    app.state.settings.clickhouse_url = EU
    app.state.settings.clickhouse_url_us = US
    hosts = {"ch-eu": TableStore({}), "ch-us": TableStore({})}
    app.state.clickhouse_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: hosts[r.url.host](r))
    )
    return hosts


async def _search(client, org_id: str, **body) -> httpx.Response:
    return await client.post(f"/api/v1/orgs/{org_id}/ip-prefix/search", json=body)


async def test_search_counts_then_typed_confirmation_deletes(
    app, client, session_user, site, stores
):
    org_id = session_user["org_id"]
    stores["ch-eu"].tables.update(_rows(site["id"]))
    found = await _search(client, org_id, prefix="203.0.113.200")
    assert found.status_code == 200, found.text
    body = found.json()
    assert body["prefix"] == SUBJECT and body["confirm_text"] == SUBJECT
    assert body["stores_configured"] is True
    assert body["totals"] == {"events": 2, "crawl_ledger": 1, "features": 1}
    (only,) = body["sites"]
    assert only["region"] == "eu" and only["first_seen"].startswith("2026-10-18 12:00")
    assert only["last_seen"].startswith("2026-10-18 14:00")
    # The dry run changed nothing.
    assert len(stores["ch-eu"].tables["events"]) == 4

    url = f"/api/v1/orgs/{org_id}/ip-prefix/delete"
    token = body["confirm_token"]
    wrong = await client.post(url, json={"prefix": SUBJECT, "confirm": token,
                                         "confirm_text": "203.0.113.0"})
    assert wrong.status_code == 400 and wrong.json()["code"] == "confirm_prefix"
    other = await client.post(url, json={"prefix": "198.51.100.1", "confirm": token,
                                         "confirm_text": "198.51.100.0/24"})
    assert other.status_code == 400  # the token belongs to the searched prefix
    done = await client.post(url, json={"prefix": SUBJECT, "confirm": token,
                                        "confirm_text": SUBJECT})
    assert done.status_code == 200, done.text
    receipt = done.json()
    assert receipt["format"] == "fencepost-ip-prefix-deletion/1"
    assert receipt["scope"] == "org" and receipt["requested_by"] == "owner@example.com"
    assert receipt["totals"] == {"events": 2, "crawl_ledger": 1, "features": 1}
    assert receipt["receipt_id"].startswith("dsr_")

    tables = stores["ch-eu"].tables
    assert [e["request_id"] for e in tables["events"]] == ["r3", "r4"]
    assert [r["request_id"] for r in tables["crawl_ledger"]] == ["r3", "r4"]
    assert tables["features"] == []
    deletes = [q for q in stores["ch-eu"].queries if q.startswith("DELETE")]
    assert [q.split()[2] for q in deletes] == ["crawl_ledger", "features", "events"]
    assert stores["ch-us"].queries == []

    async with app.state.sessionmaker() as db:
        entry = await db.scalar(
            select(AuditLog).where(AuditLog.action == "data.ip_prefix_deleted")
        )
    assert entry.diff_json["receipt_id"] == receipt["receipt_id"]

    again = (await _search(client, org_id, prefix=SUBJECT)).json()
    assert again["totals"] == {"events": 0, "crawl_ledger": 0, "features": 0}


async def test_each_site_only_in_its_own_region(client, session_user, site, stores):
    org_id = session_user["org_id"]
    us = (
        await client.post(f"/api/v1/orgs/{org_id}/sites",
                          json={"name": "US", "domains": [], "data_region": "us"})
    ).json()
    stores["ch-eu"].tables.update(_rows(site["id"]))
    stores["ch-us"].tables.update(_rows(us["id"]))
    one = (await _search(client, org_id, prefix=SUBJECT, site_id=us["id"])).json()
    assert [s["site_id"] for s in one["sites"]] == [us["id"]]
    assert one["sites"][0]["region"] == "us"
    assert stores["ch-eu"].queries == []
    done = await client.post(
        f"/api/v1/orgs/{org_id}/ip-prefix/delete",
        json={"prefix": SUBJECT, "site_id": us["id"], "confirm": one["confirm_token"],
              "confirm_text": SUBJECT},
    )
    assert done.json()["scope"] == "site"
    assert len(stores["ch-eu"].tables["events"]) == 4  # the EU site was not touched
    assert len(stores["ch-us"].tables["events"]) == 2

    both = (await _search(client, org_id, prefix=SUBJECT)).json()
    assert {s["region"]: s["events"] for s in both["sites"]} == {"eu": 2, "us": 0}
    foreign = await _search(client, org_id, prefix=SUBJECT, site_id="site_nope")
    assert foreign.status_code == 404


async def test_without_clickhouse_it_says_so(client, session_user, site):
    org_id = session_user["org_id"]
    found = (await _search(client, org_id, prefix=SUBJECT)).json()
    assert found["stores_configured"] is False
    assert found["sites"][0]["store"] == "not_configured"
    assert found["unsearched_sites"] == [site["id"]]
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/ip-prefix/delete",
        json={"prefix": SUBJECT, "confirm": found["confirm_token"], "confirm_text": SUBJECT},
    )
    assert resp.status_code == 409 and resp.json()["code"] == "dsr_no_store"


async def test_missing_linked_tables_are_absent(client, session_user, site, stores):
    rows = _rows(site["id"])
    stores["ch-eu"].tables["events"] = rows["events"]
    found = (await _search(client, session_user["org_id"], prefix=SUBJECT)).json()
    assert found["sites"][0]["crawl_ledger"] == "absent"
    assert found["totals"]["crawl_ledger"] == 0


async def test_only_owners_and_bad_prefixes_are_refused(app, client, session_user, site):
    org_id = session_user["org_id"]
    bad = await _search(client, org_id, prefix="203.0.113.0/16")
    assert bad.status_code == 422 and bad.json()["code"] == "ip_prefix_length"
    await client.post(f"/api/v1/orgs/{org_id}/members",
                      json={"email": "admin@example.com", "role": "admin"})
    async with user_client(app, "admin@example.com") as admin:
        assert (await _search(admin, org_id, prefix=SUBJECT)).status_code == 403


async def test_admin_panel_runs_the_same_request(app, client, session_user, site, stores):
    org_id = session_user["org_id"]
    stores["ch-eu"].tables.update(_rows(site["id"]))
    async with user_client(app, ADMIN) as op:
        await enrol_totp(op)
        base = f"/admin/v1/orgs/{org_id}/ip-prefix"
        found = (await op.post(f"{base}/search", json={"prefix": SUBJECT})).json()
        assert found["totals"]["events"] == 2
        done = await op.post(f"{base}/delete", json={
            "prefix": SUBJECT, "confirm": found["confirm_token"], "confirm_text": SUBJECT})
        assert done.status_code == 200, done.text
        assert done.json()["requested_by"] == ADMIN
    async with app.state.sessionmaker() as db:
        rec = await db.scalar(
            select(AdminAudit).where(AdminAudit.action == "org.ip_prefix_deleted")
        )
        org_entry = await db.scalar(
            select(AuditLog).where(AuditLog.action == "data.ip_prefix_deleted")
        )
    assert rec.after_json["prefix"] == SUBJECT and org_entry.actor == ADMIN
