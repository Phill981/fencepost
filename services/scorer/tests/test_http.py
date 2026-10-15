"""The scorer's health and metrics endpoint."""

import asyncio

import pytest

from fencepost_scorer.http import render_metrics, serve


class FakeMeter:
    consumed = 120
    malformed = 3


class FakeConsumer:
    meter = FakeMeter()


class FakeSink:
    inserted = 117
    spilled = 2
    dropped = 1


class FakeReputation:
    keys_written = 42


def test_render_metrics_exposes_every_counter():
    body = render_metrics(
        consumed=120, inserted=117, malformed=3, rep_keys=42, spilled=2, dropped=1
    )
    for name, value in [
        ("fencepost_scorer_consumed_total", "120"),
        ("fencepost_scorer_inserted_total", "117"),
        ("fencepost_scorer_malformed_total", "3"),
        ("fencepost_scorer_reputation_keys_total", "42"),
        ("fencepost_scorer_spilled_total", "2"),
        ("fencepost_scorer_dropped_total", "1"),
    ]:
        assert f"# TYPE {name} counter" in body
        assert f"{name} {value}" in body
    assert body.endswith("\n")


async def request(port: int, path: str) -> str:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
    await writer.drain()
    data = await reader.read()
    writer.close()
    return data.decode()


@pytest.fixture
async def server():
    srv = await serve(FakeConsumer(), FakeSink(), FakeReputation(), host="127.0.0.1", port=0)
    port = srv.sockets[0].getsockname()[1]
    yield port
    srv.close()


async def test_healthz(server):
    response = await request(server, "/healthz")
    assert response.startswith("HTTP/1.1 200 OK")
    assert '{"ok":true}' in response


async def test_metrics_endpoint_serves_live_counters(server):
    response = await request(server, "/metrics")
    assert response.startswith("HTTP/1.1 200 OK")
    assert "text/plain" in response
    assert "fencepost_scorer_consumed_total 120" in response
    assert "fencepost_scorer_reputation_keys_total 42" in response


async def test_unknown_path_is_404(server):
    response = await request(server, "/nope")
    assert response.startswith("HTTP/1.1 404 Not Found")
