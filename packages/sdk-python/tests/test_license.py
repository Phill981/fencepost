import logging
import time

import httpx
from conftest import ApiState, BrokenTransport, make_jwt

from fencepost.license import LicenseManager, jwt_expiry


def make_manager(api: ApiState, clock=time.time) -> LicenseManager:
    client = httpx.AsyncClient(base_url="https://api.fencepost.test", transport=api.transport())
    return LicenseManager(client, "sk_test", clock=clock)


async def test_refresh_stores_jwt_and_tables(api: ApiState):
    manager = make_manager(api)
    await manager.refresh()
    assert manager.active_jwt() == api.jwt
    assert manager.tables == "v2026.10.14.1"
    assert not manager.disabled


async def test_402_disables_sdk(api: ApiState):
    api.license_status = 402
    manager = make_manager(api)
    await manager.refresh()
    assert manager.disabled
    assert manager.active_jwt() is None


async def test_recovery_after_402(api: ApiState):
    api.license_status = 402
    manager = make_manager(api)
    await manager.refresh()
    assert manager.active_jwt() is None
    api.license_status = 200
    await manager.refresh()
    assert manager.active_jwt() == api.jwt


async def test_unreachable_keeps_cached_jwt(api: ApiState):
    manager = make_manager(api)
    await manager.refresh()
    manager._client = httpx.AsyncClient(
        base_url="https://api.fencepost.test", transport=BrokenTransport()
    )
    await manager.refresh()  # must not raise, must not clear
    assert manager.active_jwt() == api.jwt


async def test_expired_jwt_becomes_noop(api: ApiState):
    clock = lambda: 2_000_000.0
    api.jwt = make_jwt(exp=1_999_999.0)
    manager = make_manager(api, clock=clock)
    await manager.refresh()
    assert manager.active_jwt() is None


async def test_warning_is_hourly_throttled(api: ApiState, caplog):
    now = {"t": 1_000_000.0}
    api.license_status = 402
    manager = make_manager(api, clock=lambda: now["t"])
    with caplog.at_level(logging.WARNING, logger="fencepost.license"):
        await manager.refresh()  # warns once
        manager.active_jwt()
        manager.active_jwt()
        assert len(caplog.records) == 1
        now["t"] += 3601
        manager.active_jwt()
        assert len(caplog.records) == 2


def test_jwt_expiry_parsing():
    assert jwt_expiry(make_jwt(exp=123.0)) == 123.0
    assert jwt_expiry("not-a-jwt") is None
    assert jwt_expiry("a.b.c") is None
