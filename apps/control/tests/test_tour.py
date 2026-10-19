"""The dashboard's first-login tour: once per user, persisted on the account."""

import os
import subprocess
import sys
from pathlib import Path

import httpx

from tests.conftest import login


async def test_tour_is_pending_for_a_new_user_and_done_after_the_post(client, app):
    me = await login(client, app, "tourist@example.com")
    assert me["tour_completed_at"] is None

    resp = await client.post("/auth/tour", json={"state": "done"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["state"] == "done"
    assert resp.json()["tour_completed_at"].endswith("Z")

    me = (await client.get("/auth/me")).json()
    assert me["tour_completed_at"] == resp.json()["tour_completed_at"]

    # A second sign-in keeps it: the tour is not shown again.
    await client.post("/auth/logout")
    me = await login(client, app, "tourist@example.com")
    assert me["tour_completed_at"] is not None


async def test_dismissing_the_tour_counts_as_seen(client, app):
    await login(client, app, "skipper@example.com")
    resp = await client.post("/auth/tour", json={"state": "dismissed"})
    assert resp.status_code == 200, resp.text
    assert (await client.get("/auth/me")).json()["tour_completed_at"] is not None


async def test_tour_refuses_unknown_states_anonymous_callers_and_tokens(client, app, session_user):
    assert (await client.post("/auth/tour", json={"state": "later"})).status_code == 422

    org_id = session_user["org_id"]
    secret = (await client.post(f"/api/v1/orgs/{org_id}/tokens", json={"name": "ci"})).json()[
        "secret"
    ]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as anon:
        assert (await anon.post("/auth/tour", json={"state": "done"})).status_code == 401
        token = await anon.post(
            "/auth/tour", json={"state": "done"}, headers={"Authorization": f"Bearer {secret}"}
        )
        assert token.status_code == 403


def test_migration_is_drift_free(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "FENCEPOST_DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path / 'm.db'}"}
    for args in (["upgrade", "head"], ["check"], ["downgrade", "-1"], ["upgrade", "head"]):
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=root, env=env, capture_output=True, text=True, timeout=120,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
