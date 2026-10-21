"""Email delivery: the console emailer for dev/test, Resend once a key is set.

Two senders exist per app (main.py): ``app.state.emailer`` for sign-in and
other transactional mail (``FENCEPOST_EMAIL_FROM``) and
``app.state.alert_emailer`` for notifications (``FENCEPOST_ALERT_FROM``). The
notification sender is wrapped in :class:`NotificationEmailer`, which adds the
RFC 8058 one-click ``List-Unsubscribe`` headers and skips addresses that
unsubscribed. Transactional mail never carries them.
"""

import asyncio
import itertools
import logging
import random
import re
import tempfile
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import httpx

from fencepost_control.config import DEV_ENVIRONMENTS, Settings

log = logging.getLogger("fencepost.email")

#: Answers worth another attempt: rate limited, or Resend's side failed.
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class EmailSender(Protocol):
    async def send(
        self,
        to: str,
        subject: str,
        body: str,
        html: str | None = None,
        *,
        headers: dict[str, str] | None = None,
        idempotency_key: str | None = None,
        kind: str | None = None,
    ) -> None: ...


class EmailDeliveryError(Exception):
    """The provider refused the message or stayed unreachable after every retry."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def default_outbox() -> Path:
    return Path(tempfile.gettempdir()) / "fencepost-emails"


class ConsoleEmailer:
    """Dev emailer: logs instead of sending, and keeps messages for tests.

    The log line carries the subject and the plain-text part; the HTML part is
    written to ``outbox_dir`` and its path logged, so a human can open it.
    """

    _seq = itertools.count(1)

    def __init__(self, outbox_dir: str | Path | None = None, reveal: bool = True) -> None:
        self.sent: list[dict] = []
        self.outbox_dir = Path(outbox_dir) if outbox_dir else default_outbox()
        # Outside dev/test the bodies (sign-in links!) are neither logged nor
        # saved unless FENCEPOST_CONSOLE_EMAILER_UNSAFE=1 asks for it.
        self.reveal = reveal

    def _save_html(self, subject: str, html: str) -> Path | None:
        slug = re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-")[:48] or "email"
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        path = self.outbox_dir / f"{stamp}-{next(self._seq):04d}-{slug}.html"
        try:
            self.outbox_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(html, encoding="utf-8")
        except OSError:
            log.warning("could not save the HTML part to %s", path, exc_info=True)
            return None
        return path

    async def send(
        self,
        to: str,
        subject: str,
        body: str,
        html: str | None = None,
        *,
        headers: dict[str, str] | None = None,
        idempotency_key: str | None = None,
        kind: str | None = None,
    ) -> None:
        path = self._save_html(subject, html) if html and self.reveal else None
        self.sent.append(
            {
                "to": to,
                "subject": subject,
                "body": body,
                "html": html,
                "html_path": str(path) if path else None,
                "headers": dict(headers or {}),
                "idempotency_key": idempotency_key,
                "kind": kind,
            }
        )
        if not self.reveal:
            log.warning(
                "EMAIL (console, not sent) to=%s subject=%r: body withheld outside dev/test "
                "(set FENCEPOST_RESEND_API_KEY, or FENCEPOST_CONSOLE_EMAILER_UNSAFE=1 to log it)",
                to,
                subject,
            )
            return
        log.info(
            "EMAIL (console, not sent) to=%s subject=%r\n%s\nHTML part: %s",
            to,
            subject,
            body,
            path or "(none)",
        )


def _redact(text: str, secret: str) -> str:
    return text.replace(secret, "[redacted]") if secret else text


class ResendEmailer:
    """Resend's HTTP API (https://resend.com/docs/api-reference/emails/send-email).

    One idempotency key per message, reused across retries, so a retried
    request whose first attempt did reach Resend is not delivered twice.
    429 and 5xx answers and transport errors are retried with exponential
    backoff (Retry-After honoured, capped); other 4xx fail at once. Errors are
    logged with Resend's message, never with the key.
    """

    def __init__(
        self,
        api_key: str,
        email_from: str,
        *,
        reply_to: str = "",
        api_url: str = "https://api.resend.com",
        timeout: float = 10.0,
        max_attempts: int = 3,
        backoff: float = 0.5,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not email_from:
            raise ValueError("a sender address is required")
        self.api_key = api_key
        self.email_from = email_from
        self.reply_to = reply_to
        self.endpoint = api_url.rstrip("/") + "/emails"
        self.timeout = httpx.Timeout(timeout, connect=min(timeout, 5.0))
        self.max_attempts = max(1, max_attempts)
        self.backoff = backoff
        self.transport = transport
        self.sleep = sleep

    def _delay(self, attempt: int, response: httpx.Response | None) -> float:
        retry_after = response.headers.get("retry-after") if response is not None else None
        if retry_after:
            try:
                return min(float(retry_after), 30.0)
            except ValueError:
                pass
        return self.backoff * (2 ** (attempt - 1)) + random.uniform(0, self.backoff / 4)

    @staticmethod
    def _error_message(response: httpx.Response) -> str:
        try:
            data = response.json()
        except ValueError:
            return response.text[:200]
        if isinstance(data, dict):
            return str(data.get("message") or data.get("name") or data)[:200]
        return str(data)[:200]

    async def send(
        self,
        to: str,
        subject: str,
        body: str,
        html: str | None = None,
        *,
        headers: dict[str, str] | None = None,
        idempotency_key: str | None = None,
        kind: str | None = None,
    ) -> None:
        payload: dict = {"from": self.email_from, "to": [to], "subject": subject, "text": body}
        if html:
            payload["html"] = html
        if self.reply_to:
            payload["reply_to"] = self.reply_to
        if headers:
            payload["headers"] = dict(headers)
        key = idempotency_key or f"fp-{uuid.uuid4()}"
        request_headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Idempotency-Key": key,
            "User-Agent": "fencepost-control",
        }
        last: str = ""
        status: int | None = None
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            for attempt in range(1, self.max_attempts + 1):
                response: httpx.Response | None = None
                try:
                    response = await client.post(
                        self.endpoint, headers=request_headers, json=payload
                    )
                except httpx.HTTPError as exc:
                    last = _redact(f"{type(exc).__name__}: {exc}", self.api_key)
                    status = None
                else:
                    if response.status_code < 300:
                        try:
                            message_id = response.json().get("id")
                        except ValueError:
                            message_id = None
                        log.info(
                            "email sent via Resend to=%s subject=%r id=%s", to, subject, message_id
                        )
                        return
                    status = response.status_code
                    last = _redact(self._error_message(response), self.api_key)
                    if status not in RETRY_STATUS:
                        break
                if attempt < self.max_attempts:
                    delay = self._delay(attempt, response)
                    log.warning(
                        "Resend attempt %d/%d failed (%s %s); retrying in %.1fs",
                        attempt,
                        self.max_attempts,
                        status or "transport",
                        last,
                        delay,
                    )
                    await self.sleep(delay)
        log.error(
            "email to=%s subject=%r not delivered by Resend (%s): %s",
            to,
            subject,
            status or "transport error",
            last,
        )
        raise EmailDeliveryError(f"Resend refused the message: {last}", status)


class NotificationEmailer:
    """Notifications (alerts, digests): one-click unsubscribe, preferences honoured.

    ``unsubscribe_url(email)`` builds the signed link (api/unsubscribe.py);
    ``is_suppressed(email, kind)`` asks the database whether the address
    opted out of everything or the user switched this ``kind`` off
    (services/notify_prefs.py). Every caller passes ``kind``.
    """

    def __init__(
        self,
        inner: EmailSender,
        unsubscribe_url: Callable[[str], str],
        is_suppressed: Callable[[str, str | None], Awaitable[bool]] | None = None,
    ) -> None:
        self.inner = inner
        self.unsubscribe_url = unsubscribe_url
        self.is_suppressed = is_suppressed

    @property
    def sent(self) -> list[dict]:
        """The console emailer's record (tests), when that is the inner sender."""
        return getattr(self.inner, "sent", [])

    async def send(
        self,
        to: str,
        subject: str,
        body: str,
        html: str | None = None,
        *,
        headers: dict[str, str] | None = None,
        idempotency_key: str | None = None,
        kind: str | None = None,
    ) -> None:
        if self.is_suppressed is not None and await self.is_suppressed(to, kind):
            log.info(
                "notification to=%s subject=%r skipped: unsubscribed (%s)", to, subject, kind
            )
            return
        url = self.unsubscribe_url(to)
        merged = {
            **(headers or {}),
            "List-Unsubscribe": f"<{url}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }
        await self.inner.send(
            to, subject, body, html, headers=merged, idempotency_key=idempotency_key, kind=kind
        )


def _resend(settings: Settings, sender: str) -> ResendEmailer:
    return ResendEmailer(
        settings.resend_api_key or "",
        sender,
        reply_to=settings.email_reply_to,
        api_url=settings.resend_api_url,
        timeout=settings.email_timeout_seconds,
        max_attempts=settings.email_max_attempts,
    )


def console_reveals(settings: Settings) -> bool:
    """Whether the console emailer may log bodies and save the outbox."""
    return settings.environment in DEV_ENVIRONMENTS or settings.console_emailer_unsafe


def make_emailer(settings: Settings) -> EmailSender:
    """Sign-in links, invites, billing mail: Resend with FENCEPOST_EMAIL_FROM."""
    if settings.resend_api_key and settings.email_from:
        return _resend(settings, settings.email_from)
    return ConsoleEmailer(settings.email_outbox_dir or None, reveal=console_reveals(settings))


def make_alert_emailer(settings: Settings) -> EmailSender:
    """The raw sender for notifications (alerts, low-confidence, digest).

    Real sending needs BOTH FENCEPOST_RESEND_API_KEY and FENCEPOST_ALERT_FROM.
    While either stays empty (the default), alerts log to the console instead
    of being sent — nothing ever goes out of a default-configured install.
    main.py wraps it in :class:`NotificationEmailer`.
    """
    if settings.resend_api_key and settings.alert_from:
        return _resend(settings, settings.alert_from)
    return ConsoleEmailer(settings.email_outbox_dir or None, reveal=console_reveals(settings))
