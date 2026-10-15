"""Saved Traffic views (GET/POST/DELETE /api/v1/saved-filters)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from fencepost_control.models import Membership, SavedFilter, User
from fencepost_control.services.saved_filters import (
    NAME_MAX,
    PER_SITE_MAX,
    SavedFilterError,
    canonical_query,
)

from .conftest import login


def test_canonical_query_keeps_known_keys_in_a_fixed_order():
    assert canonical_query("") == ""
    assert canonical_query("?dir=asc&cls=human,unknown&family=GPTBot") == (
        "family=GPTBot&cls=human%2Cunknown&dir=asc"
    )
    assert canonical_query("route=%2Fdocs%2F*&q=+amazon+&country=") == (
        "route=%2Fdocs%2F%2A&q=amazon"  # trimmed, empty values dropped
    )
    assert canonical_query(
        "from=2026-10-14T11:00:00Z&to=2026-10-14T12:00:00Z&score_min=60&score_max=85"
    ) == (
        "from=2026-10-14T11%3A00%3A00Z&to=2026-10-14T12%3A00%3A00Z"
        "&score_min=60&score_max=85"
    )


def test_review_flags_are_not_part_of_a_shared_view():
    # Flags live in each browser, so a shared view filtering by them would
    # mean something different for every viewer.
    with pytest.raises(SavedFilterError, match="unknown filter key 'flag'"):
        canonical_query("family=GPTBot&flag=red")


@pytest.mark.parametrize(
    "query",
    [
        "cursor=abc",  # paging is not part of a view
        "site=site_x",
        "family=a&family=b",
        "cls=robots",
        "verdict=explode",
        "score_min=abc",
        "score_max=101",
        "from=yesterday",
        "sort=family",
        "asn=Hetzner",
        "a=1&b",
        "q=" + "x" * 600,
    ],
)
def test_canonical_query_rejects_unknown_or_invalid_filters(query):
    with pytest.raises(SavedFilterError):
        canonical_query(query)


async def test_crud_round_trip(client, site):
    sid = site["id"]
    assert (await client.get(f"/api/v1/saved-filters?site={sid}")).json() == []
    resp = await client.post(
        f"/api/v1/saved-filters?site={sid}",
        json={
            "name": "  Unverified   on docs ",
            "query": "route=/docs/*&cls=unverified_automation",
        },
    )
    assert resp.status_code == 201, resp.text
    created = resp.json()
    assert created["name"] == "Unverified on docs"
    assert created["query"] == "cls=unverified_automation&route=%2Fdocs%2F%2A"
    assert created["createdBy"] == "owner@example.com"
    await client.post(f"/api/v1/saved-filters?site={sid}", json={"name": "a first", "query": ""})
    listed = (await client.get(f"/api/v1/saved-filters?site={sid}")).json()
    assert [v["name"] for v in listed] == ["a first", "Unverified on docs"]
    resp = await client.delete(f"/api/v1/saved-filters/{created['id']}?site={sid}")
    assert resp.status_code == 204
    listed = (await client.get(f"/api/v1/saved-filters?site={sid}")).json()
    assert [v["name"] for v in listed] == ["a first"]
    resp = await client.delete(f"/api/v1/saved-filters/{created['id']}?site={sid}")
    assert resp.status_code == 404


async def test_validation_errors(client, site):
    url = f"/api/v1/saved-filters?site={site['id']}"
    for body in (
        {"name": "", "query": ""},
        {"name": "x" * (NAME_MAX + 1), "query": ""},
        {"name": "bad key", "query": "limit=5"},
        {"name": "bad value", "query": "cls=banana"},
    ):
        resp = await client.post(url, json=body)
        assert resp.status_code == 422, body
    assert (await client.post(url, json={"name": "x" * NAME_MAX, "query": ""})).status_code == 201
    resp = await client.post(url, json={"name": "X" * NAME_MAX, "query": "q=a"})
    assert resp.status_code == 409  # names are unique per site, case-insensitively


async def test_per_site_limit(client, app, site):
    async with app.state.sessionmaker() as db:
        for i in range(PER_SITE_MAX - 1):
            db.add(SavedFilter(site_id=site["id"], name=f"view {i}", query=""))
        await db.commit()
    url = f"/api/v1/saved-filters?site={site['id']}"
    assert (await client.post(url, json={"name": "last one", "query": ""})).status_code == 201
    resp = await client.post(url, json={"name": "one too many", "query": ""})
    assert resp.status_code == 409
    assert str(PER_SITE_MAX) in resp.json()["detail"]


async def test_views_are_scoped_to_their_site(client, app, session_user, site):
    org = session_user["org_id"]
    other = (
        await client.post(f"/api/v1/orgs/{org}/sites", json={"name": "Other", "domains": ["o.dev"]})
    ).json()
    mine = (
        await client.post(
            f"/api/v1/saved-filters?site={site['id']}", json={"name": "mine", "query": "q=a"}
        )
    ).json()
    assert (await client.get(f"/api/v1/saved-filters?site={other['id']}")).json() == []
    resp = await client.delete(f"/api/v1/saved-filters/{mine['id']}?site={other['id']}")
    assert resp.status_code == 404
    # a user of another org can neither list nor delete them
    await login(client, app, "stranger@example.com")
    assert (await client.get(f"/api/v1/saved-filters?site={site['id']}")).status_code == 403
    resp = await client.delete(f"/api/v1/saved-filters/{mine['id']}?site={site['id']}")
    assert resp.status_code == 403


async def test_members_create_but_only_creator_or_admin_deletes(client, app, session_user, site):
    url = f"/api/v1/saved-filters?site={site['id']}"
    owners = (await client.post(url, json={"name": "owner view", "query": ""})).json()
    async with app.state.sessionmaker() as db:
        for email, role in (("member@example.com", "member"), ("admin@example.com", "admin")):
            user = User(email=email)
            db.add(user)
            await db.flush()
            db.add(Membership(user_id=user.id, org_id=session_user["org_id"], role=role))
        await db.commit()
    await login(client, app, "member@example.com")
    resp = await client.post(url, json={"name": "member view", "query": "cls=human"})
    assert resp.status_code == 201
    member_view = resp.json()
    resp = await client.delete(f"/api/v1/saved-filters/{owners['id']}?site={site['id']}")
    assert resp.status_code == 403
    resp = await client.delete(f"/api/v1/saved-filters/{member_view['id']}?site={site['id']}")
    assert resp.status_code == 204
    await login(client, app, "admin@example.com")
    resp = await client.delete(f"/api/v1/saved-filters/{owners['id']}?site={site['id']}")
    assert resp.status_code == 204


async def test_unauthenticated_requests_are_refused(app):
    import httpx

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as anon:
        assert (await anon.get("/api/v1/saved-filters")).status_code == 401
        resp = await anon.post("/api/v1/saved-filters", json={"name": "x", "query": ""})
        assert resp.status_code == 401


def test_migration_is_drift_free(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "FENCEPOST_DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path / 'm.db'}"}
    for args in (["upgrade", "head"], ["check"], ["downgrade", "-1"], ["upgrade", "head"]):
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=root, env=env, capture_output=True, text=True, timeout=120,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
