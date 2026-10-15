"""Write gating: confirm-before-write and read-only mode."""

import json

import pytest
from conftest import call
from mcp.server.mcpserver.exceptions import ToolError

from fencepost_mcp import tools
from fencepost_mcp.api import FencepostApi
from fencepost_mcp.config import Config


async def test_preview_without_confirm_never_writes(server, cp):
    out = await call(server, "set_family_action", family="openai:gptbot", action="allow")
    assert cp.paths("POST") == []
    assert out["applied"] is False
    assert out["preview"] == (
        "Allow openai:gptbot site-wide (every route) — overrides the /blog/* block rule "
        "and the site default for ai_training (block)."
    )
    assert "confirm=true" in out["next_step"]
    assert any("monitor" in n for n in out["notes"])


async def test_confirm_true_writes_once(server, cp):
    out = await call(server, "set_family_action", family="GPTBot", action="allow", confirm=True)
    posts = [r for r in cp.requests if r.method == "POST"]
    assert len(posts) == 1
    assert posts[0].url.path == "/api/v1/blocked/action"
    assert json.loads(posts[0].content) == {"family": "openai:gptbot", "action": "allow"}
    assert out["applied"] is True
    assert out["policy_version"] == 4
    assert out["family_overrides_now"]["openai:gptbot"] == "allow"


async def test_confirm_must_be_a_real_bool(server, cp):
    with pytest.raises(ToolError):
        await server.call_tool(
            "set_family_action", {"family": "openai:gptbot", "action": "allow", "confirm": "maybe"}
        )
    assert cp.paths("POST") == []


async def test_clear_preview_shows_fallback(server, cp):
    out = await call(server, "set_family_action", family="perplexity:perplexitybot", action="clear")
    assert out["preview"].startswith("Remove the allow override for perplexity:perplexitybot.")
    assert "site default for ai_search → limit" in out["preview"]
    assert cp.paths("POST") == []


async def test_noop_clear_is_not_sent_even_with_confirm(server, cp):
    out = await call(server, "set_family_action", family="openai:gptbot", action="clear", confirm=True)
    assert out["applied"] is False
    assert "No override exists" in out["preview"]
    assert cp.paths("POST") == []


async def test_replace_existing_override_preview(server):
    out = await call(server, "set_family_action", family="perplexity:perplexitybot", action="block")
    assert "replaces the existing allow override" in out["preview"]


async def test_unknown_or_spoofed_family_refused(server, cp):
    with pytest.raises(ToolError, match="Unknown family"):
        await server.call_tool("set_family_action", {"family": "nobot", "action": "block", "confirm": True})
    with pytest.raises(ToolError, match="spoofed"):
        await server.call_tool(
            "set_family_action", {"family": "spoofed:openai:gptbot", "action": "block", "confirm": True}
        )
    with pytest.raises(ToolError):
        await server.call_tool("set_family_action", {"family": "openai:gptbot", "action": "tarpit"})
    assert cp.paths("POST") == []


async def test_server_side_422_is_clean(server, cp):
    import httpx

    cp.routes[("POST", "/api/v1/blocked/action")] = httpx.Response(
        422, json={"detail": {"errors": ["unknown family: 'openai:gptbot'"], "valid_ids": []}}
    )
    with pytest.raises(ToolError, match="422 — the control plane rejected the request: unknown family"):
        await server.call_tool(
            "set_family_action", {"family": "openai:gptbot", "action": "block", "confirm": True}
        )


async def test_read_only_hides_write_tool(make_server, cp):
    server = make_server(read_only=True)
    names = {t.name for t in await server.list_tools()}
    assert "set_family_action" not in names
    assert "overview" in names
    with pytest.raises(ToolError, match="Unknown tool"):
        await server.call_tool(
            "set_family_action", {"family": "openai:gptbot", "action": "allow", "confirm": True}
        )
    assert cp.paths("POST") == []


async def test_read_only_refuses_in_function_layer_too(cp):
    api = FencepostApi(Config(read_only=True), transport=cp.transport)
    with pytest.raises(ValueError, match="READ_ONLY"):
        await tools.set_family_action(api, "openai:gptbot", "allow", confirm=True)
    assert cp.requests == []


def test_config_from_env():
    cfg = Config.from_env(
        {
            "FENCEPOST_API_URL": "https://cp.example.com/",
            "FENCEPOST_TOKEN": " fp_mgmt_abc ",
            "FENCEPOST_SITE": "site_1",
            "FENCEPOST_MCP_READ_ONLY": "1",
        }
    )
    assert cfg.api_url == "https://cp.example.com"
    assert cfg.token == "fp_mgmt_abc"
    assert cfg.site == "site_1"
    assert cfg.read_only is True
    default = Config.from_env({})
    assert default.api_url == "http://localhost:8000"
    assert default.token is None and default.read_only is False
