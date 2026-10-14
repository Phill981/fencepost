"""License refresh: the secret key buys a short-lived JWT and a tables version.

* On startup and every 6 hours: ``GET /v1/license`` with the secret key.
* HTTP 402 -> the SDK becomes a no-op and logs a warning at most hourly.
* API unreachable -> keep the cached JWT until it expires, then no-op.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import time
from collections.abc import Callable
from typing import Any

import httpx

logger = logging.getLogger("fencepost.license")

WARN_INTERVAL = 3600.0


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
    ) -> None:
        self._client = client
        self._key = key
        self._refresh_interval = refresh_interval
        self._clock = clock
        self.jwt: str | None = None
        self.tables: Any = None  # tables version string (or inline tables dict)
        self.disabled = False  # True after a 402
        self._jwt_exp: float | None = None
        self._last_warn = float("-inf")

    async def refresh(self) -> None:
        """Fetch a fresh license. Network failure keeps the cached JWT."""
        try:
            response = await self._client.get(
                "/v1/license",
                headers={"Authorization": f"Bearer {self._key}"},
                timeout=5.0,
            )
        except Exception:
            logger.debug("license refresh failed; keeping cached license", exc_info=True)
            return

        if response.status_code == 402:
            self.disabled = True
            self.jwt = None
            self._jwt_exp = None
            self._warn("Fencepost license inactive (402 Payment Required); SDK is now a no-op")
            return
        if response.status_code != 200:
            logger.debug("license refresh got HTTP %s; keeping cached license", response.status_code)
            return

        try:
            data = response.json()
            token = data.get("jwt")
        except Exception:
            logger.debug("license response was not valid JSON", exc_info=True)
            return
        if not isinstance(token, str) or not token:
            return

        self.jwt = token
        self._jwt_exp = jwt_expiry(token)
        self.tables = data.get("tables")
        self.disabled = False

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

    async def run(self) -> None:
        """Background loop: refresh every ``refresh_interval`` seconds."""
        while True:
            await asyncio.sleep(self._refresh_interval)
            try:
                await self.refresh()
            except Exception:
                logger.debug("scheduled license refresh failed", exc_info=True)
