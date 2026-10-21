"""Generic webhook destinations: payload, signing, SSRF-guarded delivery, delivery log.

A webhook destination is an HTTPS URL that receives one JSON POST per alert
(schema :data:`SCHEMA`, documented on the docs page "Alert webhooks").

Signing: every request carries ``X-Fencepost-Timestamp`` (unix seconds) and
``X-Fencepost-Signature: v1=<hex>``, the HMAC-SHA256 of
``"<timestamp>.<raw body>"`` under the destination's secret. After a rotation
the previous secret signs too (a second ``v1=``) for :data:`ROTATE_GRACE`, so
a receiver can switch secrets without dropping alerts. Receivers should refuse
timestamps older than :data:`SIGNATURE_TOLERANCE` (replay).

SSRF: only public addresses are ever contacted. The URL is checked when the
destination is saved, and again at connect time by :class:`GuardedBackend`,
which resolves the host itself, refuses the connection when ANY address is
private, loopback, link-local, multicast, reserved or otherwise non-global
(IPv6 included, IPv4-mapped / 6to4 / NAT64 forms unwrapped), and connects to
the vetted address — so a DNS answer that changes between the check and the
connection (rebinding) cannot reach an internal host. Redirects are never
followed (a 3xx is a failed delivery), proxies from the environment are
ignored, every request has a connect and a total timeout.

Retries: network errors, timeouts, 408, 429 and 5xx are retried; other
answers are final. Alerts go through the durable queue
(services/webhook_queue.py: a ``webhook_outbox`` row per delivery, sent by
the scheduler's worker, backoff starting with :data:`RETRY_DELAYS`); test
sends are one synchronous attempt. Each attempt is a ``webhook_deliveries``
row; the last :data:`LOG_KEEP` per destination are kept.

``FENCEPOST_WEBHOOK_ALLOW_PRIVATE`` (dev/test only) lifts the address rules and
allows http:// — the e2e suite's local receiver needs it.
"""

import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpcore
import httpx
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings
from fencepost_control.db import new_id, utcnow
from fencepost_control.models import AlertDestination, WebhookDelivery

SCHEMA = "fencepost.alert.v1"
USER_AGENT = "Fencepost-Webhooks/1"
SIGNATURE_TOLERANCE = 5 * 60
ROTATE_GRACE = timedelta(hours=24)
RETRY_DELAYS: tuple[float, ...] = (2.0, 10.0)
TIMEOUT = httpx.Timeout(10.0, connect=5.0)
LOG_KEEP = 50
MAX_URL = 500
_READ_LIMIT = 1024

Resolver = Callable[[str, int], Awaitable[list[str]]]


# --------------------------------------------------------------------------
# Secrets + signatures
# --------------------------------------------------------------------------

def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def _fernet(secret_key: str) -> Fernet:
    key = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=b"fencepost.webhook", info=b"webhook-secret"
    ).derive(secret_key.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(secret_key: str, secret: str) -> str:
    return _fernet(secret_key).encrypt(secret.encode()).decode()


def decrypt_secret(secret_key: str, stored: str | None) -> str | None:
    if not stored:
        return None
    try:
        return _fernet(secret_key).decrypt(stored.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def set_secret(dest: AlertDestination, secret_key: str, now: datetime | None = None) -> str:
    """Give ``dest`` a new secret (the old one keeps signing for ROTATE_GRACE); returns it."""
    now = now or utcnow()
    secret = new_secret()
    if dest.secret_enc:
        dest.previous_secret_enc = dest.secret_enc
        dest.previous_secret_until = now + ROTATE_GRACE
        dest.secret_rotated_at = now
    dest.secret_enc = encrypt_secret(secret_key, secret)
    return secret


def signing_secrets(
    dest: AlertDestination, secret_key: str, now: datetime | None = None
) -> list[str]:
    now = now or utcnow()
    out = [s for s in [decrypt_secret(secret_key, dest.secret_enc)] if s]
    if dest.previous_secret_until and dest.previous_secret_until > now:
        old = decrypt_secret(secret_key, dest.previous_secret_enc)
        if old:
            out.append(old)
    return out


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def signature_header(signing: list[str], timestamp: str, body: bytes) -> str:
    return ",".join(f"v1={sign(s, timestamp, body)}" for s in signing)


def verify_signature(
    secret: str,
    timestamp: str | None,
    body: bytes,
    header: str | None,
    now: float | None = None,
    tolerance: int = SIGNATURE_TOLERANCE,
) -> bool:
    """What a receiver does: fresh timestamp and one matching ``v1=`` (constant time)."""
    if not secret or not timestamp or not header:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    if abs((time.time() if now is None else now) - ts) > tolerance:
        return False
    expected = sign(secret, timestamp, body)
    found = False
    for part in header.split(","):
        scheme, _, value = part.strip().partition("=")
        if scheme == "v1" and hmac.compare_digest(expected, value):
            found = True
    return found


# --------------------------------------------------------------------------
# Addresses + URLs
# --------------------------------------------------------------------------

_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_LOCAL_NAMES = ("localhost", ".localhost", ".local", ".internal", ".home.arpa", ".lan")


def is_public_address(value: str) -> bool:
    """True only for a global unicast address (IPv4 or IPv6, embedded IPv4 unwrapped)."""
    try:
        ip = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is None and ip in _NAT64:
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if ip.teredo or ip.is_site_local:  # fec0::/10: deprecated, still not public
            return False
        if embedded is not None:
            return is_public_address(str(embedded))
    return bool(
        ip.is_global
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_private
        and not ip.is_unspecified
    )


class WebhookUrlError(ValueError):
    """``reason``: scheme, credentials, host, port, private, unresolvable or long."""

    def __init__(self, reason: str, host: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.host = host


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def check_url(url: str, allow_private: bool = False) -> str:
    """The URL to store (fragment dropped); raises WebhookUrlError when it may not be used."""
    url = (url or "").strip()
    if len(url) > MAX_URL:
        raise WebhookUrlError("long")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise WebhookUrlError("port") from exc
    allowed = ("https", "http") if allow_private else ("https",)
    if parts.scheme not in allowed:
        raise WebhookUrlError("scheme")
    if parts.username is not None or parts.password is not None:
        raise WebhookUrlError("credentials")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or any(c.isspace() for c in url):
        raise WebhookUrlError("host")
    if port == 0:
        raise WebhookUrlError("port")
    if not allow_private:
        if _is_ip(host) and not is_public_address(host):
            raise WebhookUrlError("private", host)
        if host in ("localhost",) or host.endswith(_LOCAL_NAMES) or (
            not _is_ip(host) and "." not in host
        ):
            raise WebhookUrlError("private", host)
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", parts.query, ""))


async def system_resolver(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
    )
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


async def vetted_addresses(
    host: str, port: int, resolver: Resolver, allow_private: bool = False
) -> list[str]:
    """Every address ``host`` resolves to, or WebhookUrlError when one is not public."""
    host = host.strip("[]")
    if _is_ip(host):
        addrs = [host]
    else:
        try:
            addrs = await resolver(host, port)
        except OSError as exc:
            raise WebhookUrlError("unresolvable", host) from exc
    if not addrs:
        raise WebhookUrlError("unresolvable", host)
    if not allow_private:
        for addr in addrs:
            if not is_public_address(addr):
                raise WebhookUrlError("private", host)
    return addrs


def _port(parts) -> int:
    return parts.port or (443 if parts.scheme == "https" else 80)


async def check_resolves(url: str, resolver: Resolver, allow_private: bool = False) -> None:
    parts = urlsplit(url)
    await vetted_addresses(parts.hostname or "", _port(parts), resolver, allow_private)


def mask_url(url: str) -> str:
    """What the dashboard shows: host and path; a query string may hold a token."""
    parts = urlsplit(url)
    path = parts.path if len(parts.path) <= 40 else parts.path[:39] + "…"
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.hostname}{port}{path}{'?…' if parts.query else ''}"


# --------------------------------------------------------------------------
# Connect-time guard
# --------------------------------------------------------------------------

class BlockedAddress(httpcore.ConnectError):
    pass


class GuardedBackend(httpcore.AsyncNetworkBackend):
    """Resolves and vets the host itself, then connects to the vetted address."""

    def __init__(self, resolver: Resolver, allow_private: bool = False) -> None:
        self._inner = httpcore.AnyIOBackend()
        self._resolver = resolver
        self._allow_private = allow_private

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ) -> httpcore.AsyncNetworkStream:
        try:
            addrs = await vetted_addresses(host, port, self._resolver, self._allow_private)
        except WebhookUrlError as exc:
            raise BlockedAddress(f"blocked: {host} ({exc.reason})") from exc
        last: Exception | None = None
        for addr in addrs:
            try:
                return await self._inner.connect_tcp(
                    addr, port, timeout=timeout, local_address=local_address,
                    socket_options=socket_options,
                )
            except httpcore.ConnectError as exc:
                last = exc
        raise last or httpcore.ConnectError(f"could not connect to {host}")

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise BlockedAddress("blocked: unix sockets")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class GuardedTransport(httpx.AsyncHTTPTransport):
    def __init__(self, resolver: Resolver, allow_private: bool = False) -> None:
        super().__init__(retries=0)
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=httpx.create_ssl_context(),
            max_connections=10,
            keepalive_expiry=5.0,
            network_backend=GuardedBackend(resolver, allow_private),
        )


# --------------------------------------------------------------------------
# Payload
# --------------------------------------------------------------------------

def _iso(dt: datetime | None) -> str | None:
    return dt.replace(microsecond=0).isoformat() + "Z" if dt else None


def build_event(
    *,
    event_type: str,
    kind: str,
    site_id: str,
    site_name: str,
    title: str,
    summary: str,
    data: dict[str, Any] | None,
    locale: str,
    dashboard_link: str | None,
    fired_at: datetime | None,
) -> dict[str, Any]:
    now = utcnow()
    return {
        "schema": SCHEMA,
        "id": new_id("evt"),
        "type": event_type,
        "created_at": _iso(now),
        "locale": locale,
        "alert": {
            "kind": kind,
            "title": title,
            "summary": summary,
            "fired_at": _iso(fired_at or now),
            "site": {"id": site_id, "name": site_name},
            "dashboard_url": dashboard_link,
            "data": data or {},
        },
    }


def encode(event: dict[str, Any]) -> bytes:
    return json.dumps(event, separators=(",", ":"), ensure_ascii=False, default=str).encode()


# --------------------------------------------------------------------------
# Delivery
# --------------------------------------------------------------------------

@dataclass
class Attempt:
    attempt: int
    ok: bool
    status_code: int | None
    error: str | None
    duration_ms: int
    retryable: bool


class WebhookSender:
    """Posts signed webhook events. ``transport``/``resolver``/``sleep`` are for tests."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        retry_delays: tuple[float, ...] = RETRY_DELAYS,
    ) -> None:
        self.settings = settings
        self.resolver = resolver or system_resolver
        self.allow_private = bool(settings.webhook_allow_private)
        self._transport = transport
        self._sleep = sleep or asyncio.sleep
        self.retry_delays = retry_delays

    def _client(self) -> httpx.AsyncClient:
        transport = self._transport or GuardedTransport(self.resolver, self.allow_private)
        return httpx.AsyncClient(
            transport=transport, timeout=TIMEOUT, follow_redirects=False, trust_env=False
        )

    async def _post(
        self, client: httpx.AsyncClient, url: str, body: bytes, headers: dict[str, str], n: int
    ) -> Attempt:
        start = time.monotonic()
        status: int | None = None
        error: str | None = None
        retryable = False
        try:
            async with client.stream("POST", url, content=body, headers=headers) as resp:
                status = resp.status_code
                read = 0
                async for chunk in resp.aiter_bytes():
                    read += len(chunk)
                    if read >= _READ_LIMIT:
                        break
        except httpx.TimeoutException:
            error, retryable = "timeout", True
        except httpx.HTTPError as exc:
            text = str(exc) or exc.__class__.__name__
            blocked = isinstance(exc.__cause__, BlockedAddress) or text.startswith("blocked:")
            error, retryable = text[:300], not blocked
        ms = int((time.monotonic() - start) * 1000)
        if status is not None:
            ok = 200 <= status < 300
            if not ok:
                error = (
                    f"HTTP {status} (redirects are not followed)"
                    if 300 <= status < 400
                    else f"HTTP {status}"
                )
                retryable = status in (408, 429) or status >= 500
            return Attempt(n, ok, status, error, ms, retryable)
        return Attempt(n, False, None, error, ms, retryable)

    def _headers(self, event: dict[str, Any], signing: list[str], body: bytes) -> dict[str, str]:
        ts = str(int(time.time()))
        return {
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
            "X-Fencepost-Event": str(event.get("type", "")),
            "X-Fencepost-Delivery": str(event.get("id", "")),
            "X-Fencepost-Timestamp": ts,
            "X-Fencepost-Signature": signature_header(signing, ts, body),
        }

    async def send_once(
        self,
        dest: AlertDestination,
        event: dict[str, Any],
        attempt: int = 1,
        secret_key: str | None = None,
    ) -> Attempt:
        """One signed POST of ``event`` to ``dest`` (the queue worker's unit of work)."""
        try:
            check_url(dest.target, self.allow_private)
        except WebhookUrlError as exc:
            return Attempt(attempt, False, None, f"blocked: {exc.reason}", 0, False)
        body = encode(event)
        signing = signing_secrets(dest, secret_key or self.settings.secret_key)
        async with self._client() as client:
            return await self._post(
                client, dest.target, body, self._headers(event, signing, body), attempt
            )

    async def deliver(
        self,
        db: AsyncSession | None,
        dest: AlertDestination,
        event: dict[str, Any],
        retry: bool = True,
        secret_key: str | None = None,
    ) -> list[Attempt]:
        """POST ``event`` to ``dest`` now, retrying in-process after ``retry_delays``.

        Test sends use it without retries; alerts go through the durable queue
        (services/webhook_queue.py). Logs every attempt when ``db`` is given.
        """
        url = dest.target
        body = encode(event)
        signing = signing_secrets(dest, secret_key or self.settings.secret_key)
        attempts: list[Attempt] = []
        delays = self.retry_delays if retry else ()
        try:
            check_url(url, self.allow_private)
        except WebhookUrlError as exc:
            attempts.append(Attempt(1, False, None, f"blocked: {exc.reason}", 0, False))
        else:
            async with self._client() as client:
                for n in range(1, len(delays) + 2):
                    headers = self._headers(event, signing, body)
                    result = await self._post(client, url, body, headers, n)
                    attempts.append(result)
                    if result.ok or not result.retryable or n > len(delays):
                        break
                    await self._sleep(delays[n - 1])
        if db is not None:
            await log_attempts(db, dest, event, attempts)
        return attempts


async def log_attempts(
    db: AsyncSession, dest: AlertDestination, event: dict[str, Any], attempts: list[Attempt]
) -> None:
    kind = str((event.get("alert") or {}).get("kind", ""))[:20]
    for a in attempts:
        db.add(
            WebhookDelivery(
                destination_id=dest.id,
                event_id=str(event.get("id", ""))[:40],
                event_type=str(event.get("type", ""))[:30],
                alert_kind=kind,
                attempt=a.attempt,
                ok=a.ok,
                status_code=a.status_code,
                error=a.error,
                duration_ms=a.duration_ms,
                at=utcnow(),
            )
        )
    await db.flush()
    stale = (
        await db.scalars(
            select(WebhookDelivery.id)
            .where(WebhookDelivery.destination_id == dest.id)
            .order_by(WebhookDelivery.at.desc(), WebhookDelivery.attempt.desc())
            .offset(LOG_KEEP)
        )
    ).all()
    if stale:
        await db.execute(delete(WebhookDelivery).where(WebhookDelivery.id.in_(stale)))


async def recent_deliveries(
    db: AsyncSession, dest_id: str, limit: int = LOG_KEEP
) -> list[WebhookDelivery]:
    return list(
        (
            await db.scalars(
                select(WebhookDelivery)
                .where(WebhookDelivery.destination_id == dest_id)
                .order_by(WebhookDelivery.at.desc(), WebhookDelivery.attempt.desc())
                .limit(limit)
            )
        ).all()
    )


class WebhookDeliveryError(Exception):
    """The last attempt's error, for callers that report a failure (test sends)."""

    def __init__(self, attempt: Attempt) -> None:
        super().__init__(attempt.error or f"HTTP {attempt.status_code}")
        self.attempt = attempt
