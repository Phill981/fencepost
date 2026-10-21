"""Shared client-IP vectors (packages/testdata/client-ip.json)."""

import json
import logging
from pathlib import Path

import pytest
from conftest import ApiState, call, middleware

from fencepost.clientip import (
    PLATFORM_HEADERS,
    PLATFORM_RANGES,
    TRUST_PRESETS,
    compile_trusted_proxies,
)
from fencepost.extract import extract

VECTORS = json.loads(
    (Path(__file__).resolve().parents[2] / "testdata" / "client-ip.json").read_text()
)
CONFIGURED = [c for c in VECTORS["cases"] if c["trustedProxies"] is not None]
UNCONFIGURED = [c for c in VECTORS["cases"] if c["trustedProxies"] is None]


def test_presets_match_the_shared_table():
    assert TRUST_PRESETS == VECTORS["presets"]
    assert PLATFORM_HEADERS == VECTORS["platforms"]


def test_platform_ranges_match_the_shared_table():
    shared = json.loads(
        (Path(__file__).resolve().parents[2] / "testdata" / "platform-ranges.json").read_text()
    )["platforms"]
    assert {name: p["ranges"] for name, p in shared.items()} == PLATFORM_RANGES
    assert {name: p["header"] for name, p in shared.items()} == PLATFORM_HEADERS
    for ranges in PLATFORM_RANGES.values():
        assert compile_trusted_proxies(ranges).invalid == []


def _scope(case) -> dict:
    return {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(n.encode(), v.encode()) for n, v in case["headers"]],
        "client": (case["peer"], 0) if case["peer"] else None,
    }


@pytest.mark.parametrize("case", CONFIGURED, ids=[c["name"] for c in CONFIGURED])
def test_vector(case):
    trust = compile_trusted_proxies(case["trustedProxies"])
    assert extract(_scope(case), trust).ip == case["want"]


@pytest.mark.parametrize("case", UNCONFIGURED, ids=[c["name"] for c in UNCONFIGURED])
def test_unconfigured_vector(case):
    assert extract(_scope(case), None).ip == case["want"]


@pytest.mark.parametrize("case", UNCONFIGURED, ids=[c["name"] for c in UNCONFIGURED])
async def test_unconfigured_warns_once(case, api: ApiState, caplog):
    caplog.set_level(logging.WARNING, logger="fencepost")
    async with middleware(api) as app:
        for _ in range(2):
            await call(app, headers=case["headers"], client_ip=case["peer"])
    hits = [r for r in caplog.records if "X-Forwarded-For" in r.getMessage()]
    assert len(hits) == (1 if case["warns"] else 0)


async def test_configured_trust_is_silent_and_invalid_entries_warn(api: ApiState, caplog):
    caplog.set_level(logging.WARNING, logger="fencepost")
    async with middleware(api, trusted_proxies=["loopback", "nope"]) as app:
        await call(app, headers=[("x-forwarded-for", "203.0.113.7")], client_ip="127.0.0.1")
    messages = [r.getMessage() for r in caplog.records]
    assert not any("X-Forwarded-For" in m for m in messages)
    assert sum("'nope'" in m for m in messages) == 1


async def test_middleware_sends_the_resolved_ip(api: ApiState):
    async with middleware(api, trusted_proxies=["loopback"]) as app:
        await call(
            app,
            ua="GPTBot/1.1",
            headers=[("x-forwarded-for", "192.0.2.66, 203.0.113.7")],
            client_ip="127.0.0.1",
        )
    assert api.decide_bodies and api.decide_bodies[-1]["ip"] == "203.0.113.7"
