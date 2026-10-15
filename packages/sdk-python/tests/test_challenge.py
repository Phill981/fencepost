"""The client challenge: the page, the guards, and the middleware behaviour."""

from __future__ import annotations

from conftest import ApiState, call, middleware

from fencepost.challenge import (
    CHALLENGE_COOKIE,
    CHALLENGE_MARKER,
    can_challenge,
    challenge_page,
    is_asset_path,
    token_from_headers,
)

HTML = [("accept", "text/html,application/xhtml+xml")]
JSON = [("accept", "application/json")]

CHALLENGED = {
    "verdict": "allow",
    "score": 40,
    "ttl": 60,
    "mode": "enforce",
    "challenge_required": True,
    "challenge": "cGF5bG9hZA.c2ln",
    "challenge_difficulty": 12,
}


# --------------------------------------------------------------------------
# Guards
# --------------------------------------------------------------------------


def test_is_asset_path():
    for path in ["/app.js", "/a/b/style.css", "/img/logo.png", "/f.woff2", "/x.js?v=2"]:
        assert is_asset_path(path), path
    for path in ["/", "/blog/post", "/docs/", "/api/v1/things", "/a.b/c"]:
        assert not is_asset_path(path), path


def test_can_challenge_only_html_navigations():
    assert can_challenge("/blog/post", [["accept", "text/html"]])
    # An API client gets its response, not a page it cannot render.
    assert not can_challenge("/api/things", [["accept", "application/json"]])
    assert not can_challenge("/blog/post", [])


def test_can_challenge_never_twice_for_one_navigation():
    assert not can_challenge(f"/blog/post?{CHALLENGE_MARKER}=1", [["accept", "text/html"]])


def test_can_challenge_never_an_asset():
    assert not can_challenge("/app.js", [["accept", "text/html"]])


def test_token_from_headers():
    assert token_from_headers([["x-fencepost-token", "abc"]]) == "abc"
    assert token_from_headers([["cookie", f"a=1; {CHALLENGE_COOKIE}=tok.en.42"]]) == "tok.en.42"
    assert token_from_headers([["cookie", "a=1; b=2"]]) is None
    assert token_from_headers([]) is None


# --------------------------------------------------------------------------
# The page
# --------------------------------------------------------------------------


def test_challenge_page_is_self_contained():
    page = challenge_page("cGF5bG9hZA.c2ln", 16, "/blog/post")
    assert "<script src=" not in page
    assert "stylesheet" not in page
    assert "<noscript>" in page
    assert len(page) < 4096


def test_challenge_page_carries_its_inputs():
    page = challenge_page("tok.en", 12, "/blog/post")
    assert "tok.en" in page
    assert '"difficulty": 12' in page
    assert "/blog/post" in page
    assert f'"cookie": "{CHALLENGE_COOKIE}"' in page
    assert f'"marker": "{CHALLENGE_MARKER}"' in page


# --------------------------------------------------------------------------
# Through the middleware
# --------------------------------------------------------------------------


async def test_html_navigation_gets_the_page(api: ApiState):
    api.decide_response = CHALLENGED
    async with middleware(api, mode="enforce") as app:
        status, headers, body = await call(app, "/blog/post", headers=HTML)

    assert status == 200
    assert "text/html" in headers["content-type"]
    assert headers["cache-control"] == "no-store"
    assert b"Checking your browser" in body


async def test_api_call_passes_through(api: ApiState):
    api.decide_response = CHALLENGED
    async with middleware(api, mode="enforce") as app:
        status, _, body = await call(app, "/api/things", headers=JSON)

    assert status == 200
    assert b"Checking your browser" not in body


async def test_asset_passes_through(api: ApiState):
    api.decide_response = CHALLENGED
    async with middleware(api, mode="enforce") as app:
        status, _, body = await call(app, "/app.js", headers=HTML)

    assert status == 200
    assert b"Checking your browser" not in body


async def test_monitor_mode_never_challenges(api: ApiState):
    api.decide_response = {**CHALLENGED, "mode": "monitor"}
    async with middleware(api, mode="monitor") as app:
        status, _, body = await call(app, "/blog/post", headers=HTML)

    assert status == 200
    assert b"Checking your browser" not in body


async def test_missing_challenge_token_passes_through(api: ApiState):
    api.decide_response = {**CHALLENGED, "challenge": ""}
    async with middleware(api, mode="enforce") as app:
        status, _, body = await call(app, "/blog/post", headers=HTML)

    # Nothing to build a page from: the request continues rather than failing.
    assert status == 200
    assert b"Checking your browser" not in body


async def test_solved_token_is_sent_back_to_the_api(api: ApiState):
    api.decide_response = {"verdict": "allow", "ttl": 0}
    cookie = [("cookie", f"{CHALLENGE_COOKIE}=tok.en.42")]
    async with middleware(api, mode="enforce") as app:
        await call(app, "/blog/post", headers=HTML + cookie)

    assert api.decide_bodies, "the middleware must have called /v1/decide"
    assert api.decide_bodies[-1]["tok"] == "tok.en.42"


async def test_reload_carrying_the_marker_is_never_challenged(api: ApiState):
    # The guard used to look for the marker in the query-less path, so it
    # never fired and a browser that could not pass would reload forever.
    api.decide_response = CHALLENGED
    async with middleware(api, mode="enforce") as app:
        status, _, body = await call(app, f"/blog/post?{CHALLENGE_MARKER}=1", headers=HTML)
    assert status == 200
    assert b"Checking your browser" not in body


async def test_return_address_keeps_the_query(api: ApiState):
    api.decide_response = CHALLENGED
    async with middleware(api, mode="enforce") as app:
        _, _, body = await call(app, "/search?q=shoes", headers=HTML)
    assert b'"returnTo": "/search?q=shoes"' in body
