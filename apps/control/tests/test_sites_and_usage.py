from datetime import timedelta

from fencepost_control.db import utcnow
from tests.conftest import INTERNAL


async def test_site_crud(client, session_user):
    org_id = session_user["org_id"]
    created = await client.post(
        f"/api/v1/orgs/{org_id}/sites",
        json={"name": "Blog", "domains": ["blog.example.com"], "default_mode": "enforce"},
    )
    assert created.status_code == 201
    site = created.json()
    assert site["id"].startswith("site_")
    assert site["default_mode"] == "enforce"
    assert site["status"] == "active"

    patched = await client.patch(f"/api/v1/sites/{site['id']}", json={"name": "Blog v2"})
    assert patched.json()["name"] == "Blog v2"

    listed = await client.get(f"/api/v1/orgs/{org_id}/sites")
    assert len(listed.json()) == 1

    deleted = await client.delete(f"/api/v1/sites/{site['id']}")
    assert deleted.status_code == 204
    assert (await client.get(f"/api/v1/sites/{site['id']}")).status_code == 404


async def test_free_plan_site_limit_enforced(client, app, session_user):
    org_id = session_user["org_id"]
    # drop the org to the free plan (1 site)
    from fencepost_control.models import Org

    async with app.state.sessionmaker() as s:
        org = await s.get(Org, org_id)
        org.plan = "free"
        org.trial_ends_at = None
        await s.commit()

    first = await client.post(f"/api/v1/orgs/{org_id}/sites", json={"name": "One"})
    assert first.status_code == 201
    second = await client.post(f"/api/v1/orgs/{org_id}/sites", json={"name": "Two"})
    assert second.status_code == 402
    assert "Upgrade" in second.json()["detail"]


async def test_usage_ingest_upserts_and_dashboard_reads(client, site):
    hour = utcnow().replace(minute=0, second=0, microsecond=0)
    payload = {
        "site_id": site["id"],
        "hour": hour.isoformat(),
        "decisions": 100,
        "fastpath": 80,
        "blocked": 10,
        "limited": 5,
        "cached": 5,
    }
    r1 = await client.post("/internal/v1/usage", json=[payload], headers=INTERNAL)
    assert r1.status_code == 200
    # second batch for the same hour accumulates
    r2 = await client.post("/internal/v1/usage", json=payload, headers=INTERNAL)
    assert r2.status_code == 200

    usage = await client.get(f"/api/v1/sites/{site['id']}/usage")
    rows = usage.json()
    assert len(rows) == 1
    assert rows[0]["decisions"] == 200
    assert rows[0]["blocked"] == 20

    # time filters
    filtered = await client.get(
        f"/api/v1/sites/{site['id']}/usage",
        params={"from": (hour + timedelta(hours=1)).isoformat()},
    )
    assert filtered.json() == []


async def test_usage_ingest_rejects_unknown_site(client):
    hour = utcnow().replace(minute=0, second=0, microsecond=0)
    resp = await client.post(
        "/internal/v1/usage",
        json=[{"site_id": "site_ghost", "hour": hour.isoformat(), "decisions": 1}],
        headers=INTERNAL,
    )
    assert resp.status_code == 400


async def test_allowlist_crud(client, site):
    sid = site["id"]
    created = await client.post(
        f"/api/v1/sites/{sid}/allowlist",
        json={"kind": "ua", "value": "UptimeRobot", "note": "synthetic monitoring"},
    )
    assert created.status_code == 201
    entry = created.json()

    listed = await client.get(f"/api/v1/sites/{sid}/allowlist")
    assert [e["value"] for e in listed.json()] == ["UptimeRobot"]

    deleted = await client.delete(f"/api/v1/sites/{sid}/allowlist/{entry['id']}")
    assert deleted.status_code == 204
    assert (await client.get(f"/api/v1/sites/{sid}/allowlist")).json() == []


async def test_bot_families_catalog_readonly(client, session_user):
    resp = await client.get("/api/v1/bot-families")
    assert resp.status_code == 200
    families = {f["id"]: f for f in resp.json()}
    assert "gptbot" in families
    assert families["gptbot"]["purpose"] == "ai_training"
    one = await client.get("/api/v1/bot-families/claudebot")
    assert one.status_code == 200
    assert one.json()["operator"] == "Anthropic"


async def test_customers_cannot_lift_a_billing_suspension(client, app, site):
    from fencepost_control.models import Site

    async with app.state.sessionmaker() as s:
        row = await s.get(Site, site["id"])
        row.status = "suspended"  # what a lapsed grace period does (services/jobs.py)
        await s.commit()
    for status in ("active", "suspended", None):
        resp = await client.patch(f"/api/v1/sites/{site['id']}", json={"status": status})
        assert resp.status_code == 422, resp.text
        assert resp.json()["code"] == "site_status_readonly"
    async with app.state.sessionmaker() as s:
        assert (await s.get(Site, site["id"])).status == "suspended"
    renamed = await client.patch(f"/api/v1/sites/{site['id']}", json={"name": "Renamed"})
    assert renamed.status_code == 200 and renamed.json()["status"] == "suspended"
