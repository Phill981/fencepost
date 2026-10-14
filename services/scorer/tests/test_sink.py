"""ClickHouse sink: payload format, auth from URL userinfo, retry, spill."""

import base64
import json

import httpx
import pytest
from conftest import make_row

from fencepost_scorer.sink import ClickHouseSink, encode_rows, split_userinfo


async def no_sleep(_s: float) -> None:
    return None


def make_sink(handler, url="http://fp:fencepost@clickhouse:8123", **kw):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return ClickHouseSink(url, client=client, sleep=no_sleep, **kw)


def test_split_userinfo():
    assert split_userinfo("http://fp:secret@ch:8123") == ("http://ch:8123", ("fp", "secret"))
    assert split_userinfo("http://ch:8123/") == ("http://ch:8123", None)


def test_encode_rows_is_jsoneachrow():
    rows = [make_row(request_id="a"), make_row(request_id="b")]
    lines = encode_rows(rows).decode().splitlines()
    assert len(lines) == 2
    assert [json.loads(line) for line in lines] == rows


@pytest.mark.asyncio
async def test_insert_sends_jsoneachrow_with_basic_auth():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    sink = make_sink(handler)
    rows = [make_row(request_id="a"), make_row(request_id="b")]
    assert await sink.insert(rows) is True

    assert len(seen) == 1
    req = seen[0]
    assert req.url.params["query"] == "INSERT INTO events FORMAT JSONEachRow"
    expected = "Basic " + base64.b64encode(b"fp:fencepost").decode()
    assert req.headers["authorization"] == expected
    body_rows = [json.loads(line) for line in req.content.decode().splitlines()]
    assert body_rows == rows
    assert sink.inserted == 2


@pytest.mark.asyncio
async def test_retry_with_backoff_then_success():
    statuses = [500, 500, 200]
    slept: list[float] = []

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(statuses.pop(0))

    async def rec_sleep(s: float) -> None:
        slept.append(s)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    sink = ClickHouseSink(
        "http://fp:fencepost@ch:8123", client=client, sleep=rec_sleep, base_delay=0.5
    )
    assert await sink.insert([make_row()]) is True
    assert slept == [0.5, 1.0]  # exponential backoff
    assert sink.inserted == 1


@pytest.mark.asyncio
async def test_failed_batch_goes_to_spill_and_is_retried_next_insert():
    mode = {"fail": True}

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(500 if mode["fail"] else 200)

    sink = make_sink(handler, max_attempts=2)
    rows = [make_row(request_id=f"r{i}") for i in range(3)]
    assert await sink.insert(rows) is False
    assert sink.spilled == 3
    assert sink.inserted == 0
    assert sink.dropped == 0

    mode["fail"] = False
    new_row = make_row(request_id="new")
    assert await sink.insert([new_row]) is True
    assert sink.spilled == 0
    assert sink.inserted == 4  # spill flushed in front of the new batch


@pytest.mark.asyncio
async def test_spill_is_bounded_and_drops_oldest_with_counter():
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    sink = make_sink(handler, max_attempts=1, spill_max_rows=5)
    rows = [make_row(request_id=f"r{i}") for i in range(8)]
    assert await sink.insert(rows) is False
    assert sink.spilled == 5
    assert sink.dropped == 3
    # The oldest rows were dropped; the newest kept.
    assert [r["request_id"] for r in sink._spill] == ["r3", "r4", "r5", "r6", "r7"]
