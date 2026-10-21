"""Shared path vectors (packages/testdata/paths.json) and what they protect."""

import json
import re
from pathlib import Path

import pytest
from conftest import ApiState, call, middleware

from fencepost.challenge import challenge_page
from fencepost.extract import request_path
from fencepost.paths import normalize_path, safe_return_to
from fencepost.routes import RouteMatcher

VECTORS = json.loads(
    (Path(__file__).resolve().parents[2] / "testdata" / "paths.json").read_text("utf-8")
)
HTML = [("accept", "text/html")]
CHALLENGED = {
    "verdict": "allow",
    "mode": "enforce",
    "challenge_required": True,
    "challenge": "cGF5bG9hZA.c2ln",
    "challenge_difficulty": 12,
}


@pytest.mark.parametrize(
    "case", VECTORS["normalize"], ids=[c["name"] for c in VECTORS["normalize"]]
)
def test_normalize(case):
    assert normalize_path(case["in"]) == case["want"]
    assert normalize_path(case["in"].encode("utf-8")) == case["want"]
    assert normalize_path(normalize_path(case["in"])) == case["want"]


@pytest.mark.parametrize("case", VECTORS["returnTo"], ids=[c["name"] for c in VECTORS["returnTo"]])
def test_return_to(case):
    assert safe_return_to(case["in"]) == case["want"]


@pytest.mark.parametrize(
    "case", VECTORS["routes"], ids=[f"{c['patterns']}-{c['path']}" for c in VECTORS["routes"]]
)
def test_routes(case):
    assert RouteMatcher(case["patterns"]).matches(normalize_path(case["path"])) is case["want"]


def test_scope_path_prefers_raw_path():
    scope = {"path": "/blog/%/x", "raw_path": b"/%62log/%25/x"}
    assert request_path(scope) == "/blog/%25/x"
    # Without raw_path the decoded path is re-encoded: a literal % stays one.
    assert request_path({"path": "/a%41"}) == "/a%2541"


def _config(page: str) -> dict:
    match = re.search(r"var c = (\{.*?\});\n", page)
    assert match is not None
    return json.loads(match.group(1))


def test_hostile_return_to_cannot_close_the_script():
    page = challenge_page("t.x", 1, VECTORS["hostileReturnTo"])
    assert page.count("</script>") == 1
    assert page.count("<script>") == 1
    raw = re.search(r"var c = (\{.*?\});\n", page).group(1)
    assert not re.search("[<>&  ]", raw)
    assert _config(page)["returnTo"] == VECTORS["hostileReturnTo"]


async def test_decoded_script_in_the_path_is_not_executable(api: ApiState):
    api.decide_response = CHALLENGED
    async with middleware(api) as app:
        _, _, body = await call(
            app, "/%3C/script%3E%3Cscript%3Ealert(1)%3C/script%3E", headers=HTML
        )
    page = body.decode()
    assert "Checking your browser" in page
    assert page.count("</script>") == 1


@pytest.mark.parametrize(
    "target", ["//evil.com", "/%2Fevil.com", "/%5C%5Cevil.com", "/%5Cevil.com"]
)
async def test_challenge_never_returns_off_site(api: ApiState, target: str):
    api.decide_response = CHALLENGED
    async with middleware(api) as app:
        _, _, body = await call(app, target, headers=HTML)
    return_to = _config(body.decode())["returnTo"]
    assert not return_to.startswith("//")
    assert not return_to.startswith("/\\")


async def test_decide_gets_the_normalised_path_and_routes_match_it(api: ApiState):
    async with middleware(api, routes=["/blog/*"]) as app:
        for target in ("/%62log/x", "/BLOG/x", "//blog//x", "/a/../blog/x"):
            await call(app, target)
        await call(app, "/blog%2Fx")
    assert [b["path"].lower() for b in api.decide_bodies] == ["/blog/x"] * 4


async def test_signed_request_sends_the_exact_path(api: ApiState):
    async with middleware(api) as app:
        await call(
            app,
            "/caf%C3%A9//x?q=1",
            headers=[("signature-input", 'sig1=("@authority")'), ("host", "example.com")],
        )
    assert api.decide_bodies[-1]["path"] == "/caf%C3%A9//x?q=1"


async def test_verdicts_are_cached_per_route(api: ApiState):
    api.decide_response = {"verdict": "block", "ttl": 60, "mode": "enforce"}
    async with middleware(api) as app:
        await call(app, "/")
        await call(app, "/blog/x")
        await call(app, "/blog/x", method="POST")
        await call(app, "/blog/x?page=2")
        await call(app, "/%62log/x")
    assert api.decide_calls == 3
