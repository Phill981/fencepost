import asyncio
import time

import httpx
from conftest import ApiState, BrokenTransport

from fencepost.core import Fencepost
from fencepost.keepalive import KeepAlive, unavailable_reason
from fencepost.license import LicenseManager, retry_delay
from fencepost.types import Config

BASE = "https://api.fencepost.test"


def client(transport: httpx.AsyncBaseTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=BASE, transport=transport)


async def test_keepalive_pings_with_the_license_jwt_while_idle(api: ApiState):
    core = Fencepost(
        Config(key="sk", api_url=BASE, keepalive=True, keepalive_interval=0.02),
        transport=api.transport(),
    )
    await core.ensure_started()
    await asyncio.sleep(0.12)
    await core.aclose()
    assert len(api.heartbeat_auth) >= 2
    assert api.heartbeat_auth[0] == f"Bearer {api.jwt}"
    seen = len(api.heartbeat_auth)
    await asyncio.sleep(0.05)
    assert len(api.heartbeat_auth) == seen  # cancelled by aclose()


async def test_keepalive_skips_while_decide_was_reached_recently(api: ApiState):
    last = {"t": time.monotonic()}
    ka = KeepAlive(client(api.transport()), lambda: "jwt", lambda: last["t"], interval=60)
    await ka.tick()
    assert api.heartbeat_auth == []
    last["t"] -= 120
    await ka.tick()
    assert api.heartbeat_auth == ["Bearer jwt"]


async def test_keepalive_without_license_sends_nothing(api: ApiState):
    ka = KeepAlive(client(api.transport()), lambda: None, lambda: None)
    await ka.tick()
    assert api.heartbeat_auth == []


async def test_keepalive_fails_silently():
    ka = KeepAlive(client(BrokenTransport()), lambda: "jwt", lambda: None)
    await ka.tick()
    assert ka.failed == 1
    assert ka.last_error == "ConnectError"

    class Hang(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            await asyncio.sleep(10)

    slow = KeepAlive(client(Hang()), lambda: "jwt", lambda: None, timeout=0.02)
    started = time.monotonic()
    await slow.tick()
    assert time.monotonic() - started < 0.5
    assert slow.failed == 1


def test_keepalive_off_switch_and_serverless():
    assert Fencepost(Config(key="sk", keepalive=False)).keepalive_reason == "keepalive=False"
    assert unavailable_reason({"AWS_LAMBDA_FUNCTION_NAME": "f"}).startswith("serverless")
    assert unavailable_reason({}) is None


def test_retry_delay_is_capped_doubling_with_jitter():
    for attempt, expected in enumerate([5, 10, 20, 40, 80, 160, 300, 300]):
        for _ in range(20):
            assert expected * 0.8 <= retry_delay(attempt) <= expected * 1.2


async def test_failed_boot_license_is_retried_and_tables_reloaded(api: ApiState):
    api.license_status = 503
    core = Fencepost(
        Config(key="sk", api_url=BASE, license_retry=0.02, keepalive=False),
        transport=api.transport(),
    )
    await core.ensure_started()
    assert core.license.active_jwt() is None
    await asyncio.sleep(0.05)
    assert api.license_calls >= 2  # retried long before the 6 h refresh
    api.license_status = 200
    for _ in range(50):
        if core.license.active_jwt() is not None and core.tables.version:
            break
        await asyncio.sleep(0.02)
    await core.aclose()
    assert core.license.active_jwt() == api.jwt
    assert core.tables.version == "v2026.10.14.1"


async def test_hanging_license_fetch_gives_up_after_its_budget():
    class Hang(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            await asyncio.sleep(10)

    manager = LicenseManager(client(Hang()), "sk", fetch_timeout=0.05)
    started = time.monotonic()
    assert await manager.refresh() is False
    assert time.monotonic() - started < 0.5
