"""Alert evaluation and notification delivery.

Rule kinds:
- new_family: a bot family was added/updated in the catalog within the window.
- spike: latest full hour's decisions > threshold× the trailing 24h hourly average.
- block_rate: latest hour's block rate > threshold× the trailing 24h block rate (and >5% abs).
"""

import logging
from datetime import datetime, timedelta
from typing import Any, Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings, get_settings
from fencepost_control.emails.messages import alert_email
from fencepost_control.models import (
    EVALUATED_ALERT_KINDS,
    AlertEvent,
    AlertRule,
    BotFamily,
    Site,
    UsageHourly,
)
from fencepost_control.services.alert_config import delivered_label, expand_destinations
from fencepost_control.services.emailer import EmailSender
from fencepost_control.services.slack import (
    SlackAlert,
    compose_alert_payload,
    overridable_family,
)

log = logging.getLogger("fencepost.alerts")

DEFAULT_THRESHOLDS = {"spike": 3.0, "block_rate": 2.0, "new_family": 0.0}

_TITLES = {
    "new_family": "New bot family in the catalog",
    "spike": "Traffic spike",
    "block_rate": "Block-rate jump",
    "low_confidence": "Unsure traffic",
    "anomaly": "Traffic anomaly",
    "content_theft": "Fresh content scraped fast",
}


class Notifier(Protocol):
    async def notify_slack(
        self, webhook_url: str, text: str, payload: dict[str, Any] | None = None
    ) -> None: ...


class HttpxNotifier:
    """Posts to Slack incoming webhooks. ``payload`` (Block Kit) wins over ``text``.

    ``settings`` gives the Slack builder its secret/base URL; ``client`` may be
    injected (tests use an httpx.MockTransport).
    """

    def __init__(
        self, settings: Settings | None = None, client: httpx.AsyncClient | None = None
    ) -> None:
        self.settings = settings
        self._client = client

    async def notify_slack(
        self, webhook_url: str, text: str, payload: dict[str, Any] | None = None
    ) -> None:
        body = payload if payload is not None else {"text": text}
        if self._client is not None:
            resp = await self._client.post(webhook_url, json=body)
        else:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(webhook_url, json=body)
        resp.raise_for_status()


class RecordingNotifier:
    """Test double: records every message, sends nothing."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings
        self.slack: list[dict[str, Any]] = []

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


def build_slack_alert(
    *,
    kind: str,
    site_id: str,
    site_name: str,
    message: str,
    payload: dict[str, Any] | None,
    settings: Settings,
    fired_at: datetime | None = None,
) -> SlackAlert:
    payload = payload or {}
    family = _alert_family(payload)
    dash = settings.dashboard_url.rstrip("/")
    route = payload.get("route")
    return SlackAlert(
        site_id=site_id,
        site_name=site_name,
        title=f"Fencepost: {_TITLES.get(kind, kind.replace('_', ' ').capitalize())}",
        summary=message,
        family=family,
        route=route if isinstance(route, str) else None,
        counts=_counts(payload),
        dashboard_link=f"{dash}/blocked" if family else f"{dash}/alerts",
        fired_at=fired_at,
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
) -> None:
    """Send one alert to one Slack destination.

    Alerts about a single family go out as Block Kit with Block/Allow buttons
    (signed URL buttons for plain webhooks; signed values when the Slack App's
    signing secret is configured, or the destination says ``interactive``).
    Everything else stays a plain ``text`` message, as before.
    """
    cfg = _resolve_settings(notifier, settings)
    alert = build_slack_alert(
        kind=kind,
        site_id=site_id,
        site_name=site_name,
        message=message,
        payload=payload,
        settings=cfg,
        fired_at=fired_at,
    )
    if alert.family is None:
        await notifier.notify_slack(dest["url"], message)
        return
    interactive = dest.get("interactive")
    if interactive is None:
        interactive = bool(cfg.slack_signing_secret)
    body = compose_alert_payload(
        alert, secret_key=cfg.secret_key, base_url=cfg.base_url, interactive=bool(interactive)
    )
    await notifier.notify_slack(dest["url"], body["text"], body)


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
) -> bool:
    """Send one alert to one inline destination. False when the entry is unusable."""
    if dest.get("type") == "email" and dest.get("to"):
        mail = alert_email(
            _resolve_settings(notifier, settings),
            kind,
            site_name,
            message,
            payload,
            fired_at,
            locale=dest.get("locale") or "en",
        )
        await emailer.send(dest["to"], mail.subject, mail.text, html=mail.html, kind=kind)
        return True
    if dest.get("type") == "slack" and dest.get("url"):
        await deliver_slack(
            notifier,
            dest,
            kind=kind,
            site_id=site_id,
            site_name=site_name,
            message=message,
            payload=payload,
            settings=settings,
            fired_at=fired_at,
        )
        return True
    return False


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
) -> list[str]:
    """Deliver to every destination; returns the labels of those that succeeded."""
    delivered: list[str] = []
    for dest in destinations:
        try:
            sent = await deliver_one(
                dest,
                kind=rule.kind,
                site_id=rule.site_id,
                site_name=site_name or rule.site_id,
                message=message,
                emailer=emailer,
                notifier=notifier,
                payload=payload,
                settings=settings,
                fired_at=fired_at,
            )
            if sent:
                delivered.append(delivered_label(dest))
        except Exception:  # alerting must never take the job down
            log.exception("alert delivery failed for rule %s (%s)", rule.id, dest.get("type"))
    return delivered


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
            )
            event.payload = {**payload, "delivered": delivered}

    await session.flush()
    return fired
