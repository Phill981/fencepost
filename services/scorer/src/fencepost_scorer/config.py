"""Environment-driven configuration for the scorer.

Every knob is a plain environment variable (no prefix magic):

  KAFKA_BROKERS      comma-separated bootstrap servers   (default: localhost:19092)
  KAFKA_TOPIC        topic to consume                    (default: fencepost.events)
  KAFKA_GROUP        consumer group id                   (default: fencepost-scorer)
  CLICKHOUSE_URL     http(s)://user:pass@host:8123 — userinfo becomes basic auth,
                     same convention as the rest of the repo (default: http://localhost:8123)
  REDIS_URL          redis://host:6379/0                 (default: redis://localhost:6379/0)
  FLUSH_INTERVAL_S   max seconds between flushes         (default: 2)
  FLUSH_MAX_ROWS     flush when this many rows buffered  (default: 500)
  LOG_EVERY_S        metering log cadence                (default: 30)
  REP_TTL_S          TTL on fp:rep:* keys                (default: 21600 = 6 h)
  REP_HALF_LIFE_S    reputation decay half-life          (default: 7200 = 2 h)
  REGION             data region this scorer serves      (default: eu)
  REP_MIN_SITES      distinct sites that must report bad evidence before an
                     identifier gets a reputation          (default: 3)
  REP_MAX_IDS        identifiers tracked in memory         (default: 200000)

Data residency: run one scorer per data region, each consuming only its
region's topic and writing only its region's ClickHouse and Redis. For a
non-default REGION the topic and group default to ``fencepost.events.<region>``
and ``fencepost-scorer-<region>`` (decide's ``KAFKA_TOPIC_<REGION>``), so a us
scorer configured with only REGION=us can never consume the eu topic.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    kafka_brokers: str = "localhost:19092"
    kafka_topic: str = "fencepost.events"
    kafka_group: str = "fencepost-scorer"
    clickhouse_url: str = "http://localhost:8123"
    redis_url: str = "redis://localhost:6379/0"
    flush_interval_s: float = 2.0
    flush_max_rows: int = 500
    log_every_s: float = 30.0
    rep_ttl_s: int = 6 * 3600
    rep_half_life_s: float = 2 * 3600.0
    #: Health/metrics port; 0 disables the endpoint.
    metrics_port: int = 9100
    #: Data region this instance serves (labels logs; picks topic/group defaults).
    region: str = "eu"
    #: Distinct sites needed before shared reputation condemns an identifier.
    rep_min_sites: int = 3
    #: Bound on tracked identifiers (lowest volume evicted first).
    rep_max_ids: int = 200_000

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Config:
        e = os.environ if env is None else env
        d = cls()
        region = (e.get("REGION") or d.region).strip().lower() or d.region
        topic, group = d.kafka_topic, d.kafka_group
        if region != d.region:
            topic, group = f"{topic}.{region}", f"{group}-{region}"
        return cls(
            region=region,
            kafka_brokers=e.get("KAFKA_BROKERS", d.kafka_brokers),
            kafka_topic=e.get("KAFKA_TOPIC", topic),
            kafka_group=e.get("KAFKA_GROUP", group),
            clickhouse_url=e.get("CLICKHOUSE_URL", d.clickhouse_url),
            redis_url=e.get("REDIS_URL", d.redis_url),
            flush_interval_s=float(e.get("FLUSH_INTERVAL_S", d.flush_interval_s)),
            flush_max_rows=int(e.get("FLUSH_MAX_ROWS", d.flush_max_rows)),
            log_every_s=float(e.get("LOG_EVERY_S", d.log_every_s)),
            rep_ttl_s=int(e.get("REP_TTL_S", d.rep_ttl_s)),
            rep_half_life_s=float(e.get("REP_HALF_LIFE_S", d.rep_half_life_s)),
            metrics_port=int(e.get("METRICS_PORT", d.metrics_port)),
            rep_min_sites=max(1, int(e.get("REP_MIN_SITES", d.rep_min_sites))),
            rep_max_ids=max(1, int(e.get("REP_MAX_IDS", d.rep_max_ids))),
        )
