"""Alert evaluation and notification delivery.

Rule kinds:
- new_family: a bot family was added/updated in the catalog within the window.
- spike: latest full hour's decisions > threshold× the trailing 24h hourly average.
- block_rate: latest hour's block rate > threshold× the trailing 24h block rate (and >5% abs).
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings, get_settings
from fencepost_control.emails.messages import alert_email, alert_message
from fencepost_control.emails.render import RenderedEmail
from fencepost_control.models import (
    EVALUATED_ALERT_KINDS,
    AlertDestination,
    AlertEvent,
    AlertRule,
    BotFamily,
    Site,
    UsageHourly,
)
from fencepost_control.services import webhook_queue
from fencepost_control.services.alert_config import delivered_label, expand_destinations
from fencepost_control.services.emailer import EmailSender
from fencepost_control.services.slack import (
    SlackAlert,
    compose_alert_payload,
    fallback_text,
    overridable_family,
)
from fencepost_control.services.webhooks import (
    GuardedTransport,
    WebhookDeliveryError,
    WebhookSender,
    build_event,
    system_resolver,
)

log = logging.getLogger("fencepost.alerts")

DEFAULT_THRESHOLDS = {"spike": 3.0, "block_rate": 2.0, "new_family": 0.0}

#: Slack and webhook titles, in the org owner's language.
TITLES = {
    "en": {
        "new_family": "New bot family in the catalog",
        "spike": "Traffic spike",
        "block_rate": "Block-rate jump",
        "low_confidence": "Unsure traffic",
        "weekly_digest": "Your week in bots",
        "anomaly": "Traffic anomaly",
        "content_theft": "Fresh content scraped fast",
        "test": "Test alert",
    },
    "de": {
        "new_family": "Neue Bot-Familie im Katalog",
        "spike": "Traffic-Spitze",
        "block_rate": "Sprung der Blockierrate",
        "low_confidence": "Unsicherer Traffic",
        "weekly_digest": "Ihre Woche mit Bots",
        "anomaly": "Traffic-Anomalie",
        "content_theft": "Neue Inhalte schnell abgegriffen",
        "test": "Testalarm",
    },
}
_TITLES = TITLES["en"]


def title_for(kind: str, locale: str = "en") -> str:
    titles = TITLES.get(locale, TITLES["en"])
    return titles.get(kind) or _TITLES.get(kind) or kind.replace("_", " ").capitalize()


class Notifier(Protocol):
    webhooks: WebhookSender

    async def notify_slack(
        self, webhook_url: str, text: str, payload: dict[str, Any] | None = None
    ) -> None: ...


class SlackUrlRefused(ValueError):
    """A Slack destination URL outside the allowed Slack hosts (never sent)."""


def check_slack_url(url: str, settings: Settings) -> None:
    """Refuse anything but https on an allowed Slack host, whatever stored the URL."""
    try:
        parts = urlsplit(url or "")
        parts.port  # noqa: B018  (raises on a malformed port)
    except ValueError as exc:
        raise SlackUrlRefused("malformed Slack URL") from exc
    host = (parts.hostname or "").lower()
    if (
        parts.scheme != "https"
        or host not in settings.slack_response_host_list
        or parts.username is not None
        or parts.password is not None
        or parts.port not in (None, 443)
    ):
        raise SlackUrlRefused(f"Slack URL host {host!r} is not an allowed Slack host")


class HttpxNotifier:
    """Posts to Slack incoming webhooks. ``payload`` (Block Kit) wins over ``text``.

    ``settings`` gives the Slack builder its secret/base URL; ``client`` may be
    injected (tests use an httpx.MockTransport). ``webhooks`` sends the generic
    webhook destinations (services/webhooks.py, SSRF-guarded).
    """

    def __init__(
        self, settings: Settings | None = None, client: httpx.AsyncClient | None = None
    ) -> None:
        self.settings = settings
        self._client = client
        self.webhooks = WebhookSender(settings or get_settings())

    async def notify_slack(
        self, webhook_url: str, text: str, payload: dict[str, Any] | None = None
    ) -> None:
        cfg = self.settings or get_settings()
        check_slack_url(webhook_url, cfg)
        body = payload if payload is not None else {"text": text}
        if self._client is not None:
            resp = await self._client.post(webhook_url, json=body)
        else:
            transport = GuardedTransport(system_resolver, bool(cfg.webhook_allow_private))
            async with httpx.AsyncClient(
                transport=transport, timeout=10, follow_redirects=False, trust_env=False
            ) as client:
                resp = await client.post(webhook_url, json=body)
        resp.raise_for_status()


class RecordingNotifier:
    """Test double: records every Slack message and webhook request, sends nothing."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings
        self.slack: list[dict[str, Any]] = []
        self.webhook: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            self.webhook.append(request)
            return httpx.Response(200, text="ok")

        self.webhooks = WebhookSender(
            settings or get_settings(), transport=httpx.MockTransport(answer)
        )

    async def notify_slack(
        self, webhook_url: str, text: str, payload: dict[str, Any] | None = None
    ) -> None:
        self.slack.append({"url": webhook_url, "text": text, "payload": payload})


def _alert_family(payload: dict[str, Any] | None) -> str | None:
    """The single family an alert is about, if any (only those get buttons)."""
    payload = payload or {}
    family = payload.get("family")
    if isinstance(family, str) and overridable_family(family):
        return family
    families = payload.get("families")
    if isinstance(families, list) and len(families) == 1 and isinstance(families[0], str):
        return families[0] if overridable_family(families[0]) else None
    return None


def _counts(payload: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in payload.items():
        if key in ("family", "families", "route", "delivered", "sample_request_id"):
            continue
        if isinstance(value, bool) or not isinstance(value, int | float):
            continue
        out[key] = round(value, 3) if isinstance(value, float) else value
    return out


@dataclass
class AlertNotice:
    """One alert as every destination type needs it.

    ``message`` is the stored English line. ``summary(locale)`` words it in
    another language (default: the rule kinds' own wording from the emails);
    ``email(locale)`` renders the kind's own email (default: the rule-alert
    email); ``data`` is the webhook payload's ``data`` (default: ``payload``).
    """

    kind: str
    site_id: str
    site_name: str
    message: str
    payload: dict[str, Any] = field(default_factory=dict)
    fired_at: datetime | None = None
    summary: Callable[[str], str] | None = None
    email: Callable[[str], Awaitable[RenderedEmail]] | None = None
    data: dict[str, Any] | None = None
    link: str | None = None

    def summary_in(self, locale: str) -> str:
        if self.summary is not None:
            return self.summary(locale)
        if locale == "en":
            return self.message
        return alert_message(self.kind, self.site_name, self.payload, locale) or self.message

    def webhook_data(self) -> dict[str, Any]:
        data = self.data if self.data is not None else self.payload
        return {k: v for k, v in data.items() if k != "delivered"}


def bundle_summary(lines: list[str]) -> str:
    """One line as it is; several as a bullet list (Slack mrkdwn and webhook text alike)."""
    if len(lines) == 1:
        return lines[0]
    return "\n".join(f"• {line}" for line in lines)


def build_slack_alert(
    *,
    kind: str,
    site_id: str,
    site_name: str,
    message: str,
    payload: dict[str, Any] | None,
    settings: Settings,
    fired_at: datetime | None = None,
    locale: str = "en",
    link: str | None = None,
) -> SlackAlert:
    payload = payload or {}
    family = _alert_family(payload)
    dash = settings.dashboard_url.rstrip("/")
    route = payload.get("route")
    return SlackAlert(
        site_id=site_id,
        site_name=site_name,
        title=f"Fencepost: {title_for(kind, locale)}",
        summary=message,
        family=family,
        route=route if isinstance(route, str) else None,
        counts=_counts(payload),
        dashboard_link=link or (f"{dash}/blocked" if family else f"{dash}/alerts"),
        fired_at=fired_at,
        locale=locale,
    )


def _resolve_settings(notifier: Notifier, settings: Settings | None) -> Settings:
    return settings or getattr(notifier, "settings", None) or get_settings()


async def deliver_slack(
    notifier: Notifier,
    dest: dict[str, Any],
    *,
    kind: str,
    site_id: str,
    site_name: str,
    message: str,
    payload: dict[str, Any] | None = None,
    settings: Settings | None = None,
    fired_at: datetime | None = None,
    locale: str = "en",
    link: str | None = None,
) -> None:
    """Send one alert to one Slack destination, in ``locale``.

    Alerts about a single family go out as Block Kit with Block/Allow buttons
    (signed URL buttons for plain webhooks; signed values when the Slack App's
    signing secret is configured, or the destination says ``interactive``).
    Everything else is a plain ``text`` message.
    """
    cfg = _resolve_settings(notifier, settings)
    check_slack_url(dest["url"], cfg)
    alert = build_slack_alert(
        kind=kind,
        site_id=site_id,
        site_name=site_name,
        message=message,
        payload=payload,
        settings=cfg,
        fired_at=fired_at,
        locale=locale,
        link=link,
    )
    if alert.family is None:
        text = message if locale == "en" and kind in _PLAIN_EN else _plain(alert)
        await notifier.notify_slack(dest["url"], text)
        return
    interactive = dest.get("interactive")
    if interactive is None:
        interactive = bool(cfg.slack_signing_secret)
    body = compose_alert_payload(
        alert, secret_key=cfg.secret_key, base_url=cfg.base_url, interactive=bool(interactive)
    )
    await notifier.notify_slack(dest["url"], body["text"], body)


#: Kinds whose plain Slack text in English is the stored line itself (as before).
_PLAIN_EN = ("new_family", "spike", "block_rate", "test")


def _plain(alert: SlackAlert) -> str:
    return fallback_text(alert)


async def deliver_notice(
    dest: dict[str, Any],
    notice: AlertNotice,
    *,
    emailer: EmailSender,
    notifier: Notifier,
    settings: Settings | None = None,
    db: AsyncSession | None = None,
) -> bool:
    """Send one alert to one destination. False when the entry is unusable.

    Raises when the delivery itself failed (the callers log or report it).
    Webhooks are queued in ``db`` (services/webhook_queue.py) and count as
    delivered here; test sends are posted at once, one attempt.
    """
    cfg = _resolve_settings(notifier, settings)
    locale = dest.get("locale") or "en"
    if dest.get("type") == "email" and dest.get("to"):
        if notice.email is not None:
            mail = await notice.email(locale)
        else:
            mail = alert_email(
                cfg, notice.kind, notice.site_name, notice.message, notice.payload,
                notice.fired_at, locale=locale,
            )
        await emailer.send(dest["to"], mail.subject, mail.text, html=mail.html, kind=notice.kind)
        return True
    if dest.get("type") == "slack" and dest.get("url"):
        await deliver_slack(
            notifier,
            dest,
            kind=notice.kind,
            site_id=notice.site_id,
            site_name=notice.site_name,
            message=notice.summary_in(locale),
            payload=notice.payload,
            settings=cfg,
            fired_at=notice.fired_at,
            locale=locale,
            link=notice.link,
        )
        return True
    if dest.get("type") == "webhook" and dest.get("destination_id") and db is not None:
        row = await db.get(AlertDestination, dest["destination_id"])
        if row is None or row.kind != "webhook" or not row.secret_enc:
            return False
        dash = cfg.dashboard_url.rstrip("/")
        event = build_event(
            event_type="alert.test" if notice.kind == "test" else "alert.fired",
            kind=notice.kind,
            site_id=notice.site_id,
            site_name=notice.site_name,
            title=title_for(notice.kind, locale),
            summary=notice.summary_in(locale),
            data=notice.webhook_data(),
            locale=locale,
            dashboard_link=notice.link or f"{dash}/alerts",
            fired_at=notice.fired_at,
        )
        if notice.kind != "test":
            # Durable: sent by the queue worker once the alert's transaction commits.
            await webhook_queue.enqueue(db, row, event)
            return True
        attempts = await notifier.webhooks.deliver(
            db, row, event, retry=False, secret_key=cfg.secret_key
        )
        if not attempts or not attempts[-1].ok:
            raise WebhookDeliveryError(attempts[-1])
        return True
    return False


async def deliver_one(
    dest: dict[str, Any],
    *,
    kind: str,
    site_id: str,
    site_name: str,
    message: str,
    emailer: EmailSender,
    notifier: Notifier,
    payload: dict[str, Any] | None = None,
    settings: Settings | None = None,
    fired_at: datetime | None = None,
    db: AsyncSession | None = None,
) -> bool:
    """Send one rule alert to one destination. False when the entry is unusable."""
    notice = AlertNotice(
        kind=kind, site_id=site_id, site_name=site_name, message=message,
        payload=payload or {}, fired_at=fired_at,
    )
    return await deliver_notice(
        dest, notice, emailer=emailer, notifier=notifier, settings=settings, db=db
    )


async def deliver_all(
    destinations: list[dict[str, Any]],
    notice: AlertNotice,
    *,
    emailer: EmailSender,
    notifier: Notifier,
    settings: Settings | None = None,
    db: AsyncSession | None = None,
    what: str = "",
) -> list[str]:
    """Deliver to every destination; returns the labels of those that succeeded."""
    delivered: list[str] = []
    for dest in destinations:
        try:
            sent = await deliver_notice(
                dest, notice, emailer=emailer, notifier=notifier, settings=settings, db=db
            )
            if sent:
                delivered.append(delivered_label(dest))
        except Exception:  # alerting must never take the job down
            log.exception(
                "alert delivery failed for %s (%s)", what or notice.kind, dest.get("type")
            )
    return delivered


async def deliver_system_alert(
    session: AsyncSession,
    site: Site,
    targets: list[dict[str, Any]],
    notice: AlertNotice,
    *,
    emailer: EmailSender,
    notifier: Notifier | None,
    settings: Settings,
) -> list[str]:
    """A system alert (scan) to its targets (:func:`system_targets`): the owner
    and/or the destinations its rule picks.

    Email goes through ``emailer`` with the alert's kind, so every recipient's
    notification preferences and unsubscribe apply; Slack and webhooks are the
    organization's and have no per-user switch.
    """
    if notifier is None:
        notifier = HttpxNotifier(settings=settings)
    return await deliver_all(
        targets, notice, emailer=emailer, notifier=notifier, settings=settings, db=session,
        what=f"{notice.kind} on {site.id}",
    )


async def _deliver(
    rule: AlertRule,
    destinations: list[dict[str, Any]],
    message: str,
    emailer: EmailSender,
    notifier: Notifier,
    payload: dict[str, Any] | None = None,
    site_name: str | None = None,
    settings: Settings | None = None,
    fired_at: datetime | None = None,
    db: AsyncSession | None = None,
) -> list[str]:
    notice = AlertNotice(
        kind=rule.kind, site_id=rule.site_id, site_name=site_name or rule.site_id,
        message=message, payload=payload or {}, fired_at=fired_at,
    )
    return await deliver_all(
        destinations, notice, emailer=emailer, notifier=notifier, settings=settings, db=db,
        what=f"rule {rule.id}",
    )


def _window(rows: list[UsageHourly], start: datetime, end: datetime) -> list[UsageHourly]:
    return [r for r in rows if start <= r.hour < end]


async def evaluate_alerts(
    session: AsyncSession,
    emailer: EmailSender,
    notifier: Notifier,
    now: datetime,
) -> list[AlertEvent]:
    """Evaluate all enabled rules; persist and deliver fired events. Returns fired events."""
    fired: list[AlertEvent] = []
    rules = (
        await session.scalars(
            select(AlertRule).where(
                AlertRule.enabled, AlertRule.kind.in_(EVALUATED_ALERT_KINDS)
            )
        )
    ).all()
    latest_hour = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)

    new_families: list[BotFamily] | None = None

    for rule in rules:
        threshold = rule.threshold or DEFAULT_THRESHOLDS[rule.kind]
        message: str | None = None
        payload: dict[str, Any] = {}

        if rule.kind == "new_family":
            if new_families is None:
                cutoff = now - timedelta(hours=24)
                new_families = list(
                    (
                        await session.scalars(
                            select(BotFamily).where(BotFamily.updated_at >= cutoff)
                        )
                    ).all()
                )
            if new_families:
                names = ", ".join(f.id for f in new_families)
                message = f"New/updated bot families in the catalog: {names}"
                payload = {"families": [f.id for f in new_families]}
        else:
            rows = list(
                (
                    await session.scalars(
                        select(UsageHourly).where(
                            UsageHourly.site_id == rule.site_id,
                            UsageHourly.hour >= latest_hour - timedelta(hours=24),
                            UsageHourly.hour <= latest_hour,
                        )
                    )
                ).all()
            )
            latest = next((r for r in rows if r.hour == latest_hour), None)
            trailing = _window(rows, latest_hour - timedelta(hours=24), latest_hour)
            if latest and trailing:
                if rule.kind == "spike":
                    avg = sum(r.decisions for r in trailing) / len(trailing)
                    if avg > 0 and latest.decisions > threshold * avg:
                        message = (
                            f"Traffic spike on {rule.site_id}: {latest.decisions} decisions "
                            f"in the last hour vs trailing avg {avg:.0f}"
                        )
                        payload = {"decisions": latest.decisions, "trailing_avg": avg}
                elif rule.kind == "block_rate":
                    t_dec = sum(r.decisions for r in trailing)
                    t_blk = sum(r.blocked for r in trailing)
                    trail_rate = (t_blk / t_dec) if t_dec else 0.0
                    rate = (latest.blocked / latest.decisions) if latest.decisions else 0.0
                    if rate > 0.05 and rate > threshold * max(trail_rate, 0.001):
                        message = (
                            f"Block-rate jump on {rule.site_id}: {rate:.1%} in the last hour "
                            f"vs trailing {trail_rate:.1%}"
                        )
                        payload = {"block_rate": rate, "trailing_rate": trail_rate}

        if message:
            event = AlertEvent(
                rule_id=rule.id,
                site_id=rule.site_id,
                kind=rule.kind,
                message=message,
                payload=payload,
            )
            session.add(event)
            fired.append(event)
            site = await session.get(Site, rule.site_id)
            delivered = await _deliver(
                rule,
                await expand_destinations(session, rule),
                message,
                emailer,
                notifier,
                payload=payload,
                site_name=site.name if site else None,
                fired_at=now,
                db=session,
            )
            event.payload = {**payload, "delivered": delivered}

    await session.flush()
    return fired
