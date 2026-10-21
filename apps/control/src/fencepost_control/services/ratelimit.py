"""Fixed-window rate limits: Redis when configured, process memory otherwise.

A limit is ``(name, key, limit, window_s)``; the counter key is
``fp:rl:<name>:<key>:<window index>``. Redis keeps the counters shared across
replicas (INCR + EXPIRE in one pipeline). Without ``FENCEPOST_REDIS_URL``, or
while Redis errors, each process counts on its own, so with N replicas the
effective limit is up to N times the configured one — still a hard ceiling on
brute force, just a looser one.

Exceeding a limit raises :class:`RateLimited`; :func:`enforce` turns it into
a 429 with ``Retry-After`` (seconds until the window resets).
"""

import logging
import time
from dataclasses import dataclass

from fastapi import HTTPException, Request

log = logging.getLogger("fencepost.ratelimit")


class RateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


@dataclass
class _Hit:
    count: int
    retry_after: int


class MemoryCounters:
    """Per-process fixed-window counters (expired windows are swept lazily)."""

    def __init__(self) -> None:
        self._counts: dict[str, tuple[int, float]] = {}
        self._next_sweep = 0.0

    async def incr(self, key: str, window_s: int, now: float) -> int:
        if now >= self._next_sweep:
            self._counts = {k: v for k, v in self._counts.items() if v[1] > now}
            self._next_sweep = now + 60
        count, expires = self._counts.get(key, (0, now + window_s))
        count += 1
        self._counts[key] = (count, expires)
        return count

    async def get(self, key: str, now: float) -> int:
        count, expires = self._counts.get(key, (0, now))
        return count if expires > now else 0


class RedisCounters:
    def __init__(self, url: str) -> None:
        import redis.asyncio as redis

        self._redis = redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)

    async def incr(self, key: str, window_s: int, now: float) -> int:
        pipe = self._redis.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_s + 1)
        count, _ = await pipe.execute()
        return int(count)

    async def get(self, key: str, now: float) -> int:
        value = await self._redis.get(key)
        return int(value or 0)


class RateLimiter:
    def __init__(self, redis_url: str = "", enabled: bool = True) -> None:
        self.enabled = enabled
        self.memory = MemoryCounters()
        self.redis = RedisCounters(redis_url) if redis_url else None
        self._clock = time.time

    async def hit(self, name: str, key: str, window_s: int) -> _Hit:
        now = self._clock()
        window = int(now // window_s)
        counter = f"fp:rl:{name}:{key}:{window}"
        retry_after = max(1, int((window + 1) * window_s - now))
        count = None
        if self.redis is not None:
            try:
                count = await self.redis.incr(counter, window_s, now)
            except Exception as exc:  # Redis down: keep limiting, per process
                log.warning("rate limit redis error (%s); using memory counters", exc)
        if count is None:
            count = await self.memory.incr(counter, window_s, now)
        return _Hit(count=count, retry_after=retry_after)

    async def peek(self, name: str, key: str, window_s: int) -> _Hit:
        """The current window's count without adding to it."""
        now = self._clock()
        window = int(now // window_s)
        counter = f"fp:rl:{name}:{key}:{window}"
        retry_after = max(1, int((window + 1) * window_s - now))
        count = None
        if self.redis is not None:
            try:
                count = await self.redis.get(counter, now)
            except Exception as exc:
                log.warning("rate limit redis error (%s); using memory counters", exc)
        if count is None:
            count = await self.memory.get(counter, now)
        return _Hit(count=count, retry_after=retry_after)

    async def check(self, name: str, key: str, limit: int, window_s: int) -> None:
        if not self.enabled or limit <= 0:
            return
        hit = await self.hit(name, key, window_s)
        if hit.count > limit:
            raise RateLimited(hit.retry_after)


def client_ip(request: Request) -> str:
    """The caller's IP: the socket peer, or X-Forwarded-For behind trusted proxies."""
    hops = request.app.state.settings.trusted_proxy_hops
    if hops > 0:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",")]
        chain = [p for p in chain if p]
        if chain:
            return chain[-hops] if len(chain) >= hops else chain[0]
    return request.client.host if request.client else "unknown"


async def enforce(request: Request, name: str, key: str, limit: int, window_s: int) -> None:
    """Count one request against a limit; 429 + Retry-After when it is exceeded."""
    limiter: RateLimiter = request.app.state.rate_limiter
    try:
        await limiter.check(name, key, limit, window_s)
    except RateLimited as exc:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Try again later.",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
