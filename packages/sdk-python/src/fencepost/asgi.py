"""Pure ASGI middleware — works with FastAPI, Starlette, Django ASGI, etc.

Enforcement of server verdicts:

* ``allow``  -> pass through untouched
* ``limit``  -> 429 with ``Retry-After``
* ``cache``  -> pass through, add ``X-Fencepost-Cache-Hint``
* ``tarpit`` -> delay (capped at 5 s), then pass through
* ``block``  -> 403 (or the server-provided status) with a short plain body

Pay-per-crawl (beta): a 402 block carries decide's allowlisted ``headers``
(``crawler-price``) and its ``body``; a charged allow passes through with
``crawler-charged`` added. Monitor mode never adds them.

Mode: whenever the decision API returns a mode (the route rule's mode set in
the dashboard), the middleware follows it; the ``mode`` argument ("enforce"
or "monitor") is only the default for decisions without one. When the
effective mode is monitor, verdicts are recorded but never enforced.
``mode="off"`` is the kill switch: every request passes straight through,
with no API calls, no events and no headers. On any internal failure the
request passes through: fail-open, always.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

import httpx

from fencepost.challenge import (
    can_challenge,
    challenge_headers,
    challenge_page,
)
from fencepost.clientip import TrustConfig, compile_trusted_proxies
from fencepost.core import Fencepost
from fencepost.extract import extract, request_path
from fencepost.routes import RouteMatcher
from fencepost.types import TARPIT_MAX_SECONDS, Config, Decision

logger = logging.getLogger("fencepost")

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]

REQUEST_ID_HEADER = b"x-fencepost-request-id"
CACHE_HINT_HEADER = b"x-fencepost-cache-hint"

# Patchable in tests; semantically just asyncio.sleep.
_tarpit_sleep = asyncio.sleep


def _header_pairs(scope: Scope) -> list[list[str]]:
    """Scope headers as decoded [name, value] pairs."""
    out: list[list[str]] = []
    for raw_name, raw_value in scope.get("headers") or []:
        out.append([raw_name.decode("latin-1").lower(), raw_value.decode("latin-1")])
    return out


class FencepostMiddleware:
    """``app.add_middleware(FencepostMiddleware, key=..., mode="enforce", ...)``"""

    def __init__(
        self,
        app: Callable[..., Awaitable[None]],
        *,
        key: str,
        mode: str = "monitor",
        routes: list[str] | None = None,
        on_error: str = "allow",
        api_url: str = "https://decide.fencepost.dev",
        site: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        **options: Any,
    ) -> None:
        self.app = app
        config_fields = {f for f in Config.__dataclass_fields__ if f != "extra"}
        known = {k: v for k, v in options.items() if k in config_fields}
        extra = {k: v for k, v in options.items() if k not in config_fields}
        self.config = Config(
            key=key,
            api_url=api_url,
            site=site,
            mode=mode,
            on_error=on_error,
            routes=list(routes) if routes else None,
            extra=extra,
            **known,
        )
        self._matcher = RouteMatcher(routes)
        self.core = Fencepost(self.config, transport=transport)
        self._trust: TrustConfig | None = None
        self._warned_xff = False
        if self.config.trusted_proxies is not None:
            self._trust = compile_trusted_proxies(self.config.trusted_proxies)
            if self._trust.invalid:
                logger.warning(
                    "fencepost: trusted_proxies ignores %s (not a preset, address or CIDR)",
                    ", ".join(repr(e) for e in self._trust.invalid),
                )

    def _warn_forwarded_for(self, scope: Scope) -> None:
        if any(name.lower() == b"x-forwarded-for" for name, _ in scope.get("headers") or []):
            self._warned_xff = True
            logger.warning(
                "fencepost: requests carry X-Forwarded-For but trusted_proxies is not set: "
                "the client IP is the socket peer only and X-Forwarded-For is ignored. "
                'Behind a proxy, set trusted_proxies (README "Client IP and proxies").'
            )

    # -- ASGI entry point ----------------------------------------------------

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        scope_type = scope.get("type")
        if scope_type == "lifespan":
            await self._lifespan(scope, receive, send)
            return
        if scope_type != "http" or self.core.off:
            await self.app(scope, receive, send)
            return

        decision: Decision | None = None
        rid = ""
        try:
            if not self._matcher.matches(request_path(scope)):
                await self.app(scope, receive, send)
                return
            if self._trust is None and not self._warned_xff:
                self._warn_forwarded_for(scope)
            await self.core.ensure_started()
            decision, rid = await self.core.process(extract(scope, self._trust))
        except Exception:
            logger.debug("fencepost middleware failed open", exc_info=True)
            await self.app(scope, receive, send)
            return

        if decision is None or self.core.effective_mode(decision) == "monitor":
            await self.app(scope, receive, send)
            return
        await self._enforce(decision, rid, scope, receive, send)

    # -- enforcement ---------------------------------------------------------

    async def _enforce(
        self, decision: Decision, rid: str, scope: Scope, receive: Receive, send: Send
    ) -> None:
        verdict = decision.verdict
        rid_header = (REQUEST_ID_HEADER, rid.encode("latin-1"))
        # Pay-per-crawl headers, already allowlisted (crawler-* names, safe
        # ASCII values) when the decision was parsed.
        extra = [(k.encode("latin-1"), v.encode("latin-1")) for k, v in decision.headers.items()]

        # The opt-in client challenge: only an HTML navigation, never an API
        # call or an asset, and at most once per navigation. Any problem
        # building the page passes the request through instead.
        if decision.challenge_required and decision.challenge:
            # The reload marker lives in the query string, which "path" does
            # not carry — check, and return to, the full target.
            path = request_path(scope)
            query = (scope.get("query_string") or b"").decode("latin-1")
            target = f"{path}?{query}" if query else path
            if can_challenge(target, _header_pairs(scope)):
                try:
                    page = challenge_page(
                        decision.challenge, decision.challenge_difficulty, target
                    )
                except Exception:
                    logger.debug("challenge page build failed", exc_info=True)
                else:
                    await self._respond(
                        send,
                        status=200,
                        body=page,
                        headers=challenge_headers(rid),
                        content_type=b"text/html; charset=utf-8",
                    )
                    return

        if verdict == "limit":
            retry_after = decision.ttl if decision.ttl > 0 else 60
            await self._respond(
                send,
                status=429,
                body=f"Rate limited by site policy. Request {rid}.\n",
                headers=[
                    (b"retry-after", str(retry_after).encode("latin-1")),
                    rid_header,
                    *extra,
                ],
            )
            return

        if verdict == "block":
            text = decision.body
            if text:
                # Pay-per-crawl 402: decide's explanation, then the request id.
                sep = "" if text.endswith("\n") else "\n"
                body = f"{text}{sep}Request {rid}.\n"
            else:
                body = f"Access denied by site policy. Request {rid}.\n"
            await self._respond(
                send,
                status=decision.status or 403,
                body=body,
                headers=[rid_header, *extra],
            )
            return

        if verdict == "cache":
            hint = str(decision.ttl if decision.ttl > 0 else 60).encode("latin-1")
            wrapped = _inject_headers(send, [(CACHE_HINT_HEADER, hint), rid_header, *extra])
            await self.app(scope, receive, wrapped)
            return

        if verdict == "tarpit":
            delay = min(max(self.config.tarpit_seconds, 0.0), TARPIT_MAX_SECONDS)
            try:
                await _tarpit_sleep(delay)
            except Exception:
                logger.debug("tarpit sleep interrupted", exc_info=True)
            await self.app(scope, receive, _inject_headers(send, [rid_header, *extra]))
            return

        if verdict == "allow" and extra:
            # A charged pay-per-crawl allow: the crawler learns what it was
            # charged (crawler-charged) on the upstream response.
            await self.app(scope, receive, _inject_headers(send, [rid_header, *extra]))
            return

        # "allow" and anything unrecognized: pass through untouched.
        await self.app(scope, receive, send)

    @staticmethod
    async def _respond(
        send: Send,
        *,
        status: int,
        body: str,
        headers: list[tuple[bytes, bytes]],
        content_type: bytes = b"text/plain; charset=utf-8",
    ) -> None:
        payload = body.encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", content_type),
                    (b"content-length", str(len(payload)).encode("latin-1")),
                    *headers,
                ],
            }
        )
        await send({"type": "http.response.body", "body": payload})

    # -- lifecycle -----------------------------------------------------------

    async def _lifespan(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Start background tasks on lifespan.startup, close them on shutdown."""

        async def wrapped_receive() -> Message:
            message = await receive()
            try:
                if message["type"] == "lifespan.startup":
                    await self.core.ensure_started()
                elif message["type"] == "lifespan.shutdown":
                    await self.core.aclose()
            except Exception:
                logger.debug("fencepost lifespan hook failed", exc_info=True)
            return message

        await self.app(scope, wrapped_receive, send)


def _inject_headers(send: Send, extra: list[tuple[bytes, bytes]]) -> Send:
    """Wrap an ASGI send to append headers to the response start message."""

    async def wrapped(message: Message) -> None:
        if message.get("type") == "http.response.start":
            headers = list(message.get("headers") or [])
            headers.extend(extra)
            message = {**message, "headers": headers}
        await send(message)

    return wrapped
