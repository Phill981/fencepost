"""Core orchestration: license, tables, fast path, decide, cache, events.

The one absolute rule: nothing here may raise on the request path. Every
failure mode degrades to the configured ``on_error`` behaviour ("allow" or
"allow-flagged") or to a full pass-through no-op.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import time
import uuid

import httpx

from fencepost.cache import BoundedTTLCache
from fencepost.events import EventReporter
from fencepost.fastpath import FastPathResult, Tables
from fencepost.keepalive import KeepAlive, unavailable_reason
from fencepost.license import LicenseManager
from fencepost.types import Config, Decision, Extracted

logger = logging.getLogger("fencepost")

#: How long requests wait for the first license fetch, in total: the boot wait
#: ends for good this long after the fetch started (same as the other SDKs).
READY_TIMEOUT = 0.5


def _decide_path(request: Extracted) -> str:
    path = request.raw_path or request.path
    return f"{path}?{request.query}" if request.query else path


class Fencepost:
    """Owns the API client, background tasks and per-process state."""

    def __init__(self, config: Config, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.config = config
        self._client = httpx.AsyncClient(
            base_url=config.api_url.rstrip("/"),
            transport=transport,
            timeout=httpx.Timeout(5.0),
            headers={"User-Agent": "fencepost-python/0.1.0"},
        )
        self.license = LicenseManager(
            self._client,
            config.key,
            refresh_interval=config.license_refresh_interval,
            retry_base=config.license_retry,
            fetch_timeout=config.license_timeout,
        )
        self.tables = Tables(None)
        self.cache = BoundedTTLCache(max_size=config.cache_max)
        self.reporter = EventReporter(
            self._client,
            self.license.active_jwt,
            flush_interval=config.flush_interval,
            max_batch=config.flush_batch,
            allow_sample_rate=config.allow_sample_rate,
        )
        self._started = False
        self._closed = False
        self._boot: asyncio.Task[None] | None = None
        self._ready_by = 0.0
        self._tasks: list[asyncio.Task[None]] = []
        self._last_decide: float | None = None
        #: Why the keep-alive does not run ("keepalive=False", a serverless
        #: function), or None while it runs.
        self.keepalive_reason: str | None = (
            "keepalive=False"
            if config.keepalive is False
            else None
            if config.keepalive is True
            else unavailable_reason()
        )
        self.keepalive = KeepAlive(
            self._client,
            self.license.active_jwt,
            self._last_contact,
            interval=config.keepalive_interval,
        )

    # -- lifecycle ----------------------------------------------------------

    @property
    def off(self) -> bool:
        """``mode="off"``: the kill switch. Nothing starts, nothing is sent."""
        return self.config.mode == "off"

    async def ensure_started(self) -> None:
        """Idempotent startup; safe to call per-request. Never raises.

        The first license fetch runs in the background. Requests wait for it
        at most until ``READY_TIMEOUT`` after it started, so a license API
        that hangs costs the first requests their share of that, never every
        request (or the first one) a full fetch timeout.
        """
        if self._started or self._closed or self.off:
            return
        try:
            if self._boot is None:
                self._boot = asyncio.create_task(self._startup(), name="fencepost-startup")
                self._ready_by = time.monotonic() + READY_TIMEOUT
            left = self._ready_by - time.monotonic()
            if left > 0 and not self._boot.done():
                await asyncio.wait_for(asyncio.shield(self._boot), left)
        except Exception:  # timeout: the request passes through, startup carries on
            logger.debug("fencepost not ready yet; request passes through", exc_info=True)

    async def _startup(self) -> None:
        try:
            await self.license.refresh()
            await self.load_tables()
        except Exception:
            logger.debug("fencepost startup degraded", exc_info=True)
        if self._closed:
            return
        self._tasks = [
            asyncio.create_task(self.license.run(self.load_tables), name="fencepost-license"),
            asyncio.create_task(self.reporter.run(), name="fencepost-events"),
        ]
        if self.keepalive_reason is None:
            self._tasks.append(
                asyncio.create_task(self.keepalive.run(), name="fencepost-keepalive")
            )
        self._started = True

    def _last_contact(self) -> float | None:
        flushed = self.reporter.last_flush_at
        if self._last_decide is None:
            return flushed
        return self._last_decide if flushed is None else max(flushed, self._last_decide)

    async def aclose(self) -> None:
        """Cancel background tasks, flush pending events, close the client."""
        self._closed = True
        if self._boot is not None and not self._boot.done():
            self._boot.cancel()
            await asyncio.gather(self._boot, return_exceptions=True)
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []
        await self.reporter.aclose()
        await self._client.aclose()

    async def load_tables(self) -> None:
        """Fetch the crawler tables version named by the license."""
        tables = self.license.tables
        try:
            if isinstance(tables, dict):  # server may inline the tables
                self.tables = Tables(tables)
                return
            if not isinstance(tables, str) or not tables:
                return
            response = await self._client.get(f"/v1/tables/{tables}", timeout=5.0)
            if response.status_code == 200:
                self.tables = Tables(response.json())
        except Exception:
            logger.debug("tables fetch failed", exc_info=True)

    # -- request path -------------------------------------------------------

    async def process(self, request: Extracted) -> tuple[Decision | None, str]:
        """Classify + decide one request. Returns (decision, request id).

        ``None`` means the SDK is a no-op (no license) and the request must
        pass through untouched. Never raises.
        """
        rid = uuid.uuid4().hex[:16]
        if self.off:
            return None, rid
        try:
            jwt = self.license.active_jwt()
            if jwt is None:
                return None, rid

            fastpath = self.tables.classify(request.ua, request.ip)
            # decide's answer depends on the route (rules, honeypots, challenge
            # and charge routes), not on the query: key by client and route.
            cache_key = f"{request.ip}\0{request.ua}\0{request.method}\0{request.path}"
            decision = self.cache.get(cache_key)
            if decision is not None:
                decision = dataclasses.replace(decision, source="cache")
            else:
                decision = await self._decide(request, rid, jwt, fastpath)
                if (
                    decision.source == "api"
                    and decision.ttl > 0
                    and not decision.challenge_required
                    # Pay-per-crawl: every request is priced and ledgered.
                    and not decision.is_charge
                ):
                    self.cache.set(cache_key, decision, float(decision.ttl))

            self._record(request, rid, decision, fastpath)
            return decision, rid
        except Exception:
            logger.debug("fencepost process failed open", exc_info=True)
            return None, rid

    async def _decide(
        self, request: Extracted, rid: str, jwt: str, fastpath: FastPathResult
    ) -> Decision:
        """POST /v1/decide inside a hard 25 ms budget; errors fail open."""
        body = {
            "site": self.config.site,
            "rid": rid,
            "ip": request.ip,
            "method": request.method,
            # A signed request sends the exact path its signature covers; the
            # decision API normalises it before matching routes.
            "path": _decide_path(request),
            "ua": request.ua,
            "authority": request.authority,
            "hdr": request.headers,
            "ja4": None,
            "tok": request.tok,
        }
        self._last_decide = time.monotonic()
        try:
            async with asyncio.timeout(self.config.decide_timeout):
                response = await self._client.post(
                    "/v1/decide",
                    json=body,
                    headers={"Authorization": f"Bearer {jwt}"},
                    timeout=self.config.decide_timeout,
                )
            if response.status_code != 200:
                raise RuntimeError(f"decide returned HTTP {response.status_code}")
            data = response.json()
            if not isinstance(data, dict):
                raise TypeError("decide returned non-object JSON")
            return Decision.from_json(data)
        except Exception:  # noqa: BLE001 - timeout, network, bad payload: fail open
            decision = Decision(
                verdict="allow",
                reason="fencepost:error",
                family=fastpath.family_id,
                verified=False,
                source="error",
            )
            if self.config.on_error == "allow-flagged":
                decision.flagged = True
            return decision

    def _record(
        self, request: Extracted, rid: str, decision: Decision, fastpath: FastPathResult
    ) -> None:
        try:
            event = {
                "rid": rid,
                "ts": time.time(),
                "site": self.config.site,
                "ip": request.ip,
                "ua": request.ua,
                "path": request.path,
                "method": request.method,
                "verdict": decision.verdict,
                "score": decision.score,
                "family": decision.family or fastpath.family_id,
                "verified": decision.verified,
                "raw_tool": fastpath.is_raw_tool,
                "mode": self.effective_mode(decision),
                "source": decision.source,
                "flagged": decision.flagged,
                # Cross-site Referer host only; never the URL.
                "referer_host": request.referer_host,
            }
            if decision.charged is not None:
                # Pay-per-crawl (beta): True for a charged allow.
                event["charged"] = decision.charged
            self.reporter.record(event, decision.verdict)
        except Exception:
            logger.debug("event record failed", exc_info=True)

    def effective_mode(self, decision: Decision) -> str:
        """The decision API's mode wins; the configured mode is only the default.

        A decision from the API carries the matched route rule's mode (or the
        site default), set in the dashboard, and the SDK follows it. Only a
        decision without one (fail-open, an older API) falls back to the
        configured ``mode``.
        """
        if decision.mode in ("monitor", "enforce"):
            return decision.mode
        return "enforce" if self.config.mode == "enforce" else "monitor"
