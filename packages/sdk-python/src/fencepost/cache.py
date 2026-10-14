"""A small bounded TTL cache for verdicts (per ip+ua)."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any


class BoundedTTLCache:
    """Dict-backed TTL cache, bounded by evicting the oldest insertions.

    Not thread-safe; the SDK only touches it from the event loop.
    """

    def __init__(self, max_size: int = 10_000, clock: Callable[[], float] = time.monotonic):
        self._max_size = max(1, max_size)
        self._clock = clock
        self._data: dict[str, tuple[float, Any]] = {}

    def __len__(self) -> int:
        return len(self._data)

    def get(self, key: str) -> Any | None:
        item = self._data.get(key)
        if item is None:
            return None
        expires, value = item
        if self._clock() >= expires:
            del self._data[key]
            return None
        return value

    def set(self, key: str, value: Any, ttl: float) -> None:
        if ttl <= 0:
            return
        self._data.pop(key, None)
        while len(self._data) >= self._max_size:
            # dicts preserve insertion order: drop the oldest entry.
            self._data.pop(next(iter(self._data)))
        self._data[key] = (self._clock() + ttl, value)
