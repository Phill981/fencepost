"""Managed llms.txt: rendering, policy-derived section, PUT validation, auth, migration."""

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import select

from fencepost_control.models import AuditLog, Membership
from fencepost_control.services.llms_txt import AUTO_SECTION_TITLE, LlmsConfig, render_llms_txt

from .conftest import login

CONFIG = {
    "title": "Example Docs",
    "summary": "Example sells widgets.\nDocs cover setup and the API.",
    "sections": [
        {
            "title": "Docs",
            "links": [
                {"title": "Quick start", "url": "https://example.com/start", "note": "5 minutes"},
                {"title": "API [v2]", "url": "https://example.com/api(v2)"},
            ],
        },
        {"title": "Optional", "links": [{"title": "Blog", "url": "https://example.com/blog"}]},
    ],
}

POLICY = {
    "default_mode": "enforce",
    "default_actions": {"ai_search": "allow", "ai_agent": "limit", "ai_training": "block"},
    "family_actions": {"openai:gptbot": "allow"},
    "routes": [
        {"pattern": "/private/*", "actions": {"ai_search": "block", "ai_agent": "block"}},
        {"pattern": "/docs/*", "actions": {"ai_agent": "allow", "ai_training": "allow"}},
    ],
    "allowlist": [],
}


async def _put(client, sid, body):
    return await client.put(f"/api/v1/sites/{sid}/llms", json=body)


async def test_default_llms_txt_without_policy(client, site):
    resp = await client.get(f"/api/v1/sites/{site['id']}/llms.txt")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/markdown")
    text = resp.text
    assert text.startswith("# Test Site\n\n> ")
    assert f"## {AUTO_SECTION_TITLE}" in text
    assert "No access policy has been published" in text
    assert "[robots.txt](https://example.com/robots.txt)" in text


async def test_put_then_render_sections(client, site):
    sid = site["id"]
    resp = await _put(client, sid, CONFIG)
    assert resp.status_code == 200, resp.text
    assert (await client.get(f"/api/v1/sites/{sid}/llms")).json()["title"] == "Example Docs"

    text = (await client.get(f"/api/v1/sites/{sid}/llms.txt")).text
    assert text.startswith("# Example Docs\n\n> Example sells widgets.\n> Docs cover setup")
    assert "## Docs\n\n- [Quick start](https://example.com/start): 5 minutes\n" in text
    # link labels / URLs are escaped so they cannot break the markdown
    assert "- [API \\[v2\\]](https://example.com/api%28v2%29)" in text
    # "Optional" stays the last section, after the generated one
    assert text.index("## Docs") < text.index(f"## {AUTO_SECTION_TITLE}") < text.index(
        "## Optional"
    )


async def test_auto_section_mirrors_policy(client, site):
    sid = site["id"]
    resp = await client.post(f"/api/v1/sites/{sid}/policy/compile", json=POLICY)
    assert resp.status_code == 200, resp.text
    text = (await client.get(f"/api/v1/sites/{sid}/llms.txt")).text
    auto = text[text.index(f"## {AUTO_SECTION_TITLE}"):]
    assert "active access policy (v1)" in auto
    assert "monitor mode" not in auto
    assert "**AI search and answer engines** (`ai_search`): allowed by default." in auto
    assert "  - Blocked on: `/private/*`" in auto
    assert "**AI agents acting for a user** (`ai_agent`): rate-limited by default." in auto
    assert "  - Allowed on: `/docs/*`" in auto
    assert "**AI training crawlers** (`ai_training`): blocked by default." in auto
    training = next(line for line in auto.splitlines() if "(`ai_training`)" in line)
    assert "Known crawlers include" in training  # examples come from the bot catalog
    assert "Googlebot" not in auto  # search engines are not AI categories
    assert "`openai:gptbot` allowed" in auto


async def test_auto_section_states_monitor_mode(client, site):
    sid = site["id"]
    await client.post(
        f"/api/v1/sites/{sid}/policy/compile",
        json={"default_mode": "monitor", "default_actions": {}, "routes": [], "allowlist": []},
    )
    text = (await client.get(f"/api/v1/sites/{sid}/llms.txt")).text
    assert "monitor mode: these rules are recorded, not yet enforced" in text


async def test_put_rejects_bad_urls(client, site):
    for url in ("javascript:alert(1)", "/relative", "https://exa mple.com", "ftp://x.com/a",
                "https://"):
        body = {"sections": [{"title": "S", "links": [{"title": "t", "url": url}]}]}
        resp = await _put(client, site["id"], body)
        assert resp.status_code == 422, (url, resp.text)


async def test_put_rejects_too_long_and_too_many(client, site):
    sid = site["id"]
    assert (await _put(client, sid, {"title": "x" * 121})).status_code == 422
    assert (await _put(client, sid, {"summary": "x" * 1001})).status_code == 422
    many = {"sections": [{"title": f"S{i}", "links": []} for i in range(21)]}
    assert (await _put(client, sid, many)).status_code == 422
    long_url = "https://example.com/" + "a" * 2100
    body = {"sections": [{"title": "S", "links": [{"title": "t", "url": long_url}]}]}
    assert (await _put(client, sid, body)).status_code == 422


async def test_put_rejects_structure_breaking_text(client, site):
    sid = site["id"]
    assert (await _put(client, sid, {"title": "A\n## Injected"})).status_code == 422
    reserved = {"sections": [{"title": "allowed for ai", "links": []}]}
    assert (await _put(client, sid, reserved)).status_code == 422
    assert (await _put(client, sid, {"bogus": 1})).status_code == 422


async def test_put_audits(client, app, site):
    assert (await _put(client, site["id"], CONFIG)).status_code == 200
    async with app.state.sessionmaker() as s:
        entry = await s.scalar(select(AuditLog).where(AuditLog.action == "site.llms_updated"))
    assert entry.target == site["id"]
    assert entry.diff_json == {"sections": 2, "links": 3}


async def test_auth_required_and_member_cannot_edit(client, app, site, session_user):
    sid = site["id"]
    client.cookies.clear()
    assert (await client.get(f"/api/v1/sites/{sid}/llms.txt")).status_code == 401
    assert (await _put(client, sid, CONFIG)).status_code == 401

    member = await login(client, app, email="member@example.com")
    async with app.state.sessionmaker() as s:
        s.add(Membership(user_id=member["user"]["id"] if "user" in member else member["id"],
                         org_id=session_user["org_id"], role="member"))
        await s.commit()
    assert (await client.get(f"/api/v1/sites/{sid}/llms.txt")).status_code == 200
    assert (await _put(client, sid, CONFIG)).status_code == 403

    outsider = await login(client, app, email="outsider@example.com")
    assert outsider
    assert (await client.get(f"/api/v1/sites/{sid}/llms.txt")).status_code == 403


def test_render_is_pure_and_ends_with_newline():
    text = render_llms_txt("Site", [], LlmsConfig(), None, [])
    assert text.endswith("\n") and not text.endswith("\n\n")
    assert "robots.txt" not in text  # no domain → no link


def test_migration_is_drift_free(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "FENCEPOST_DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path / 'm.db'}"}
    for args in (["upgrade", "head"], ["check"]):
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=root, env=env, capture_output=True, text=True, timeout=120,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
