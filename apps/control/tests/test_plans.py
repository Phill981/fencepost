"""Plan catalogue + feature gating (services/plans.py, api/deps.require_feature).

Every gated endpoint is exercised on every tier: the lowest plan that has the
feature passes, the one below gets 402 with the shared ``plan_required``
detail (feature, current plan, required plan, upgrade URL into Billing). Also
covers the free plan's second guard (decide is served a monitor-only policy),
the legacy ``scale`` id, overage maths and the catalogue the dashboard embeds.
"""

import json
from pathlib import Path

import pytest

from fencepost_control.db import utcnow
from fencepost_control.models import Org
from fencepost_control.services import plans

from .conftest import INTERNAL

TIERS = ("free", "starter", "growth", "agency")
CATALOG_JSON = (
    Path(__file__).resolve().parents[3] / "apps/dashboard/src/lib/plans/catalog.json"
)

ENFORCE = {"default_mode": "enforce"}
ROUTE_ENFORCE = {"routes": [{"pattern": "/blog/*", "mode": "enforce", "actions": {}}]}
CHARGE = {
    "default_actions": {"ai_training": "charge"},
    "charge": {"default_price_usd": 0.01},
}


async def set_plan(app, org_id: str, plan: str) -> None:
    async with app.state.sessionmaker() as s:
        org = await s.get(Org, org_id)
        org.plan = plan
        org.trial_ends_at = None
        await s.commit()


def assert_gate(resp, feature: str, plan: str) -> None:
    assert resp.status_code == 402, resp.text
    detail = resp.json()["detail"]
    needed = plans.required_plan(feature)
    assert detail["error"] == "plan_required"
    assert detail["feature"] == feature
    assert detail["plan"] == plan
    assert detail["required_plan"] == needed
    assert detail["upgrade_url"] == f"/billing?checkout={needed}"
    assert needed.capitalize() in detail["message"]


# --------------------------------------------------------------------------
# Catalogue
# --------------------------------------------------------------------------


def test_catalogue_numbers_and_order():
    assert list(plans.PLANS) == list(TIERS)
    assert plans.PAID_PLANS == ("starter", "growth", "agency")
    assert [plans.PLANS[p].price_eur for p in TIERS] == [0, 29, 149, 399]
    assert [plans.PLANS[p].included_decisions for p in TIERS] == [
        50_000, 500_000, 5_000_000, 15_000_000
    ]
    assert plans.PLANS["agency"].price_from and plans.PLANS["agency"].max_sites is None
    assert plans.PLANS["free"].max_sites == 1
    assert plans.OVERAGE_CENTS_PER_1M == 1_200
    assert plans.PAY_PER_CRAWL_COMMISSION_PCT == 15
    assert plans.TRIAL_PLAN == "growth"


def test_feature_matrix_is_monotonic():
    expected = {
        "free": set(),
        "starter": {"enforce", "analytics_export", "alerts"},
        "growth": {"enforce", "analytics_export", "alerts", "pay_per_crawl", "benchmarks"},
        "agency": set(plans.FEATURES),
    }
    for plan in TIERS:
        assert {k for k, v in plans.entitlements(plan).items() if v} == expected[plan]


def test_legacy_scale_is_agency():
    assert plans.normalize_plan("scale") == "agency"
    assert plans.normalize_plan("nonsense") == "free"
    assert plans.normalize_plan(None) == "free"
    assert plans.plan_allows("scale", "white_label")
    assert plans.lookup_key("scale") == "fencepost_agency_monthly"
    assert plans.plan_for_lookup_key("fencepost_scale_monthly") == "agency"
    assert plans.plan_rank("scale") == plans.plan_rank("agency")


def test_overage_is_pro_rated_and_never_on_free():
    assert plans.overage_cost_cents("starter", 500_000) == 0
    assert plans.overage_cost_cents("starter", 1_500_000) == 1_200  # 1M over
    assert plans.overage_cost_cents("starter", 750_000) == 300  # 250k over -> 3 EUR
    assert plans.overage_cost_cents("starter", 500_001) == 1  # ceil to the cent
    assert plans.overage_cost_cents("free", 10_000_000) == 0
    assert plans.overage_cost_cents("scale", 16_000_000) == 1_200


def test_monitor_only_and_policy_features():
    compiled = {"default_mode": "enforce", "routes": [
        {"pattern": "/a", "mode": "enforce", "actions": {}},
        {"pattern": "/b", "mode": "monitor", "actions": {}},
    ]}
    out = plans.monitor_only(compiled)
    assert out["default_mode"] == "monitor"
    assert {r["mode"] for r in out["routes"]} == {"monitor"}
    assert compiled["default_mode"] == "enforce"  # not mutated
    assert plans.policy_features({}) == set()
    assert plans.policy_features(ENFORCE) == {"enforce"}
    assert plans.policy_features(ROUTE_ENFORCE) == {"enforce"}
    assert plans.policy_features(CHARGE) == {"pay_per_crawl"}


def test_dashboard_catalog_json_matches():
    """The marketing pages embed this file at build time; it must not drift."""
    want = plans.catalog()
    have = json.loads(CATALOG_JSON.read_text(encoding="utf-8"))
    assert have == want, (
        "apps/dashboard/src/lib/plans/catalog.json is stale: run "
        "`uv run python -m fencepost_control.services.plans > "
        "../dashboard/src/lib/plans/catalog.json` in apps/control"
    )


# --------------------------------------------------------------------------
# API surfaces of the matrix
# --------------------------------------------------------------------------


async def test_plan_endpoint_and_me_expose_the_matrix(client, app, session_user, site):
    me = (await client.get("/auth/me")).json()
    assert me["orgs"][0]["features"] == plans.entitlements("growth")
    body = (await client.get(f"/api/v1/plan?site={site['id']}")).json()
    assert body["planId"] == "growth" and body["features"] == plans.entitlements("growth")
    assert [p["id"] for p in body["plans"]] == list(TIERS)
    assert body["overagePer1mCents"] == 1_200 and body["commissionPct"] == 15
    assert body["upgradeUrls"]["agency"] == "/billing?checkout=agency"
    billing = (await client.get(f"/api/v1/billing?site={site['id']}")).json()
    assert billing["features"] == plans.entitlements("growth")
    assert billing["overagePer1mCents"] == 1_200
    listed = (await client.get("/api/v1/billing/plans")).json()
    assert listed["agency"]["price_from"] is True and listed["commission_pct"] == 15


async def test_legacy_scale_row_reads_as_agency(client, app, session_user, site):
    await set_plan(app, session_user["org_id"], "scale")
    billing = (await client.get(f"/api/v1/billing?site={site['id']}")).json()
    assert billing["planId"] == "agency" and billing["plan"] == "Agency"
    me = (await client.get("/auth/me")).json()
    assert me["orgs"][0]["plan"] == "agency"
    assert (await client.get(f"/api/v1/portfolio?site={site['id']}")).status_code == 200


# --------------------------------------------------------------------------
# Gates, tier by tier
# --------------------------------------------------------------------------


def _calls(site_id: str):
    """(feature, request) per gated endpoint; each returns the response."""
    q = f"?site={site_id}"
    month = utcnow().strftime("%Y-%m")
    return [
        ("enforce", lambda c: c.put(f"/api/v1/policy{q}", json=ENFORCE)),
        ("enforce", lambda c: c.put(f"/api/v1/policy{q}", json=ROUTE_ENFORCE)),
        ("enforce", lambda c: c.post(f"/api/v1/sites/{site_id}/policy/compile", json=ENFORCE)),
        ("enforce", lambda c: c.patch(f"/api/v1/sites/{site_id}",
                                      json={"default_mode": "enforce"})),
        ("analytics_export", lambda c: c.get(f"/api/v1/export/human-traffic{q}")),
        ("alerts", lambda c: c.post(f"/api/v1/alerts/destinations{q}",
                                    json={"kind": "email", "target": "ops@example.com"})),
        ("alerts", lambda c: c.post(f"/api/v1/alerts/rules{q}",
                                    json={"kind": "spike", "threshold": 3})),
        ("pay_per_crawl", lambda c: c.put(f"/api/v1/policy{q}", json=CHARGE)),
        ("pay_per_crawl", lambda c: c.get(f"/api/v1/monetize{q}")),
        ("pay_per_crawl", lambda c: c.get(f"/api/v1/monetize/statements{q}")),
        ("pay_per_crawl", lambda c: c.get(f"/api/v1/monetize/statements/{month}/openai{q}")),
        ("pay_per_crawl", lambda c: c.get(
            f"/api/v1/monetize/statements/{month}/openai/export{q}&format=pdf")),
        ("benchmarks", lambda c: c.get(f"/api/v1/benchmarks{q}")),
        ("benchmarks", lambda c: c.get(f"/api/v1/recommendations{q}")),
        ("portfolio", lambda c: c.get(f"/api/v1/portfolio{q}")),
        ("white_label", lambda c: c.put(f"/api/v1/whitelabel{q}", json={"displayName": "A"})),
        ("white_label", lambda c: c.get("/api/v1/whitelabel/report",
                                        params={"sites": site_id})),
    ]


@pytest.mark.parametrize("plan", TIERS)
async def test_every_gate_on_every_tier(client, app, session_user, site, plan):
    await set_plan(app, session_user["org_id"], plan)
    for feature, call in _calls(site["id"]):
        resp = await call(client)
        if plans.plan_allows(plan, feature):
            # Past the gate: whatever the endpoint answers, it is not the plan gate.
            assert resp.status_code != 402, (plan, feature, resp.text)
        else:
            assert_gate(resp, feature, plan)


async def test_free_keeps_monitor_mode_policies_and_one_site(client, app, session_user, site):
    await set_plan(app, session_user["org_id"], "free")
    ok = await client.put(f"/api/v1/policy?site={site['id']}",
                          json={"default_mode": "monitor",
                                "default_actions": {"ai_training": "block"}})
    assert ok.status_code == 200, ok.text
    second = await client.post(f"/api/v1/orgs/{session_user['org_id']}/sites",
                               json={"name": "Two", "domains": ["two.example"]})
    assert second.status_code == 402 and "Upgrade" in second.json()["detail"]
    enforce_site = await client.post(f"/api/v1/orgs/{session_user['org_id']}/sites",
                                     json={"name": "E", "default_mode": "enforce"})
    assert_gate(enforce_site, "enforce", "free")


async def test_decide_gets_monitor_only_policy_after_downgrade(client, app, session_user, site):
    resp = await client.put(f"/api/v1/policy?site={site['id']}", json=ROUTE_ENFORCE | ENFORCE)
    assert resp.status_code == 200, resp.text
    served = (await client.get(f"/internal/v1/policies/{site['id']}", headers=INTERNAL)).json()
    assert served["default_mode"] == "enforce"  # growth trial: enforced as published

    await set_plan(app, session_user["org_id"], "free")
    served = (await client.get(f"/internal/v1/policies/{site['id']}", headers=INTERNAL)).json()
    assert served["default_mode"] == "monitor"
    assert {r["mode"] for r in served["routes"]} == {"monitor"}
    # The stored policy is untouched: upgrading again restores enforcement.
    await set_plan(app, session_user["org_id"], "starter")
    served = (await client.get(f"/internal/v1/policies/{site['id']}", headers=INTERNAL)).json()
    assert served["default_mode"] == "enforce"
