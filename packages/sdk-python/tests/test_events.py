import asyncio

import httpx
from conftest import ApiState, BrokenTransport

from fencepost.events import EventReporter


def make_reporter(api: ApiState, **kwargs) -> EventReporter:
    client = httpx.AsyncClient(base_url="https://api.fencepost.test", transport=api.transport())
    return EventReporter(client, lambda: "jwt-token", **kwargs)


async def test_allow_sampling_one_in_ten(api: ApiState):
    reporter = make_reporter(api)
    for i in range(20):
        reporter.record({"n": i}, "allow")
    assert reporter.pending == 2  # events 1 and 11


async def test_non_allow_always_recorded(api: ApiState):
    reporter = make_reporter(api)
    for verdict in ("block", "limit", "tarpit", "cache", "block"):
        reporter.record({"v": verdict}, verdict)
    assert reporter.pending == 5


async def test_flush_posts_batch_and_clears(api: ApiState):
    reporter = make_reporter(api)
    reporter.record({"v": "block"}, "block")
    reporter.record({"v": "limit"}, "limit")
    await reporter.flush()
    assert reporter.pending == 0
    assert len(api.event_batches) == 1
    assert [e["v"] for e in api.event_batches[0]] == ["block", "limit"]


async def test_flush_never_raises_on_transport_error(api: ApiState):
    client = httpx.AsyncClient(base_url="https://api.fencepost.test", transport=BrokenTransport())
    reporter = EventReporter(client, lambda: "jwt")
    reporter.record({"v": "block"}, "block")
    await reporter.flush()  # must not raise
    assert reporter.pending == 0  # batch dropped, queue bounded


async def test_batch_size_triggers_flush_before_timer(api: ApiState):
    reporter = make_reporter(api, flush_interval=60.0, max_batch=5)
    task = asyncio.create_task(reporter.run())
    try:
        for _ in range(5):
            reporter.record({"v": "block"}, "block")
        await asyncio.sleep(0.05)  # far less than the 60 s timer
        assert len(api.event_batches) == 1
        assert len(api.event_batches[0]) == 5
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_timer_flush(api: ApiState):
    reporter = make_reporter(api, flush_interval=0.02, max_batch=50)
    task = asyncio.create_task(reporter.run())
    try:
        reporter.record({"v": "block"}, "block")
        await asyncio.sleep(0.1)
        assert len(api.event_batches) >= 1
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_queue_is_bounded(api: ApiState):
    reporter = make_reporter(api, max_queue=10, max_batch=1000)
    for i in range(50):
        reporter.record({"n": i}, "block")
    assert reporter.pending == 10
