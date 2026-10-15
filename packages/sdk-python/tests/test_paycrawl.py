"""Pay-per-crawl (beta): forwarding, 402 / charged-allow headers, allowlist."""

from conftest import ApiState, call, middleware

from fencepost.paycrawl import (
    MAX_DECIDE_BODY_BYTES,
    safe_decide_body,
    safe_decide_headers,
)

BODY_402 = "Payment required (Fencepost pay-per-crawl, beta).\nRetry with crawler-max-price.\n"

PAYMENT_REQUIRED = {
    "verdict": "block",
    "status": 402,
    "ttl": 0,
    "mode": "enforce",
    "family": "openai:gptbot",
    "verified": True,
    "headers": {"crawler-price": "USD 0.002"},
    "body": BODY_402,
    "charge": {"outcome": "payment_required", "price_usd": 0.002, "currency": "USD", "beta": True},
}

CHARGED = {
    "verdict": "allow",
    "status": 200,
    "ttl": 0,
    "mode": "enforce",
    "family": "openai:gptbot",
    "verified": True,
    "charged": True,
    "headers": {"crawler-charged": "USD 0.002"},
    "charge": {"outcome": "charged", "price_usd": 0.002, "currency": "USD", "beta": True},
}

UA = "Mozilla/5.0; compatible; GPTBot/1.2"


async def test_price_headers_are_forwarded_in_hdr(api: ApiState):
    api.decide_response = CHARGED
    async with middleware(api) as app:
        await call(app, "/blog/x", ua=UA, headers=[("crawler-max-price", "USD 0.01")])
        await call(app, "/blog/x", ua=UA, headers=[("crawler-exact-price", "USD 0.002")])
    assert ["crawler-max-price", "USD 0.01"] in api.decide_bodies[0]["hdr"]
    assert ["crawler-exact-price", "USD 0.002"] in api.decide_bodies[1]["hdr"]


async def test_402_has_price_header_and_decide_body(api: ApiState):
    api.decide_response = PAYMENT_REQUIRED
    async with middleware(api) as app:
        status, headers, body = await call(app, "/blog/x", ua=UA)
    assert status == 402
    assert headers["crawler-price"] == "USD 0.002"
    rid = headers["x-fencepost-request-id"]
    assert body.decode().startswith(BODY_402)
    assert rid in body.decode()


async def test_charged_allow_passes_with_crawler_charged(api: ApiState):
    api.decide_response = CHARGED
    async with middleware(api) as app:
        status, headers, body = await call(
            app, "/blog/x", ua=UA, headers=[("crawler-max-price", "USD 0.01")]
        )
    assert status == 200
    assert body == b"ok"
    assert headers["crawler-charged"] == "USD 0.002"
    assert headers["x-fencepost-request-id"]


async def test_disallowed_headers_and_values_are_dropped(api: ApiState):
    api.decide_response = {
        **PAYMENT_REQUIRED,
        "headers": {
            "crawler-price": "USD 0.002",
            "Set-Cookie": "session=evil",
            "location": "https://evil.test",
            "content-type": "text/html",
            "crawler-x\r\nset-cookie": "a=b",
            "crawler-error": "Bad\r\nSet-Cookie: a=b",
            "crawler-note": "x" * 300,
        },
    }
    async with middleware(api) as app:
        status, headers, _ = await call(app, "/blog/x", ua=UA)
    assert status == 402
    assert sorted(headers) == [
        "content-length",
        "content-type",
        "crawler-price",
        "x-fencepost-request-id",
    ]
    assert headers["content-type"] == "text/plain; charset=utf-8"


async def test_body_over_the_cap_falls_back_to_default(api: ApiState):
    api.decide_response = {**PAYMENT_REQUIRED, "body": "x" * (MAX_DECIDE_BODY_BYTES + 1)}
    async with middleware(api) as app:
        status, headers, body = await call(app, "/blog/x", ua=UA)
    assert status == 402
    rid = headers["x-fencepost-request-id"]
    assert body.decode() == f"Access denied by site policy. Request {rid}.\n"


async def test_charge_decisions_are_never_cached(api: ApiState):
    api.decide_response = PAYMENT_REQUIRED  # ttl 0
    async with middleware(api) as app:
        await call(app, "/blog/x", ua=UA)
        await call(app, "/blog/x", ua=UA)
        assert api.decide_calls == 2
        api.decide_response = {**CHARGED, "ttl": 60}  # even with a ttl
        await call(app, "/blog/x", ua=UA)
        await call(app, "/blog/x", ua=UA)
        assert api.decide_calls == 4


async def test_monitor_mode_never_adds_them(api: ApiState):
    api.decide_response = {**PAYMENT_REQUIRED, "mode": "monitor", "status": 200}
    async with middleware(api) as app:
        status, headers, body = await call(app, "/blog/x", ua=UA)
    assert status == 200
    assert body == b"ok"
    assert headers == {"content-type": "text/plain"}


async def test_events_carry_charged(api: ApiState):
    api.decide_response = CHARGED
    async with middleware(api) as app:
        for _ in range(3):
            await call(app, "/blog/x", ua=UA, headers=[("crawler-max-price", "USD 0.01")])
        api.decide_response = PAYMENT_REQUIRED
        await call(app, "/blog/x", ua=UA)
        api.decide_response = {"verdict": "block", "ttl": 0}
        await call(app, "/blog/x", ua=UA)
        rows = list(app.core.reporter._queue)
    # Charged allows are never sampled away.
    assert [r.get("charged") for r in rows] == [True, True, True, False, None]
    assert all(r["sample_rate"] == 1 for r in rows)
    assert "charged" not in rows[-1]


def test_header_sanitiser():
    assert safe_decide_headers(
        {
            "Crawler-Price": "USD 0.01",
            "set-cookie": "a=b",
            "crawler-": "x",
            "crawler-a b": "x",
            "crawler-ok\n": "x",
            "crawler-uni": "café",
            "crawler-nul": "a\x00b",
            "crawler-lf": "a\nb",
            "crawler-num": 5,
        }
    ) == {"crawler-price": "USD 0.01"}
    assert safe_decide_headers(None) == {}
    assert safe_decide_headers(["crawler-price"]) == {}
    many = {f"crawler-h{i}": "v" for i in range(20)}
    assert len(safe_decide_headers(many)) == 8


def test_body_sanitiser():
    assert safe_decide_body("x" * MAX_DECIDE_BODY_BYTES) == "x" * MAX_DECIDE_BODY_BYTES
    assert safe_decide_body("é" * (MAX_DECIDE_BODY_BYTES // 2 + 1)) is None
    assert safe_decide_body("") is None
    assert safe_decide_body(42) is None
    assert safe_decide_body("a\x00b") is None
