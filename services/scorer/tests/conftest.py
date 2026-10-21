"""Shared fakes: no real Kafka, Redis or ClickHouse anywhere in the suite."""

from __future__ import annotations

import asyncio
import json


def make_row(**over) -> dict:
    row = {
        "ts": "2026-10-15 12:00:00.000",
        "site_id": "sim",
        "request_id": "r1",
        "route": "/blog/x",
        "method": "GET",
        "status": 200,
        "family": "ai_training",
        "verified": 1,
        "score": 10,
        "verdict": "allow",
        "mode": "monitor",
        "ip_prefix": "203.0.113.0/24",
        "asn": 64500,
        "country": "US",
        "ja4": "t13d1516h2_abcd_efgh",
        "ua_hash": 1234567890,
        "latency_us": 850,
        "fastpath": 0,
    }
    row.update(over)
    return row


def make_evidence(**over) -> dict:
    """A decide-authored reputation evidence record (decide events.Evidence)."""
    ev = {
        "ts": "2026-10-15 12:00:00.000",
        "site_id": "site_a",
        "ip_prefix": "203.0.113.0/24",
        "ja4": "t13d1516h2_abcd_efgh",
        "bad": 0,
        "hard": 0,
    }
    ev.update(over)
    return ev


EVIDENCE_HEADERS = [("fp-kind", b"evidence")]


class Evidence(bytes):
    """A message value that FakeKafka delivers with decide's evidence header."""


class FakeMsg:
    def __init__(self, value: bytes, headers=None) -> None:
        self.value = value
        self.headers = headers or []


class FakeKafka:
    """aiokafka-shaped consumer fed from a list of message batches."""

    def __init__(self, batches: list[list[bytes]] | None = None) -> None:
        self._batches = [list(b) for b in (batches or [])]
        self.started = False
        self.stopped = False
        self.drained = asyncio.Event()

    async def start(self) -> None:
        self.started = True

    async def stop(self) -> None:
        self.stopped = True

    async def getmany(self, timeout_ms: int = 0, max_records: int | None = None) -> dict:
        await asyncio.sleep(0)
        if self._batches:
            values = self._batches.pop(0)
            return {
                ("fencepost.events", 0): [
                    FakeMsg(v, EVIDENCE_HEADERS if isinstance(v, Evidence) else None)
                    for v in values
                ]
            }
        self.drained.set()
        await asyncio.sleep(min(timeout_ms, 20) / 1000)
        return {}


class FakeSink:
    def __init__(self) -> None:
        self.batches: list[list[dict]] = []
        self.inserted = 0
        self.dropped = 0
        self.flushed = asyncio.Event()

    @property
    def spilled(self) -> int:
        return 0

    async def insert(self, rows: list[dict]) -> bool:
        self.batches.append(list(rows))
        self.inserted += len(rows)
        self.flushed.set()
        return True

    async def close(self) -> None:
        pass


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, tuple[str, int | None]] = {}

    async def set(self, key: str, value, ex: int | None = None) -> None:
        self.store[key] = (str(value), ex)


def encode(row: dict) -> bytes:
    return json.dumps(row).encode()


def encode_evidence(ev: dict) -> Evidence:
    return Evidence(json.dumps(ev).encode())
