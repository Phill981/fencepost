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

from fencepost_control.models import AlertEvent, AlertRule, BotFamily, UsageHourly
from fencepost_control.services.emailer import EmailSender

log = logging.getLogger("fencepost.alerts")

DEFAULT_THRESHOLDS = {"spike": 3.0, "block_rate": 2.0, "new_family": 0.0}


class Notifier(Protocol):
    async def notify_slack(self, webhook_url: str, text: str) -> None: ...


class HttpxNotifier:
    async def notify_slack(self, webhook_url: str, text: str) -> None:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(webhook_url, json={"text": text})


class RecordingNotifier:
    """Test double."""

    def __init__(self) -> None:
        self.slack: list[dict[str, str]] = []

    async def notify_slack(self, webhook_url: str, text: str) -> None:
        self.slack.append({"url": webhook_url, "text": text})


async def _deliver(
    rule: AlertRule, message: str, emailer: EmailSender, notifier: Notifier
) -> None:
    for dest in rule.destinations or []:
        try:
            if dest.get("type") == "email" and dest.get("to"):
                await emailer.send(dest["to"], f"[Fencepost alert] {rule.kind}", message)
            elif dest.get("type") == "slack" and dest.get("url"):
                await notifier.notify_slack(dest["url"], message)
        except Exception:  # alerting must never take the job down
            log.exception("alert delivery failed for rule %s dest %s", rule.id, dest)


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
    rules = (await session.scalars(select(AlertRule).where(AlertRule.enabled))).all()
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
            await _deliver(rule, message, emailer, notifier)

    await session.flush()
    return fired
