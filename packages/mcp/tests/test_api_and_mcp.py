"""Auth, error mapping, resources and prompts."""

import json

import httpx
import pytest
from conftest import CATALOG, call
from mcp.server.mcpserver.exceptions import ResourceError, ToolError

from fencepost_mcp.config import Config
from fencepost_mcp.server import build_server


async def test_bearer_token_sent_when_set(make_server, cp):
    await call(make_server(token="fp_mgmt_secret"), "get_policy")
    assert cp.requests[0].headers["authorization"] == "Bearer fp_mgmt_secret"


async def test_no_auth_header_in_lab_mode(server, cp):
    await call(server, "get_policy")
    assert "authorization" not in cp.requests[0].headers


async def test_site_param_added_everywhere(make_server, cp):
    server = make_server(site="site_42", read_only=False)
    await call(server, "overview")
    await call(server, "set_family_action", family="openai:gptbot", action="block", confirm=True)
    assert cp.requests and all(r.url.params.get("site") == "site_42" for r in cp.requests)


def _failing(exc_or_response):
    def handler(req):
        if isinstance(exc_or_response, Exception):
            raise exc_or_response
        return exc_or_response

    return httpx.MockTransport(handler)


async def test_connection_error_mapped():
    server = build_server(
        Config(api_url="http://cp.invalid:8000"),
        transport=_failing(httpx.ConnectError("refused")),
    )
    with pytest.raises(ToolError) as info:
        await server.call_tool("overview", {})
    msg = str(info.value)
    assert "Control plane unreachable at http://cp.invalid:8000" in msg
    assert "Traceback" not in msg and "refused" not in msg


async def test_timeout_mapped():
    server = build_server(Config(timeout=2), transport=_failing(httpx.ReadTimeout("slow")))
    with pytest.raises(ToolError, match="timed out after 2s"):
        await server.call_tool("get_policy", {})


@pytest.mark.parametrize(
    ("token", "expected"),
    [(None, "401 — set FENCEPOST_TOKEN"), ("bad", "401 — the control plane rejected FENCEPOST_TOKEN")],
)
async def test_401_mapped(token, expected):
    server = build_server(
        Config(token=token),
        transport=_failing(httpx.Response(401, json={"detail": "Not authenticated"})),
    )
    with pytest.raises(ToolError, match=expected):
        await server.call_tool("blocked", {})


async def test_500_mapped():
    server = build_server(Config(), transport=_failing(httpx.Response(500, text="Internal Server Error")))
    with pytest.raises(ToolError, match=r"Control plane error 500 on GET /api/v1/policy"):
        await server.call_tool("get_policy", {})


async def test_404_no_site_hint():
    server = build_server(
        Config(), transport=_failing(httpx.Response(404, json={"detail": "No site for this account"}))
    )
    with pytest.raises(ToolError, match="FENCEPOST_SITE"):
        await server.call_tool("get_policy", {})


async def test_non_json_response_mapped():
    server = build_server(Config(), transport=_failing(httpx.Response(200, text="<html>")))
    with pytest.raises(ToolError, match="non-JSON"):
        await server.call_tool("get_policy", {})


async def test_resources_listed_and_read(server, cp):
    uris = {str(r.uri) for r in await server.list_resources()}
    assert uris == {"fencepost://policy", "fencepost://families"}
    [policy] = list(await server.read_resource("fencepost://policy"))
    assert policy.mime_type == "application/json"
    assert json.loads(policy.content) == cp.policy
    [fams] = list(await server.read_resource("fencepost://families"))
    body = json.loads(fams.content)
    assert body["source"].startswith("catalog")
    assert [f["id"] for f in body["families"]] == [
        "openai:gptbot",
        "perplexity:perplexitybot",
        "google:googlebot",
    ]
    assert len(body["families"]) == len(CATALOG)


async def test_families_resource_falls_back_without_token(server, cp):
    cp.routes[("GET", "/api/v1/bot-families")] = httpx.Response(401, json={"detail": "Not authenticated"})
    [fams] = list(await server.read_resource("fencepost://families"))
    body = json.loads(fams.content)
    assert "needs FENCEPOST_TOKEN" in body["source"]
    assert body["families"][0]["name"] == "Googlebot"


async def test_resource_error_is_clean():
    server = build_server(Config(), transport=_failing(httpx.ConnectError("x")))
    with pytest.raises(ResourceError, match="unreachable"):
        await server.read_resource("fencepost://policy")


async def test_weekly_review_prompt(server):
    prompts = {p.name: p for p in await server.list_prompts()}
    assert "weekly-review" in prompts
    result = await server.get_prompt("weekly-review", {"range": "30d"})
    text = result.messages[0].content.text
    for step in ("`overview`", "`blocked`", "`families`", "`explain_family`", "confirm=true"):
        assert step in text
    assert 'range="30d"' in text
