"""Every state-changing dashboard route enforces a role, not just membership.

``dash_ctx`` only proves the caller belongs to the site's org (min role
member). A non-GET route that depends on it must also check a role: through a
``dash_role(...)`` dependency (preferred) or one of the inline checks below.
"""

import inspect
import re

from fastapi.routing import APIRoute

from fencepost_control.api.billing import billing_ctx
from fencepost_control.api.dashboard import dash_ctx

#: Inline role checks a handler may use instead of a dash_role dependency.
INLINE_CHECK = re.compile(
    r"\b(_require|require_org|_require_owner|_require_admin|_admin_org|_humans_only)\("
    r"|\bteam\.\w+\(db, org\.id, actor\.role"
    r"|ROLE_RANK\[role\]"
)

#: Routes any member may call on purpose, with the reason.
MEMBER_ROUTES = {
    ("POST", "/saved-filters"): "a saved view is a personal bookmark of a filter query",
}


def _routes(routes):
    for route in routes:
        if hasattr(route, "original_router"):  # FastAPI's included routers
            yield from _routes(route.original_router.routes)
        elif isinstance(route, APIRoute):
            yield route


def _calls(dependant, found=None) -> set:
    found = set() if found is None else found
    for dep in dependant.dependencies:
        found.add(dep.call)
        _calls(dep, found)
    return found


def _unguarded(app) -> list[str]:
    missing = []
    for route in _routes(app.routes):
        methods = route.methods - {"GET", "HEAD", "OPTIONS"}
        if not methods:
            continue
        calls = _calls(route.dependant)
        if not calls & {dash_ctx, billing_ctx}:
            continue
        if any(getattr(c, "fp_min_role", None) for c in calls):
            continue
        if INLINE_CHECK.search(inspect.getsource(route.endpoint)):
            continue
        if all((m, route.path) in MEMBER_ROUTES for m in methods):
            continue
        missing.append(f"{sorted(methods)} {route.path} ({route.endpoint.__module__})")
    return missing


def test_every_dashboard_write_enforces_a_role(app):
    assert _unguarded(app) == []


def test_the_lint_sees_the_routes(app):
    paths = {r.path for r in _routes(app.routes) if r.methods - {"GET", "HEAD"}}
    assert {"/policy", "/sdk/rotate-key", "/blocked/action", "/billing/checkout"} <= paths


async def test_member_cannot_change_live_policy_or_rotate_the_key(team):
    member, q = team["member"], team["q"]
    policy = (await member.get(f"/api/v1/policy{q}")).json()
    resp = await member.put(f"/api/v1/policy{q}", json=policy)
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "only_admins"
    assert resp.json()["params"] == {"what": "change the policy"}

    resp = await member.post(f"/api/v1/sdk/rotate-key{q}")
    assert resp.status_code == 403, resp.text
    assert resp.json()["params"] == {"what": "rotate the SDK key"}

    resp = await member.post(
        f"/api/v1/blocked/action{q}", json={"family": "gptbot", "action": "allow"}
    )
    assert resp.status_code == 403, resp.text


async def test_admin_still_changes_policy_and_rotates_the_key(team):
    admin, q = team["admin"], team["q"]
    policy = (await admin.get(f"/api/v1/policy{q}")).json()
    assert (await admin.put(f"/api/v1/policy{q}", json=policy)).status_code == 200
    assert (await admin.post(f"/api/v1/sdk/rotate-key{q}")).status_code == 200
    resp = await admin.post(
        f"/api/v1/blocked/action{q}", json={"family": "gptbot", "action": "block"}
    )
    assert resp.status_code == 200, resp.text
