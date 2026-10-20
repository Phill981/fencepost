"""Sampled, batched event reporting to POST /v1/events.

The reporter must never raise and never block a request: ``record`` only
appends to an in-memory queue; a background task flushes every 5 seconds or
as soon as 50 events are queued, whichever comes first.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

import httpx

logger = logging.getLogger("fencepost.events")


class EventReporter:
    def __init__(
        self,
        client: httpx.AsyncClient,
        get_jwt: Callable[[], str | None],
        *,
        flush_interval: float = 5.0,
        max_batch: int = 50,
        allow_sample_rate: int = 10,
        max_queue: int = 1_000,
    ) -> None:
        self._client = client
        self._get_jwt = get_jwt
        self._flush_interval = flush_interval
        self._max_batch = max(1, max_batch)
        self._allow_sample_rate = max(1, allow_sample_rate)
        self._max_queue = max_queue
        self._queue: list[dict[str, Any]] = []
        self._allow_seen = 0
        self._wake = asyncio.Event()
        #: ``time.monotonic()`` of the last batch sent with a license, or None.
        self.last_flush_at: float | None = None

    def record(self, event: dict[str, Any], verdict: str) -> None:
        """Queue one event; allows are sampled 1-in-N. Never raises.

        Each queued row carries ``sample_rate``: how many requests it stands
        for (N for a sampled allow, 1 for every non-allow), so aggregates can
        scale counts back up honestly.
        """
        try:
            sample_rate = 1
            # A charged pay-per-crawl allow is never sampled away.
            if verdict == "allow" and event.get("charged") is not True:
                self._allow_seen += 1
                if (self._allow_seen - 1) % self._allow_sample_rate != 0:
                    return
                sample_rate = self._allow_sample_rate
            if len(self._queue) >= self._max_queue:
                self._queue.pop(0)  # shed oldest rather than grow unbounded
            self._queue.append({**event, "sample_rate": sample_rate})
            if len(self._queue) >= self._max_batch:
                self._wake.set()
        except Exception:
            logger.debug("failed to record event", exc_info=True)

    @property
    def pending(self) -> int:
        return len(self._queue)

    async def run(self) -> None:
        """Background loop: flush on the timer or when a batch fills up."""
        while True:
            try:
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=self._flush_interval)
                except TimeoutError:
                    pass
                self._wake.clear()
                await self.flush()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.debug("event flush loop error", exc_info=True)

    async def flush(self) -> None:
        """Send everything queued. Failures drop the batch; never raises."""
        if not self._queue:
            return
        batch, self._queue = self._queue, []
        try:
            jwt = self._get_jwt()
            headers = {"Authorization": f"Bearer {jwt}"} if jwt else {}
            if jwt:
                self.last_flush_at = time.monotonic()
            await self._client.post(
                "/v1/events", json={"events": batch}, headers=headers, timeout=5.0
            )
        except Exception:
            logger.debug("event flush failed; dropped %d events", len(batch), exc_info=True)

    async def aclose(self) -> None:
        """Best-effort final flush (the owner cancels the run() task)."""
        try:
            await self.flush()
        except Exception:
            logger.debug("final event flush failed", exc_info=True)
