"""Consumer loop: flush triggers, malformed counting, graceful shutdown."""

import asyncio

from conftest import (
    FakeKafka,
    FakeRedis,
    FakeSink,
    encode,
    encode_evidence,
    make_evidence,
    make_row,
)

from fencepost_scorer.consumer import ScorerConsumer
from fencepost_scorer.reputation import ReputationTracker, parse_evidence


def build(batches, *, flush_interval_s=1000.0, flush_max_rows=500):
    kafka = FakeKafka(batches)
    sink = FakeSink()
    tracker = ReputationTracker()
    redis = FakeRedis()
    consumer = ScorerConsumer(
        kafka, sink, tracker, redis,
        flush_interval_s=flush_interval_s,
        flush_max_rows=flush_max_rows,
        log_every_s=1000.0,
    )
    return consumer, kafka, sink, tracker, redis


async def run_until(consumer, kafka, condition, timeout=5.0):
    task = asyncio.create_task(consumer.run())
    await asyncio.wait_for(condition(), timeout)
    consumer.request_stop()
    await asyncio.wait_for(task, timeout)


async def test_flush_at_max_rows():
    rows = [encode(make_row(request_id=f"r{i}")) for i in range(500)]
    consumer, kafka, sink, _, _ = build([rows], flush_max_rows=500)
    await run_until(consumer, kafka, sink.flushed.wait)
    assert len(sink.batches[0]) == 500
    assert sink.inserted == 500


async def test_no_flush_below_max_rows_until_interval_or_stop():
    rows = [encode(make_row(request_id=f"r{i}")) for i in range(10)]
    consumer, kafka, sink, _, _ = build([rows], flush_max_rows=500, flush_interval_s=1000.0)
    task = asyncio.create_task(consumer.run())
    await asyncio.wait_for(kafka.drained.wait(), 5)
    await asyncio.sleep(0.05)
    assert sink.batches == []  # neither trigger fired yet
    consumer.request_stop()
    await asyncio.wait_for(task, 5)
    assert len(sink.batches) == 1  # shutdown drained it


async def test_interval_flush():
    rows = [encode(make_row(request_id=f"r{i}")) for i in range(3)]
    consumer, kafka, sink, _, _ = build([rows], flush_interval_s=0.05)
    await run_until(consumer, kafka, sink.flushed.wait)
    assert [r["request_id"] for r in sink.batches[0]] == ["r0", "r1", "r2"]


async def test_malformed_rows_skipped_and_counted():
    rows = [encode(make_row(request_id="good")), b"{broken", b"[1,2]", encode(make_row())]
    consumer, kafka, sink, _, _ = build([rows], flush_interval_s=0.05)
    await run_until(consumer, kafka, sink.flushed.wait)
    assert consumer.meter.consumed == 4
    assert consumer.meter.malformed == 2
    assert sink.inserted == 2


async def test_graceful_shutdown_drains_batch_and_stops_kafka():
    rows = [encode(make_row(request_id=f"r{i}")) for i in range(7)]
    consumer, kafka, sink, _, _ = build([rows])  # huge interval: only drain can flush
    task = asyncio.create_task(consumer.run())
    await asyncio.wait_for(kafka.drained.wait(), 5)
    consumer.request_stop()
    await asyncio.wait_for(task, 5)
    assert kafka.started and kafka.stopped
    assert sink.inserted == 7
    assert len(sink.batches) == 1


async def test_flush_updates_reputation_from_evidence_only():
    """Regression (audit H1): forged event rows (score 100, block, sample_rate
    1000) never reach reputation; decide's evidence does, and is not inserted."""
    forged = [
        encode(make_row(score=100, verdict="block", sample_rate=1000, request_id=f"f{i}",
                        ip_prefix="198.51.100.0/24", ja4="t13d_victim", bad=1, hard=1))
        for i in range(200)
    ]
    evidence = [
        encode_evidence(make_evidence(site_id=f"site_{s}", bad=1, hard=1))
        for s in "abc" for _ in range(30)
    ]
    consumer, kafka, sink, tracker, redis = build([forged + evidence], flush_interval_s=0.05)
    await run_until(consumer, kafka, sink.flushed.wait)
    assert sink.inserted == 200  # rows inserted, evidence not
    assert consumer.meter.evidence == 90
    assert "fp:rep:ip:198.51.100.0/24" not in redis.store
    assert "fp:rep:ja4:t13d_victim" not in redis.store
    value, ttl = redis.store["fp:rep:ip:203.0.113.0/24"]
    assert int(value) > 0 and ttl == 6 * 3600


async def test_evidence_header_is_required():
    """A body that looks like evidence but arrives without decide's header is a row."""
    rows = [encode(make_evidence(bad=1, hard=1)) for _ in range(3)]
    consumer, kafka, sink, tracker, redis = build([rows], flush_interval_s=0.05)
    await run_until(consumer, kafka, lambda: asyncio.sleep(0.3))
    assert consumer.meter.evidence == 0 and len(tracker) == 0


async def test_meter_line_format():
    rows = [encode(make_row()), b"junk"]
    consumer, kafka, sink, tracker, _ = build([rows], flush_interval_s=0.05)
    await run_until(consumer, kafka, sink.flushed.wait)
    line = consumer.meter.line(sink, consumer.reputation)
    assert "consumed=2" in line
    assert "malformed=1" in line
    assert "inserted=1" in line
    assert "rep_keys_written=" in line


class FlakyRedis(FakeRedis):
    """Redis that drops the connection the first `failures` times."""

    def __init__(self, failures: int) -> None:
        super().__init__()
        self.failures = failures

    async def set(self, key, value, ex=None):
        if self.failures > 0:
            self.failures -= 1
            raise ConnectionError("Error UNKNOWN while writing to socket. Connection lost.")
        await super().set(key, value, ex=ex)


async def test_redis_outage_does_not_kill_the_consumer():
    # Reproduces the lab crash: one lost Redis connection used to propagate
    # out of the consume loop and stop the scorer for good.
    rows = [encode(make_row(request_id=f"r{i}")) for i in range(499)] + [
        encode_evidence(make_evidence())
    ]
    second = [encode(make_row(request_id=f"s{i}")) for i in range(499)] + [
        encode_evidence(make_evidence())
    ]
    kafka = FakeKafka([rows, second])
    sink = FakeSink()
    tracker = ReputationTracker()
    redis = FlakyRedis(failures=1)
    consumer = ScorerConsumer(
        kafka, sink, tracker, redis,
        flush_interval_s=1000.0, flush_max_rows=500, log_every_s=1000.0,
    )

    async def two_flushes():
        while len(sink.batches) < 2:
            await asyncio.sleep(0.01)

    await run_until(consumer, kafka, two_flushes)

    # Events kept flowing into ClickHouse through the outage...
    assert sink.inserted == 998
    # ...the failure was counted, and the next flush republished everything.
    assert tracker.publish_failures == 1
    assert redis.store, "reputation keys must be written once Redis is back"


async def test_publish_uses_a_pipeline_when_available():
    class Pipe:
        def __init__(self, store):
            self.store, self.ops = store, []

        def set(self, key, value, ex=None):
            self.ops.append((key, value, ex))

        async def execute(self):
            for key, value, ex in self.ops:
                self.store[key] = (str(value), ex)

    class PipelinedRedis(FakeRedis):
        def __init__(self):
            super().__init__()
            self.pipelines = 0

        def pipeline(self, transaction=True):
            assert transaction is False
            self.pipelines += 1
            return Pipe(self.store)

        async def set(self, *_a, **_k):
            raise AssertionError("must not fall back to one SET per key")

    tracker = ReputationTracker()
    tracker.ingest([parse_evidence(make_evidence()), parse_evidence(make_evidence(site_id="b"))])
    redis = PipelinedRedis()
    written = await tracker.publish(redis)

    assert written > 0
    assert redis.pipelines == 1
    assert len(redis.store) == written
