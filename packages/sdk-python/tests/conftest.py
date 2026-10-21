"""Shared test plumbing: a fake Fencepost API and a tiny ASGI harness.

No test here ever touches the network: the API is served through
``httpx.MockTransport`` (or a deliberately slow in-process transport).
"""

from __future__ import annotations

import base64
import contextlib
import json
import time
from typing import Any
from urllib.parse import unquote

import httpx
import pytest

from fencepost.asgi import FencepostMiddleware

TABLES_VERSION = "v2026.10.14.1"

TABLES: dict[str, Any] = {
    "version": TABLES_VERSION,
    "families": [
        {
            "id": "openai:gptbot",
            "operator": "OpenAI",
            "name": "GPTBot",
            "ua_tokens": ["GPTBot"],
            "purpose": "training",
            "verify": ["ip", "wba"],
            "ip_ranges": ["203.0.113.0/24", "2001:db8::/32"],
            "ip_ranges_url": None,
            "doc_url": None,
        },
        {
            "id": "anthropic:claude-user",
            "operator": "Anthropic",
            "name": "Claude-User",
            "ua_tokens": ["Claude-User"],
            "purpose": "agent",
            "verify": ["none"],
            "ip_ranges": [],
            "ip_ranges_url": None,
            "doc_url": None,
        },
    ],
    "search_engines": [
        {
            "id": "google:googlebot",
            "operator": "Google",
            "name": "Googlebot",
            "ua_tokens": ["Googlebot"],
            "verify": ["rdns", "ip"],
            "rdns_suffixes": [".googlebot.com"],
            "ip_ranges": ["66.249.64.0/19"],
            "ip_ranges_url": None,
            "doc_url": None,
        }
    ],
    "raw_tools": [
        {"id": "raw:fencepost-probe", "name": "fencepost-probe", "ua_tokens": ["fencepost-probe"]}
    ],
}


def make_jwt(exp: float | None = None) -> str:
    """An unsigned JWT with an exp claim, enough for expiry parsing."""

    def seg(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    payload = {"sub": "site_123", "exp": exp if exp is not None else time.time() + 3600}
    return f"{seg({'alg': 'none'})}.{seg(payload)}.sig"


class ApiState:
    """Mutable scripted state for the fake Fencepost API."""

    def __init__(self) -> None:
        self.license_status = 200
        self.jwt = make_jwt()
        self.tables = TABLES
        self.decide_response: dict[str, Any] = {"verdict": "allow", "ttl": 0}
        self.decide_status = 200
        self.decide_calls = 0
        #: Bodies of every /v1/decide call, for asserting what was sent.
        self.decide_bodies: list[dict[str, Any]] = []
        self.license_calls = 0
        self.event_batches: list[list[dict[str, Any]]] = []
        self.heartbeat_auth: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/license":
            self.license_calls += 1
            if self.license_status != 200:
                return httpx.Response(self.license_status)
            return httpx.Response(200, json={"jwt": self.jwt, "tables": TABLES_VERSION})
        if path.startswith("/v1/tables/"):
            return httpx.Response(200, json=self.tables)
        if path == "/v1/decide":
            self.decide_calls += 1
            with contextlib.suppress(Exception):
                self.decide_bodies.append(json.loads(request.content))
            if self.decide_status != 200:
                return httpx.Response(self.decide_status)
            return httpx.Response(200, json=self.decide_response)
        if path == "/v1/events":
            self.event_batches.append(json.loads(request.content)["events"])
            return httpx.Response(202)
        if path == "/v1/heartbeat" and request.method == "POST":
            self.heartbeat_auth.append(request.headers.get("authorization", ""))
            return httpx.Response(204)
        return httpx.Response(404)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


class SlowDecideTransport(httpx.AsyncBaseTransport):
    """Serves the fake API but makes /v1/decide slower than the 25 ms budget."""

    def __init__(self, state: ApiState, delay: float = 0.2) -> None:
        self._state = state
        self._delay = delay

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        import asyncio

        if request.url.path == "/v1/decide":
            self._state.decide_calls += 1
            await asyncio.sleep(self._delay)
        return self._state.handler(request)


class BrokenTransport(httpx.AsyncBaseTransport):
    """Every request explodes: the API is completely unreachable."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("fencepost API unreachable", request=request)


# --- minimal ASGI harness ---------------------------------------------------


async def ok_app(scope, receive, send):
    """The customer's app: always 200 'ok'."""
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"text/plain")],
        }
    )
    await send({"type": "http.response.body", "body": b"ok"})


async def call(
    app,
    path: str = "/",
    *,
    method: str = "GET",
    ua: str = "Mozilla/5.0 (test)",
    headers: list[tuple[str, str]] | None = None,
    client_ip: str = "9.9.9.9",
    scope_type: str = "http",
) -> tuple[int, dict[str, str], bytes]:
    """Drive one request through an ASGI app and collect the response."""
    # Split "/path?query" the way an ASGI server fills the scope: "path" is
    # percent-decoded, "raw_path" is what came over the wire.
    raw_path, _, query = path.partition("?")
    path = unquote(raw_path)
    raw_headers = [(b"user-agent", ua.encode())] if ua else []
    for name, value in headers or []:
        raw_headers.append((name.lower().encode(), value.encode()))
    scope = {
        "type": scope_type,
        "http_version": "1.1",
        "method": method,
        "path": path,
        "raw_path": raw_path.encode(),
        "query_string": query.encode(),
        "scheme": "http",
        "headers": raw_headers,
        "client": (client_ip, 50000),
        "server": ("testserver", 80),
    }
    sent: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)

    status = 0
    out_headers: dict[str, str] = {}
    body = b""
    for message in sent:
        if message["type"] == "http.response.start":
            status = message["status"]
            out_headers = {
                name.decode(): value.decode() for name, value in message.get("headers", [])
            }
        elif message["type"] == "http.response.body":
            body += message.get("body", b"")
    return status, out_headers, body


@pytest.fixture()
def api() -> ApiState:
    return ApiState()


@contextlib.asynccontextmanager
async def middleware(api: ApiState, transport: httpx.AsyncBaseTransport | None = None, **kwargs):
    """A FencepostMiddleware wired to the fake API, closed afterwards."""
    kwargs.setdefault("key", "sk_test_123")
    kwargs.setdefault("api_url", "https://api.fencepost.test")
    kwargs.setdefault("site", "example.com")
    # Most tests exercise enforcement mechanics, so they opt in explicitly;
    # the SDK's own default is "monitor" (see test_default_mode_is_monitor).
    kwargs.setdefault("mode", "enforce")
    app = FencepostMiddleware(ok_app, transport=transport or api.transport(), **kwargs)
    try:
        yield app
    finally:
        await app.core.aclose()
