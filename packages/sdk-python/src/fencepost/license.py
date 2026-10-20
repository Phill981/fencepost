"""License refresh: the secret key buys a short-lived JWT and a tables version.

* On startup and every 6 hours: ``GET /v1/license`` with the secret key.
* No license at all yet (the startup fetch failed): retried after 5 s,
  doubling, at most 5 minutes apart, each wait +-20 % (the same schedule in
  every SDK), instead of waiting for the 6-hour refresh.
* HTTP 402 -> the SDK becomes a no-op and logs a warning at most hourly.
* API unreachable -> keep the cached JWT until it expires, then no-op.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import random
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

logger = logging.getLogger("fencepost.license")

WARN_INTERVAL = 3600.0
#: First retry delay while no license has been obtained yet; doubles per try.
BOOTSTRAP_RETRY = 5.0
#: Cap of that delay.
BOOTSTRAP_RETRY_MAX = 300.0
#: Budget of one license fetch.
FETCH_TIMEOUT = 5.0


def retry_delay(
    attempt: int, base: float = BOOTSTRAP_RETRY, cap: float = BOOTSTRAP_RETRY_MAX
) -> float:
    """Delay before bootstrap retry ``attempt`` (0-based): capped doubling, +-20 % jitter."""
    delay = min(max(base, cap), base * 2 ** min(attempt, 30))
    return delay * random.uniform(0.8, 1.2)


def jwt_expiry(token: str) -> float | None:
    """Read ``exp`` from a JWT payload without verifying the signature."""
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return None
        payload = parts[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        exp = data.get("exp")
        return float(exp) if exp is not None else None
    except (ValueError, TypeError, binascii.Error):
        return None


class LicenseManager:
    def __init__(
        self,
        client: httpx.AsyncClient,
        key: str,
        *,
        refresh_interval: float = 6 * 3600.0,
        clock: Callable[[], float] = time.time,
        retry_base: float = BOOTSTRAP_RETRY,
        retry_max: float = BOOTSTRAP_RETRY_MAX,
        fetch_timeout: float = FETCH_TIMEOUT,
    ) -> None:
        self._client = client
        self._key = key
        self._refresh_interval = refresh_interval
        self._retry_base = retry_base
        self._retry_max = retry_max
        self._fetch_timeout = fetch_timeout
        self._clock = clock
        self.jwt: str | None = None
        self.tables: Any = None  # tables version string (or inline tables dict)
        self.disabled = False  # True after a 402
        self._jwt_exp: float | None = None
        self._last_warn = float("-inf")

    async def refresh(self) -> bool:
        """Fetch a fresh license. Network failure keeps the cached JWT.

        True when the API answered with a license (or a 402).
        """
        try:
            async with asyncio.timeout(self._fetch_timeout):
                response = await self._client.get(
                    "/v1/license",
                    headers={"Authorization": f"Bearer {self._key}"},
                    timeout=self._fetch_timeout,
                )
        except Exception:
            logger.debug("license refresh failed; keeping cached license", exc_info=True)
            return False

        if response.status_code == 402:
            self.disabled = True
            self.jwt = None
            self._jwt_exp = None
            self._warn("Fencepost license inactive (402 Payment Required); SDK is now a no-op")
            return True
        if response.status_code != 200:
            logger.debug(
                "license refresh got HTTP %s; keeping cached license", response.status_code
            )
            return False

        try:
            data = response.json()
            token = data.get("jwt")
        except Exception:
            logger.debug("license response was not valid JSON", exc_info=True)
            return False
        if not isinstance(token, str) or not token:
            return False

        self.jwt = token
        self._jwt_exp = jwt_expiry(token)
        self.tables = data.get("tables")
        self.disabled = False
        return True

    def active_jwt(self) -> str | None:
        """The JWT to use right now, or None when the SDK must no-op."""
        if self.disabled:
            self._warn("Fencepost license inactive; requests are passing through unfiltered")
            return None
        if self.jwt is None:
            return None
        if self._jwt_exp is not None and self._clock() >= self._jwt_exp:
            self._warn("Fencepost license JWT expired and API unreachable; SDK is a no-op")
            return None
        return self.jwt

    def _warn(self, message: str) -> None:
        now = self._clock()
        if now - self._last_warn >= WARN_INTERVAL:
            self._last_warn = now
            logger.warning(message)

    async def run(self, after_refresh: Callable[[], Awaitable[None]] | None = None) -> None:
        """Background loop: refresh every ``refresh_interval`` seconds.

        While there is no license at all (and no 402), retry with a capped
        backoff instead. ``after_refresh`` runs after every successful fetch
        (the owner reloads the tables the new license names).
        """
        attempt = 0
        while True:
            if self.jwt is None and not self.disabled:
                await asyncio.sleep(retry_delay(attempt, self._retry_base, self._retry_max))
                attempt += 1
            else:
                await asyncio.sleep(self._refresh_interval)
            try:
                if await self.refresh():
                    attempt = 0
                    if after_refresh is not None:
                        await after_refresh()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.debug("scheduled license refresh failed", exc_info=True)
