"""Entrypoint: wire config, Kafka, ClickHouse sink, reputation tracker, Redis.

Run with ``python -m fencepost_scorer.main`` (the Dockerfile's CMD). SIGINT /
SIGTERM trigger a graceful shutdown that drains the in-flight batch.
"""

from __future__ import annotations

import asyncio
import logging
import signal

import redis.asyncio as aioredis
from aiokafka import AIOKafkaConsumer
from aiokafka.errors import KafkaConnectionError

from .config import Config
from .consumer import ScorerConsumer
from .http import serve as serve_http
from .reputation import ReputationTracker
from .sink import ClickHouseSink

log = logging.getLogger("scorer")


async def _start_kafka(cfg: Config) -> AIOKafkaConsumer:
    """Build the consumer, retrying until the broker is reachable."""
    delay = 1.0
    while True:
        consumer = AIOKafkaConsumer(
            cfg.kafka_topic,
            bootstrap_servers=cfg.kafka_brokers,
            group_id=cfg.kafka_group,
            auto_offset_reset="earliest",
            enable_auto_commit=True,
        )
        try:
            await consumer.start()
            return consumer
        except KafkaConnectionError as exc:
            await consumer.stop()
            log.warning("kafka not reachable (%r); retrying in %.0fs", exc, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 15.0)


class _Prestarted:
    """Adapter so ScorerConsumer.run()'s start() is a no-op for a live consumer."""

    def __init__(self, consumer: AIOKafkaConsumer) -> None:
        self._c = consumer

    async def start(self) -> None:  # already started with retry
        return None

    async def stop(self) -> None:
        await self._c.stop()

    async def getmany(self, **kwargs):
        return await self._c.getmany(**kwargs)


async def amain() -> None:
    cfg = Config.from_env()
    log.info(
        "starting: region=%s brokers=%s topic=%s group=%s clickhouse=%s redis=%s",
        cfg.region, cfg.kafka_brokers, cfg.kafka_topic, cfg.kafka_group,
        cfg.clickhouse_url.split("@")[-1], cfg.redis_url,
    )
    kafka = _Prestarted(await _start_kafka(cfg))
    sink = ClickHouseSink(cfg.clickhouse_url)
    tracker = ReputationTracker(
        half_life_s=cfg.rep_half_life_s, ttl_s=cfg.rep_ttl_s,
        min_sites=cfg.rep_min_sites, max_identifiers=cfg.rep_max_ids,
    )
    redis = aioredis.from_url(cfg.redis_url)
    consumer = ScorerConsumer(
        kafka, sink, tracker, redis,
        flush_interval_s=cfg.flush_interval_s,
        flush_max_rows=cfg.flush_max_rows,
        log_every_s=cfg.log_every_s,
    )

    server = None
    if cfg.metrics_port:
        server = await serve_http(consumer, sink, tracker, port=cfg.metrics_port)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, consumer.request_stop)

    try:
        await consumer.run()
    finally:
        if server is not None:
            server.close()
        await sink.close()
        await redis.aclose()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    asyncio.run(amain())


if __name__ == "__main__":
    main()
