"""End-to-end middleware behaviour against the fake API."""

import asyncio

import httpx
from conftest import ApiState, BrokenTransport, SlowDecideTransport, call, middleware, ok_app

import fencepost.asgi as asgi_module
from fencepost.asgi import FencepostMiddleware


async def test_allow_passes_through_untouched(api: ApiState):
    async with middleware(api) as app:
        status, headers, body = await call(app)
        assert status == 200
        assert body == b"ok"
        assert "x-fencepost-request-id" not in headers


async def test_block_sends_403_with_request_id(api: ApiState):
    api.decide_response = {"verdict": "block", "ttl": 0}
    async with middleware(api) as app:
        status, headers, body = await call(app, ua="GPTBot/1.1")
        assert status == 403
        rid = headers["x-fencepost-request-id"]
        assert rid and rid in body.decode()


async def test_block_honours_server_status(api: ApiState):
    api.decide_response = {"verdict": "block", "status": 451}
    async with middleware(api) as app:
        status, _, _ = await call(app, ua="GPTBot/1.1")
        assert status == 451


async def test_limit_sends_429_with_retry_after(api: ApiState):
    api.decide_response = {"verdict": "limit", "ttl": 120}
    async with middleware(api) as app:
        status, headers, _ = await call(app, ua="GPTBot/1.1")
        assert status == 429
        assert headers["retry-after"] == "120"
        assert "x-fencepost-request-id" in headers


async def test_cache_passes_with_hint_header(api: ApiState):
    api.decide_response = {"verdict": "cache", "ttl": 300}
    async with middleware(api) as app:
        status, headers, body = await call(app, ua="GPTBot/1.1")
        assert status == 200
        assert body == b"ok"
        assert headers["x-fencepost-cache-hint"] == "300"
        assert "x-fencepost-request-id" in headers


async def test_tarpit_delays_then_passes(api: ApiState, monkeypatch):
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asgi_module, "_tarpit_sleep", fake_sleep)
    api.decide_response = {"verdict": "tarpit"}
    async with middleware(api, tarpit_seconds=1.5) as app:
        status, headers, body = await call(app, ua="GPTBot/1.1")
        assert status == 200
        assert body == b"ok"
        assert sleeps == [1.5]
        assert "x-fencepost-request-id" in headers


async def test_tarpit_is_capped_at_five_seconds(api: ApiState, monkeypatch):
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asgi_module, "_tarpit_sleep", fake_sleep)
    api.decide_response = {"verdict": "tarpit"}
    async with middleware(api, tarpit_seconds=99.0) as app:
        await call(app, ua="GPTBot/1.1")
        assert sleeps == [5.0]


async def test_monitor_mode_never_enforces(api: ApiState):
    api.decide_response = {"verdict": "block"}
    async with middleware(api, mode="monitor") as app:
        status, _, body = await call(app, ua="GPTBot/1.1")
        assert status == 200
        assert body == b"ok"
        # ... but the verdict is still recorded.
        assert app.core.reporter.pending == 1


async def test_server_monitor_mode_never_enforces(api: ApiState):
    api.decide_response = {"verdict": "block", "mode": "monitor"}
    async with middleware(api) as app:
        status, _, _ = await call(app, ua="GPTBot/1.1")
        assert status == 200


async def test_decide_timeout_fails_open(api: ApiState):
    api.decide_response = {"verdict": "block"}
    async with middleware(api, transport=SlowDecideTransport(api)) as app:
        start = asyncio.get_event_loop().time()
        status, _, body = await call(app, ua="GPTBot/1.1")
        elapsed = asyncio.get_event_loop().time() - start
        assert status == 200
        assert body == b"ok"
        assert elapsed < 0.15  # 25 ms budget, not the 200 ms the API took


async def test_on_error_allow_flagged_marks_event(api: ApiState):
    api.decide_status = 500
    async with middleware(api, on_error="allow-flagged") as app:
        status, _, _ = await call(app, ua="GPTBot/1.1")
        assert status == 200
        [event] = app.core.reporter._queue
        assert event["flagged"] is True
        assert event["verdict"] == "allow"


async def test_on_error_allow_is_unflagged(api: ApiState):
    api.decide_status = 500
    async with middleware(api) as app:
        await call(app, ua="GPTBot/1.1")
        [event] = app.core.reporter._queue
        assert event["flagged"] is False


async def test_402_license_makes_sdk_noop(api: ApiState):
    api.license_status = 402
    api.decide_response = {"verdict": "block"}
    async with middleware(api) as app:
        status, _, body = await call(app, ua="GPTBot/1.1")
        assert status == 200
        assert body == b"ok"
        assert api.decide_calls == 0  # never even asked


async def test_verdict_cache_dedupes_decide_calls(api: ApiState):
    api.decide_response = {"verdict": "block", "ttl": 60}
    async with middleware(api) as app:
        for _ in range(3):
            status, _, _ = await call(app, ua="GPTBot/1.1", client_ip="203.0.113.5")
            assert status == 403
        assert api.decide_calls == 1


async def test_zero_ttl_is_not_cached(api: ApiState):
    api.decide_response = {"verdict": "block", "ttl": 0}
    async with middleware(api) as app:
        await call(app, ua="GPTBot/1.1")
        await call(app, ua="GPTBot/1.1")
        assert api.decide_calls == 2


async def test_non_matching_route_passes_untouched(api: ApiState):
    api.decide_response = {"verdict": "block"}
    async with middleware(api, routes=["/blog/*"]) as app:
        status, _, body = await call(app, path="/admin", ua="GPTBot/1.1")
        assert status == 200
        assert body == b"ok"
        assert api.decide_calls == 0


async def test_matching_route_is_enforced(api: ApiState):
    api.decide_response = {"verdict": "block"}
    async with middleware(api, routes=["/blog/*"]) as app:
        status, _, _ = await call(app, path="/blog/post", ua="GPTBot/1.1")
        assert status == 403


async def test_unknown_verdict_passes_through(api: ApiState):
    api.decide_response = {"verdict": "obliterate"}
    async with middleware(api) as app:
        status, _, body = await call(app, ua="GPTBot/1.1")
        assert status == 200
        assert body == b"ok"


async def test_garbage_decide_json_fails_open(api: ApiState):
    api.decide_response = "not an object"  # type: ignore[assignment]
    async with middleware(api) as app:
        status, _, body = await call(app, ua="GPTBot/1.1")
        assert status == 200
        assert body == b"ok"


async def test_api_completely_unreachable_fails_open(api: ApiState):
    async with middleware(api, transport=BrokenTransport()) as app:
        for _ in range(3):
            status, _, body = await call(app, ua="GPTBot/1.1")
            assert status == 200
            assert body == b"ok"


async def test_non_http_scope_passes_through(api: ApiState):
    seen = {}

    async def ws_app(scope, receive, send):
        seen["type"] = scope["type"]

    app = FencepostMiddleware(ws_app, key="k", transport=api.transport())
    try:
        await app({"type": "websocket", "path": "/ws"}, None, None)
        assert seen["type"] == "websocket"
    finally:
        await app.core.aclose()


async def test_event_sampling_through_middleware(api: ApiState):
    async with middleware(api) as app:
        for _ in range(10):
            await call(app, ua="Mozilla/5.0")
        assert app.core.reporter.pending == 1  # 1-in-10 allows


async def test_events_carry_fastpath_family(api: ApiState):
    api.decide_response = {"verdict": "block"}
    async with middleware(api) as app:
        await call(app, ua="GPTBot/1.1", client_ip="203.0.113.9")
        [event] = app.core.reporter._queue
        assert event["family"] == "openai:gptbot"


async def test_raw_tool_classified_locally(api: ApiState):
    async with middleware(api) as app:
        await call(app, ua="python-requests/2.32.0")
        [event] = app.core.reporter._queue
        assert event["raw_tool"] is True
        assert event["family"] == "raw:python-requests"


async def test_lifespan_starts_and_stops_cleanly(api: ApiState):
    received = []

    async def lifespan_app(scope, receive, send):
        assert scope["type"] == "lifespan"
        while True:
            message = await receive()
            received.append(message["type"])
            if message["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return

    app = FencepostMiddleware(
        lifespan_app, key="k", api_url="https://api.fencepost.test", transport=api.transport()
    )
    incoming = [{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}]
    sent = []

    async def receive():
        return incoming.pop(0)

    async def send(message):
        sent.append(message)

    await app({"type": "lifespan"}, receive, send)
    assert received == ["lifespan.startup", "lifespan.shutdown"]
    assert sent == [{"type": "lifespan.startup.complete"}, {"type": "lifespan.shutdown.complete"}]
    assert api.license_calls == 1  # started on lifespan.startup


async def test_inner_app_untouched_when_middleware_breaks(api: ApiState, monkeypatch):
    async with middleware(api) as app:

        async def explode(_request):
            raise RuntimeError("boom")

        monkeypatch.setattr(app.core, "process", explode)
        status, _, body = await call(app, ua="GPTBot/1.1")
        assert status == 200
        assert body == b"ok"


async def test_starlette_style_construction(api: ApiState):
    # Mirrors app.add_middleware(FencepostMiddleware, key=..., ...)
    app = FencepostMiddleware(
        ok_app,
        key="sk",
        mode="enforce",
        routes=["/blog/*", "/docs/*"],
        on_error="allow",
        api_url="https://api.fencepost.test",
        transport=api.transport(),
    )
    try:
        status, _, _ = await call(app, path="/docs/intro")
        assert status == 200
    finally:
        await app.core.aclose()


async def test_events_carry_only_cross_site_referer_host(api: ApiState):
    api.decide_response = {"verdict": "block"}
    async with middleware(api) as app:
        await call(app, headers=[("host", "shop.test"),
                                 ("referer", "https://www.chatgpt.com/c/42?secret=1")])
        await call(app, headers=[("host", "shop.test"), ("referer", "https://shop.test/cart")])
        first, second = app.core.reporter._queue
        assert first["referer_host"] == "chatgpt.com"
        assert first["sample_rate"] == 1  # non-allow: kept unsampled
        assert second["referer_host"] == ""
        assert "secret" not in repr(app.core.reporter._queue)


# --- mode precedence: the decision API's mode wins ---------------------------


async def test_dashboard_enforce_overrides_local_monitor(api: ApiState):
    """Local monitor + server enforce: enforced (the dashboard flip works)."""
    api.decide_response = {"verdict": "block", "mode": "enforce"}
    async with middleware(api, mode="monitor") as app:
        status, headers, _ = await call(app, ua="GPTBot/1.1")
        assert status == 403
        assert "x-fencepost-request-id" in headers
        [event] = app.core.reporter._queue
        assert event["mode"] == "enforce"


async def test_dashboard_enforce_survives_the_verdict_cache(api: ApiState):
    api.decide_response = {"verdict": "block", "ttl": 60, "mode": "enforce"}
    async with middleware(api, mode="monitor") as app:
        await call(app, ua="GPTBot/1.1")
        status, _, _ = await call(app, ua="GPTBot/1.1")
        assert status == 403
        assert api.decide_calls == 1


async def test_dashboard_monitor_overrides_local_enforce(api: ApiState):
    """Local enforce + server monitor: not enforced."""
    api.decide_response = {"verdict": "limit", "ttl": 30, "mode": "monitor"}
    async with middleware(api, mode="enforce") as app:
        status, headers, body = await call(app, ua="GPTBot/1.1")
        assert status == 200
        assert body == b"ok"
        assert "retry-after" not in headers


async def test_no_server_mode_uses_local_mode(api: ApiState):
    api.decide_response = {"verdict": "block"}
    async with middleware(api, mode="monitor") as app:
        status, _, _ = await call(app, ua="GPTBot/1.1")
        assert status == 200
        [event] = app.core.reporter._queue
        assert event["mode"] == "monitor"
    async with middleware(api, mode="enforce") as app:
        status, _, _ = await call(app, ua="GPTBot/1.1")
        assert status == 403
        [event] = app.core.reporter._queue
        assert event["mode"] == "enforce"


async def test_fail_open_decision_uses_local_mode(api: ApiState):
    api.decide_status = 500
    for mode in ("monitor", "enforce"):
        async with middleware(api, mode=mode) as app:
            status, _, body = await call(app, ua="GPTBot/1.1")
            assert status == 200
            assert body == b"ok"
            [event] = app.core.reporter._queue
            assert event["source"] == "error"
            assert event["mode"] == mode


async def test_invalid_mode_falls_back_to_monitor(api: ApiState):
    api.decide_response = {"verdict": "block"}
    async with middleware(api, mode="enforcing") as app:
        assert app.config.mode == "monitor"
        status, _, body = await call(app, ua="GPTBot/1.1")
        assert status == 200
        assert body == b"ok"


async def test_unknown_server_mode_is_ignored(api: ApiState):
    api.decide_response = {"verdict": "block", "mode": "bogus"}
    async with middleware(api, mode="monitor") as app:
        status, _, _ = await call(app, ua="GPTBot/1.1")
        assert status == 200


# --- mode="off": the kill switch --------------------------------------------


class RecordingTransport(httpx.AsyncBaseTransport):
    """Records every request the SDK makes (and answers like the fake API)."""

    def __init__(self, state: ApiState) -> None:
        self.state = state
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.state.handler(request)


async def test_off_passes_everything_untouched_with_zero_network(api: ApiState):
    api.decide_response = {"verdict": "block", "ttl": 60, "mode": "enforce"}
    transport = RecordingTransport(api)
    seen: list[str] = []

    async def app_spy(scope, receive, send):
        seen.append(scope["path"])
        await ok_app(scope, receive, send)

    app = FencepostMiddleware(
        app_spy, key="sk_test_123", api_url="https://api.test", mode="OFF", transport=transport
    )
    # Lifespan startup must not start the license fetch or the reporter.
    lifespan_sent: list[dict] = []
    messages = iter([{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}])

    async def lifespan_app(scope, receive, send):
        await receive()
        await send({"type": "lifespan.startup.complete"})

    lifespan = FencepostMiddleware(
        lifespan_app, key="sk_test_123", api_url="https://api.test", mode="off", transport=transport
    )

    async def receive():
        return next(messages)

    async def send(message):
        lifespan_sent.append(message)

    await lifespan({"type": "lifespan"}, receive, send)
    assert lifespan.core._tasks == []

    for ua in ("GPTBot/1.1", "curl/8.4.0", "Mozilla/5.0 (test)"):
        status, headers, body = await call(app, "/blog/post", ua=ua)
        assert status == 200
        assert body == b"ok"
        assert headers == {"content-type": "text/plain"}  # no x-fencepost-* added
    await app.core.aclose()
    await lifespan.core.aclose()

    assert seen == ["/blog/post"] * 3
    assert transport.requests == []
    assert api.license_calls == 0
    assert api.decide_calls == 0
    assert api.event_batches == []
    assert app.core.reporter.pending == 0


def test_default_mode_is_monitor():
    # Monitor-first, like the Node and Go SDKs: without a mode from the
    # decision API, nothing is interrupted unless the caller opts in.
    from fencepost.asgi import FencepostMiddleware
    from fencepost.types import Config

    assert Config(key="k").mode == "monitor"
    assert FencepostMiddleware(ok_app, key="k").config.mode == "monitor"


class HangingTransport(httpx.AsyncBaseTransport):
    """Every API call hangs (a PoP that accepts and never answers)."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(3600)
        raise AssertionError("unreachable")


async def test_hanging_license_costs_one_ready_timeout_in_total():
    app = FencepostMiddleware(ok_app, key="sk_test", api_url="https://api.test", transport=HangingTransport())
    try:
        loop = asyncio.get_event_loop()
        start = loop.time()
        status, _, body = await call(app)
        assert (status, body) == (200, b"ok")
        assert loop.time() - start < 0.8  # READY_TIMEOUT, not the 5 s fetch timeout
        start = loop.time()
        for _ in range(5):
            status, _, _ = await call(app)
            assert status == 200
        assert loop.time() - start < 0.05, "the boot wait must be paid once, not per request"
    finally:
        await app.core.aclose()
