"""Email provider abstraction: ConsoleEmailer for dev, Resend adapter behind RESEND_API_KEY."""

import logging
from typing import Protocol

import httpx

from fencepost_control.config import Settings

log = logging.getLogger("fencepost.email")


class EmailSender(Protocol):
    async def send(self, to: str, subject: str, body: str) -> None: ...


class ConsoleEmailer:
    """Dev emailer: logs instead of sending, and keeps messages for tests."""

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    async def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append({"to": to, "subject": subject, "body": body})
        log.info("EMAIL (console) to=%s subject=%r\n%s", to, subject, body)


class ResendEmailer:
    """Resend adapter (https://resend.com). Active when FENCEPOST_RESEND_API_KEY is set."""

    def __init__(self, api_key: str, email_from: str) -> None:
        self.api_key = api_key
        self.email_from = email_from

    async def send(self, to: str, subject: str, body: str) -> None:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"from": self.email_from, "to": [to], "subject": subject, "text": body},
            )
            resp.raise_for_status()


def make_emailer(settings: Settings) -> EmailSender:
    if settings.resend_api_key:
        return ResendEmailer(settings.resend_api_key, settings.email_from)
    return ConsoleEmailer()


def make_alert_emailer(settings: Settings) -> EmailSender:
    """Emailer for alert/low-confidence notifications.

    Real sending needs BOTH FENCEPOST_RESEND_API_KEY and FENCEPOST_ALERT_FROM.
    While either stays empty (the default), alerts log to the console instead
    of being sent — nothing ever goes out of a default-configured install.
    """
    if settings.resend_api_key and settings.alert_from:
        return ResendEmailer(settings.resend_api_key, settings.alert_from)
    return ConsoleEmailer()
