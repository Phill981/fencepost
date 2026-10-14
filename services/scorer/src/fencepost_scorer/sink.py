"""Batched ClickHouse HTTP inserts (JSONEachRow) with retry + bounded spill.

The sink POSTs newline-delimited JSON rows to
``<CLICKHOUSE_URL>/?query=INSERT INTO events FORMAT JSONEachRow`` — the same
format and async-insert settings the decide service uses, so rows produced by
either side are interchangeable. Userinfo in CLICKHOUSE_URL
(``http://user:pass@host:8123``) becomes HTTP basic auth, matching the repo
convention.

A batch is never lost silently: each insert is retried with exponential
backoff; if every attempt fails the rows go into a bounded in-memory spill
that is retried in front of the next batch. When the spill overflows, the
oldest rows are dropped and counted (``dropped``).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit, urlunsplit

import httpx

log = logging.getLogger("scorer.sink")

INSERT_QUERY = "INSERT INTO events FORMAT JSONEachRow"


def split_userinfo(url: str) -> tuple[str, tuple[str, str] | None]:
    """Strip ``user:pass@`` from a URL, returning (bare_url, (user, pass) | None)."""
    parts = urlsplit(url)
    if parts.username is None and parts.password is None:
        return url.rstrip("/"), None
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    bare = urlunsplit((parts.scheme, host, parts.path, parts.query, parts.fragment))
    return bare.rstrip("/"), (parts.username or "", parts.password or "")


def encode_rows(rows: list[dict]) -> bytes:
    """Rows as JSONEachRow: one compact JSON object per line."""
    return b"".join(
        json.dumps(r, separators=(",", ":"), ensure_ascii=False).encode() + b"\n" for r in rows
    )


class ClickHouseSink:
    def __init__(
        self,
        clickhouse_url: str,
        *,
        client: httpx.AsyncClient | None = None,
        max_attempts: int = 4,
        base_delay: float = 0.5,
        spill_max_rows: int = 20_000,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.url, self.auth = split_userinfo(clickhouse_url)
        self._client = client or httpx.AsyncClient(timeout=10.0)
        self._owns_client = client is None
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self._spill: deque[dict] = deque()
        self.spill_max_rows = spill_max_rows
        self._sleep = sleep
        self.inserted = 0
        self.dropped = 0

    @property
    def spilled(self) -> int:
        return len(self._spill)

    async def insert(self, rows: list[dict]) -> bool:
        """Insert rows (plus any earlier spill). Returns True when they landed."""
        pending = list(self._spill) + list(rows)
        self._spill.clear()
        if not pending:
            return True
        if await self._post_with_retry(pending):
            self.inserted += len(pending)
            return True
        # Keep the batch for the next attempt, bounded: drop oldest, count it.
        self._spill.extend(pending)
        overflow = len(self._spill) - self.spill_max_rows
        if overflow > 0:
            for _ in range(overflow):
                self._spill.popleft()
            self.dropped += overflow
            log.error("spill overflow: dropped %d oldest rows (total dropped %d)",
                      overflow, self.dropped)
        return False

    async def _post_with_retry(self, rows: list[dict]) -> bool:
        body = encode_rows(rows)
        params = {"query": INSERT_QUERY, "async_insert": "1", "wait_for_async_insert": "0"}
        for attempt in range(1, self.max_attempts + 1):
            try:
                resp = await self._client.post(
                    self.url + "/",
                    params=params,
                    content=body,
                    headers={"Content-Type": "application/x-ndjson"},
                    auth=self.auth,
                )
                if resp.status_code < 300:
                    return True
                log.warning("clickhouse insert rejected (attempt %d/%d): HTTP %d %s",
                            attempt, self.max_attempts, resp.status_code, resp.text[:200])
            except httpx.HTTPError as exc:
                log.warning("clickhouse insert failed (attempt %d/%d): %r",
                            attempt, self.max_attempts, exc)
            if attempt < self.max_attempts:
                await self._sleep(self.base_delay * 2 ** (attempt - 1))
        log.error("clickhouse insert gave up after %d attempts; %d rows kept in spill",
                  self.max_attempts, len(rows))
        return False

    async def close(self) -> None:
        if self._spill:
            # Last chance on shutdown: one more full retry cycle.
            await self.insert([])
        if self._owns_client:
            await self._client.aclose()
