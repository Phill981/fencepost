"""Email provider abstraction: ConsoleEmailer for dev, Resend adapter behind RESEND_API_KEY."""

import itertools
import logging
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import httpx

from fencepost_control.config import Settings

log = logging.getLogger("fencepost.email")


class EmailSender(Protocol):
    async def send(self, to: str, subject: str, body: str, html: str | None = None) -> None: ...


def default_outbox() -> Path:
    return Path(tempfile.gettempdir()) / "fencepost-emails"


class ConsoleEmailer:
    """Dev emailer: logs instead of sending, and keeps messages for tests.

    The log line carries the subject and the plain-text part; the HTML part is
    written to ``outbox_dir`` and its path logged, so a human can open it.
    """

    _seq = itertools.count(1)

    def __init__(self, outbox_dir: str | Path | None = None) -> None:
        self.sent: list[dict[str, str | None]] = []
        self.outbox_dir = Path(outbox_dir) if outbox_dir else default_outbox()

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

    async def send(self, to: str, subject: str, body: str, html: str | None = None) -> None:
        path = self._save_html(subject, html) if html else None
        self.sent.append(
            {
                "to": to,
                "subject": subject,
                "body": body,
                "html": html,
                "html_path": str(path) if path else None,
            }
        )
        log.info(
            "EMAIL (console, not sent) to=%s subject=%r\n%s\nHTML part: %s",
            to,
            subject,
            body,
            path or "(none)",
        )


class ResendEmailer:
    """Resend adapter (https://resend.com). Active when FENCEPOST_RESEND_API_KEY is set."""

    def __init__(self, api_key: str, email_from: str) -> None:
        self.api_key = api_key
        self.email_from = email_from

    async def send(self, to: str, subject: str, body: str, html: str | None = None) -> None:
        payload = {"from": self.email_from, "to": [to], "subject": subject, "text": body}
        if html:
            payload["html"] = html
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
            )
            resp.raise_for_status()


def make_emailer(settings: Settings) -> EmailSender:
    if settings.resend_api_key:
        return ResendEmailer(settings.resend_api_key, settings.email_from)
    return ConsoleEmailer(settings.email_outbox_dir or None)


def make_alert_emailer(settings: Settings) -> EmailSender:
    """Emailer for alert/low-confidence notifications.

    Real sending needs BOTH FENCEPOST_RESEND_API_KEY and FENCEPOST_ALERT_FROM.
    While either stays empty (the default), alerts log to the console instead
    of being sent — nothing ever goes out of a default-configured install.
    """
    if settings.resend_api_key and settings.alert_from:
        return ResendEmailer(settings.resend_api_key, settings.alert_from)
    return ConsoleEmailer(settings.email_outbox_dir or None)
