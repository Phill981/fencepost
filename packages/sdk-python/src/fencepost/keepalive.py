"""Idle keep-alive: tell decide an installed SDK is still there.

Without traffic the SDK makes no authenticated call, so the dashboard would
show an idle site as stale. About every 5 minutes (+-10 %), and only when no
decide call or event batch went out in that time, ``POST /v1/heartbeat``
with the license JWT. Runs as an asyncio task on the server's loop (it never
keeps the process alive), never raises, never touches the request path.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import time
from collections.abc import Callable, Mapping

import httpx

logger = logging.getLogger("fencepost.keepalive")

INTERVAL = 300.0
TIMEOUT = 5.0
JITTER = 0.1


def unavailable_reason(env: Mapping[str, str] | None = None) -> str | None:
    """Why no background task can run between requests here, or None."""
    env = os.environ if env is None else env
    if env.get("AWS_LAMBDA_FUNCTION_NAME") or env.get("FUNCTION_TARGET"):
        return "serverless function: frozen between invocations; the site reports while it serves traffic"
    return None


class KeepAlive:
    def __init__(
        self,
        client: httpx.AsyncClient,
        get_jwt: Callable[[], str | None],
        last_contact: Callable[[], float | None],
        *,
        interval: float = INTERVAL,
        timeout: float = TIMEOUT,
    ) -> None:
        self._client = client
        self._get_jwt = get_jwt
        self._last_contact = last_contact
        self.interval = max(0.001, interval)
        self._timeout = timeout
        self.sent = 0
        self.failed = 0
        self.last_error: str | None = None

    async def tick(self) -> None:
        """One keep-alive, if due. Never raises (except cancellation)."""
        try:
            jwt = self._get_jwt()
            if not jwt:
                return  # no license yet (or 402): the license retry handles that
            last = self._last_contact()
            if last is not None and time.monotonic() - last < self.interval * (1 - JITTER):
                return
            self.sent += 1
            async with asyncio.timeout(self._timeout):
                response = await self._client.post(
                    "/v1/heartbeat",
                    headers={"Authorization": f"Bearer {jwt}"},
                    timeout=self._timeout,
                )
            if 200 <= response.status_code < 300:
                self.last_error = None
            else:
                self.failed += 1
                self.last_error = f"heartbeat returned HTTP {response.status_code}"
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # fail silently
            self.failed += 1
            self.last_error = type(exc).__name__
            logger.debug("keep-alive failed", exc_info=True)

    async def run(self) -> None:
        while True:
            await asyncio.sleep(self.interval * random.uniform(1 - JITTER, 1 + JITTER))
            await self.tick()
