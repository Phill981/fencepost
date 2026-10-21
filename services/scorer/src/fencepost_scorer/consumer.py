"""Kafka consumer loop: batch rows, flush to ClickHouse + reputation, meter.

Consumes KAFKA_TOPIC (consumer group ``fencepost-scorer``, offset reset
``earliest``), parses each message tolerantly (malformed JSON or non-object
messages are skipped and counted), and flushes the batch every
``flush_interval_s`` seconds or ``flush_max_rows`` messages, whichever comes
first. Every 30 s one metering line is logged. On shutdown the in-flight
batch is drained before the consumer stops.

Two kinds of message share the topic (reputation.py has the trust model):

* event rows (no header): tenant-reported analytics, inserted into ClickHouse
  and never counted towards shared reputation;
* evidence (header ``fp-kind: evidence``, set only by decide's producer):
  decide's own per-decision conclusions, folded into reputation and never
  inserted.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass

from .reputation import parse_evidence

log = logging.getLogger("scorer.consumer")

REQUIRED_FIELDS = ("ts", "site_id")

#: Kafka header decide sets on its reputation evidence (decide
#: internal/events/evidence.go EvidenceHeader / EvidenceKind).
EVIDENCE_HEADER = "fp-kind"
EVIDENCE_KIND = b"evidence"


def is_evidence(msg) -> bool:
    """True for a decide-authored evidence message (by its header, never its body)."""
    for key, value in getattr(msg, "headers", None) or ():
        if key == EVIDENCE_HEADER and value == EVIDENCE_KIND:
            return True
    return False


def parse_json_object(value: bytes | str) -> dict | None:
    try:
        if isinstance(value, bytes | bytearray):
            value = value.decode("utf-8")
        row = json.loads(value)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return row if isinstance(row, dict) else None

#: Upper bound on the per-row weight (``sample_rate``) a producer may claim;
#: mirrors services/decide/internal/events.MaxSampleRate.
MAX_SAMPLE_RATE = 1000


def _coerce_optional(row: dict) -> None:
    """Keep the optional v0.2 fields insertable without inventing them.

    ``referer_host`` (cross-site Referer host only) and ``sample_rate`` (how
    many requests the row stands for) are left absent when a producer did not
    send them — ClickHouse fills the column DEFAULTs ('' and 1), and an older
    table without the columns skips them. When present but mistyped they are
    repaired rather than failing the whole batch insert.
    """
    if "referer_host" in row and not isinstance(row["referer_host"], str):
        row["referer_host"] = ""
    if "sample_rate" in row:
        rate = row["sample_rate"]
        if isinstance(rate, bool) or not isinstance(rate, int | float) or rate != rate:
            rate = 1
        row["sample_rate"] = int(min(max(rate, 1), MAX_SAMPLE_RATE))


def parse_row(value: bytes | str) -> dict | None:
    """Parse one Kafka message into an events row; None when malformed."""
    row = parse_json_object(value)
    if row is None:
        return None
    for field in REQUIRED_FIELDS:
        if not isinstance(row.get(field), str) or not row[field]:
            return None
    _coerce_optional(row)
    return row


@dataclass
class Meter:
    consumed: int = 0
    malformed: int = 0
    evidence: int = 0

    def line(self, sink, reputation) -> str:
        return (
            f"consumed={self.consumed} inserted={sink.inserted} "
            f"malformed={self.malformed} evidence={self.evidence} "
            f"rep_keys_written={reputation.keys_written} "
            f"spill={sink.spilled} dropped={sink.dropped}"
        )


class ScorerConsumer:
    """Drives one consume/flush loop over an (aio)kafka-shaped consumer.

    ``kafka`` must expose ``start()``, ``stop()`` and
    ``getmany(timeout_ms=..., max_records=...)`` (aiokafka's interface), which
    lets tests substitute a fake.
    """

    def __init__(
        self,
        kafka,
        sink,
        reputation,
        redis,
        *,
        flush_interval_s: float = 2.0,
        flush_max_rows: int = 500,
        log_every_s: float = 30.0,
        clock=time.monotonic,
    ) -> None:
        self.kafka = kafka
        self.sink = sink
        self.reputation = reputation
        self.redis = redis
        self.flush_interval_s = flush_interval_s
        self.flush_max_rows = flush_max_rows
        self.log_every_s = log_every_s
        self._clock = clock
        self.meter = Meter()
        self._batch: list[dict] = []
        self._evidence: list[dict] = []
        self._stop = asyncio.Event()

    def request_stop(self) -> None:
        self._stop.set()

    async def _flush(self) -> None:
        if not self._batch and not self._evidence:
            return
        batch, self._batch = self._batch, []
        evidence, self._evidence = self._evidence, []
        if batch:
            await self.sink.insert(batch)
        self.reputation.ingest(evidence)
        try:
            await self.reputation.publish(self.redis)
        except Exception:
            # Redis being briefly away must not kill the consumer. The
            # aggregates stay in memory and every flush writes the full
            # snapshot, so the next successful publish catches up.
            self.reputation.publish_failures += 1
            log.warning("reputation publish failed; will retry on the next flush", exc_info=True)

    async def run(self) -> None:
        await self.kafka.start()
        last_flush = self._clock()
        last_log = last_flush
        try:
            while not self._stop.is_set():
                poll_ms = max(int(self.flush_interval_s * 1000 / 4), 50)
                result = await self.kafka.getmany(
                    timeout_ms=poll_ms, max_records=self.flush_max_rows
                )
                for _tp, messages in result.items():
                    for msg in messages:
                        self.meter.consumed += 1
                        if is_evidence(msg):
                            obj = parse_json_object(msg.value)
                            ev = parse_evidence(obj) if obj is not None else None
                            if ev is None:
                                self.meter.malformed += 1
                                continue
                            self.meter.evidence += 1
                            self._evidence.append(ev)
                            continue
                        row = parse_row(msg.value)
                        if row is None:
                            self.meter.malformed += 1
                            continue
                        self._batch.append(row)
                now = self._clock()
                pending = len(self._batch) + len(self._evidence)
                if pending >= self.flush_max_rows or (
                    pending and now - last_flush >= self.flush_interval_s
                ):
                    await self._flush()
                    last_flush = now
                if now - last_log >= self.log_every_s:
                    log.info("meter: %s", self.meter.line(self.sink, self.reputation))
                    last_log = now
        finally:
            # Graceful shutdown: drain the in-flight batch, then release the group.
            await self._flush()
            await self.kafka.stop()
            log.info("stopped; final meter: %s", self.meter.line(self.sink, self.reputation))
