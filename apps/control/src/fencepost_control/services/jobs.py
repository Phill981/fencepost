"""Org lifecycle (trial/grace/suspension), Stripe webhook application, and the daily job."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fencepost_control.config import Settings, get_settings
from fencepost_control.db import utcnow
from fencepost_control.emails import RenderedEmail
from fencepost_control.emails.messages import (
    invoice_paid_email,
    payment_failed_email,
    trial_ending_email,
)
from fencepost_control.models import AuditLog, Org, Site
from fencepost_control.services.alerts import Notifier, evaluate_alerts
from fencepost_control.services.anomaly import scan_anomalies
from fencepost_control.services.billing import PLANS, StripeGateway, overage_cost_cents
from fencepost_control.services.clickhouse import ClickHouse, clients_for
from fencepost_control.services.digest import send_weekly_digests
from fencepost_control.services.emailer import EmailSender
from fencepost_control.services.lowconf import _owner_email, scan_low_confidence
from fencepost_control.services.security import audit
from fencepost_control.services.theft import scan_content_theft
from fencepost_control.services.usage import (
    org_decisions_between,
    org_decisions_month_to_date,
)

log = logging.getLogger("fencepost.jobs")

#: The trial-ending email goes out once, this many days before the trial ends.
TRIAL_NOTICE_DAYS = 3
TRIAL_NOTICE_ACTION = "billing.trial_ending_notified"


async def _email_owner(
    session: AsyncSession, org: Org, emailer: EmailSender | None, mail: RenderedEmail
) -> bool:
    """Send a billing email to the org owner. Never raises: billing state wins."""
    if emailer is None:
        return False
    owner = await _owner_email(session, org.id)
    if not owner:
        log.warning("billing email %s: no owner email for org %s", mail.name, org.id)
        return False
    try:
        await emailer.send(owner, mail.subject, mail.text, html=mail.html)
    except Exception:
        log.exception("billing email %s failed for org %s", mail.name, org.id)
        return False
    return True


async def _trial_notice_sent(session: AsyncSession, org: Org) -> bool:
    rows = (
        await session.scalars(
            select(AuditLog).where(
                AuditLog.org_id == org.id, AuditLog.action == TRIAL_NOTICE_ACTION
            )
        )
    ).all()
    ends = org.trial_ends_at.isoformat() if org.trial_ends_at else None
    return any((row.diff_json or {}).get("trial_ends_at") == ends for row in rows)


def _ts(value: Any) -> datetime | None:
    return datetime.fromtimestamp(value, UTC).replace(tzinfo=None) if value else None


async def set_sites_status(session: AsyncSession, org_id: str, status: str) -> None:
    await session.execute(update(Site).where(Site.org_id == org_id).values(status=status))


async def activate_plan(session: AsyncSession, org: Org, plan: str, subscription_id: str | None):
    before = org.plan
    org.plan = plan
    org.trial_ends_at = None
    org.grace_until = None
    if subscription_id:
        org.stripe_subscription_id = subscription_id
    await set_sites_status(session, org.id, "active")
    audit(session, org.id, "stripe", "billing.plan_activated", org.id, {"from": before, "to": plan})


async def start_grace(session: AsyncSession, org: Org, grace_days: int, now: datetime) -> None:
    org.grace_until = now + timedelta(days=grace_days)
    audit(
        session,
        org.id,
        "stripe",
        "billing.payment_failed",
        org.id,
        {"grace_until": org.grace_until.isoformat()},
    )


async def downgrade_to_free(session: AsyncSession, org: Org, reason: str) -> None:
    before = org.plan
    org.plan = "free"
    org.stripe_subscription_id = None
    org.trial_ends_at = None
    org.grace_until = None
    audit(
        session,
        org.id,
        "system",
        "billing.downgraded",
        org.id,
        {"from": before, "to": "free", "reason": reason},
    )


async def apply_stripe_event(
    session: AsyncSession,
    event: dict[str, Any],
    emailer: EmailSender | None = None,
    settings: Settings | None = None,
) -> str:
    """Apply a Stripe webhook event. Returns a short description of what happened.

    With an ``emailer``, payment-failed and invoice-paid events also email the
    org owner (the console emailer unless real sending is configured).
    """
    cfg = settings or get_settings()
    etype = event.get("type", "")
    obj = (event.get("data") or {}).get("object") or {}

    async def org_for(customer_id: str | None, org_id: str | None) -> Org | None:
        if org_id:
            found = await session.get(Org, org_id)
            if found:
                return found
        if customer_id:
            return await session.scalar(select(Org).where(Org.stripe_customer_id == customer_id))
        return None

    metadata = obj.get("metadata") or {}
    org = await org_for(obj.get("customer"), metadata.get("org_id"))
    if org is None:
        return f"ignored {etype}: no matching org"

    if etype == "checkout.session.completed":
        plan = metadata.get("plan", "starter")
        if plan not in PLANS:
            return f"ignored {etype}: unknown plan {plan}"
        if obj.get("customer") and not org.stripe_customer_id:
            org.stripe_customer_id = obj["customer"]
        await activate_plan(session, org, plan, obj.get("subscription"))
        return f"activated {plan} for {org.id}"
    if etype == "invoice.payment_failed":
        await start_grace(session, org, cfg.grace_days, utcnow())
        mail = payment_failed_email(
            cfg,
            org.name,
            org.plan,
            org.grace_until,
            amount_cents=obj.get("amount_due"),
            currency=obj.get("currency"),
            invoice_url=obj.get("hosted_invoice_url"),
        )
        await _email_owner(session, org, emailer, mail)
        return f"grace started for {org.id}"
    if etype == "invoice.paid":
        recovered = org.grace_until is not None
        if recovered:
            org.grace_until = None
            await set_sites_status(session, org.id, "active")
            audit(session, org.id, "stripe", "billing.payment_recovered", org.id, {})
        amount = obj.get("amount_paid")
        if not amount and not recovered:
            return f"ignored {etype}: nothing paid"
        start, end = _ts(obj.get("period_start")), _ts(obj.get("period_end"))
        mail = invoice_paid_email(
            cfg,
            org.name,
            amount,
            currency=obj.get("currency"),
            invoice_number=obj.get("number"),
            period=(start, end) if start and end else None,
            invoice_url=obj.get("hosted_invoice_url"),
            recovered=recovered,
        )
        await _email_owner(session, org, emailer, mail)
        return f"payment recorded for {org.id}" + (" (grace cleared)" if recovered else "")
    if etype == "customer.subscription.deleted":
        await downgrade_to_free(session, org, "subscription deleted")
        return f"downgraded {org.id} to free"
    return f"ignored {etype}"


async def run_daily_tasks(
    session: AsyncSession,
    stripe: StripeGateway,
    emailer: EmailSender,
    notifier: Notifier,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """The daily job: trial notices + expiry, grace enforcement, spend caps, metering, alerts.

    Callable directly (tests, one-off CLI) or from the periodic scheduler task.
    """
    now = now or utcnow()
    cfg = settings or get_settings()
    report: dict[str, Any] = {
        "trials_expired": 0,
        "trial_notices": 0,
        "orgs_suspended": 0,
        "usage_reports": 0,
    }

    orgs = (await session.scalars(select(Org))).all()
    for org in orgs:
        # Trial ending soon: one email per trial end date, recorded in the audit log.
        if (
            org.trial_ends_at
            and not org.stripe_subscription_id
            and now < org.trial_ends_at <= now + timedelta(days=TRIAL_NOTICE_DAYS)
            and not await _trial_notice_sent(session, org)
        ):
            mail = trial_ending_email(cfg, org.name, org.plan, org.trial_ends_at, now)
            delivered = await _email_owner(session, org, emailer, mail)
            audit(
                session,
                org.id,
                "system",
                TRIAL_NOTICE_ACTION,
                org.id,
                {"trial_ends_at": org.trial_ends_at.isoformat(), "delivered": delivered},
            )
            await session.flush()
            report["trial_notices"] += 1

        # Trial expiry: trial over and no active subscription -> free.
        if org.trial_ends_at and org.trial_ends_at <= now and not org.stripe_subscription_id:
            await downgrade_to_free(session, org, "trial expired")
            report["trials_expired"] += 1

        # Grace expiry: payment still failing after the grace window -> suspend sites.
        if org.grace_until and org.grace_until <= now:
            await set_sites_status(session, org.id, "suspended")
            audit(session, org.id, "system", "billing.suspended", org.id, {"reason": "grace over"})
            report["orgs_suspended"] += 1

        # Spend cap: suspend when month-to-date overage cost exceeds the customer-set cap.
        if org.spend_cap_cents is not None:
            mtd = await org_decisions_month_to_date(session, org, now)
            cost = overage_cost_cents(org.plan, mtd)
            if cost > org.spend_cap_cents:
                await set_sites_status(session, org.id, "suspended")
                audit(
                    session,
                    org.id,
                    "system",
                    "billing.spend_cap_hit",
                    org.id,
                    {"overage_cents": cost, "cap_cents": org.spend_cap_cents},
                )
                report["orgs_suspended"] += 1

        # Metered usage: report yesterday's decisions to Stripe.
        if org.stripe_customer_id:
            day_start = (now - timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            day_end = day_start + timedelta(days=1)
            decisions = await org_decisions_between(session, org.id, day_start, day_end)
            if decisions:
                await stripe.report_usage(
                    org.stripe_customer_id, decisions, day_start.date().isoformat()
                )
                report["usage_reports"] += 1

    fired = await evaluate_alerts(session, emailer, notifier, now)
    report["alerts_fired"] = len(fired)
    await session.commit()
    log.info("daily job: %s", report)
    return report


async def run_hourly_tasks(
    session: AsyncSession,
    clickhouse: ClickHouse | None,
    emailer: EmailSender,
    settings: Settings,
    now: datetime | None = None,
    region: str | None = None,
) -> dict[str, Any]:
    """The hourly job: low-confidence scan, anomaly detection, content-theft radar.

    ``region`` limits the scans to the sites of one data region; the caller
    passes that region's ClickHouse (:func:`hourly_scheduler_loop` runs once
    per configured region), so a site is only ever read from its own store.

    Structured like :func:`run_daily_tasks`: callable directly (tests, one-off
    CLI) or from the periodic scheduler task. ``emailer`` should be the alert
    emailer (console unless both FENCEPOST_RESEND_API_KEY and
    FENCEPOST_ALERT_FROM are set). Each scan runs in its own try/except and
    commits on its own, so one failing (count reported as None, error logged)
    never stops the others.
    """
    report: dict[str, Any] = {}
    scans = (
        ("low_confidence_alerts", scan_low_confidence),
        ("anomaly_alerts", scan_anomalies),
        ("content_theft_alerts", scan_content_theft),
    )
    for key, scan in scans:
        try:
            fired = await scan(session, clickhouse, emailer, settings, now, region=region)
            await session.commit()
            report[key] = len(fired)
        except Exception:
            log.exception("hourly scan %s failed", key)
            await session.rollback()
            report[key] = None
    log.info("hourly job: %s", report)
    return report


async def run_weekly_digest(
    session: AsyncSession,
    clickhouse: ClickHouse | None,
    emailer: EmailSender,
    settings: Settings,
    now: datetime | None = None,
    region: str | None = None,
) -> dict[str, Any]:
    """The weekly job: the "Your week in bots" owner digest.

    ``region``: as for :func:`run_hourly_tasks` (one call per data region).

    Callable directly (tests, one-off CLI) or from the scheduler loop — the
    loop may invoke it as often as it likes: it only fires when ``now`` falls
    on ``FENCEPOST_DIGEST_WEEKDAY`` (default "monday"; empty disables it), and
    :func:`send_weekly_digests` skips every site that already has a
    ``weekly_digest`` alert_events row for the current ISO calendar week.
    ``emailer`` should be the alert emailer (console unless both
    FENCEPOST_RESEND_API_KEY and FENCEPOST_ALERT_FROM are set).
    """
    now = now or utcnow()
    weekday = settings.digest_weekday.strip().lower()
    if not weekday:
        return {"weekly_digests": 0, "skipped": "disabled"}
    if now.strftime("%A").lower() != weekday:
        return {"weekly_digests": 0, "skipped": f"not {weekday}"}
    if clickhouse is None:
        log.info("weekly digest skipped: no ClickHouse configured, nothing to report")
        return {"weekly_digests": 0, "skipped": "no clickhouse"}
    fired = await send_weekly_digests(session, clickhouse, emailer, settings, now, region=region)
    await session.commit()
    report = {"weekly_digests": len(fired)}
    log.info("weekly digest job: %s", report)
    return report


async def scheduler_loop(
    sessionmaker: async_sessionmaker[AsyncSession],
    stripe: StripeGateway,
    emailer: EmailSender,
    notifier: Notifier,
    interval_seconds: int = 24 * 3600,
) -> None:
    """Simple asyncio periodic task (enable with FENCEPOST_ENABLE_SCHEDULER=1)."""
    while True:
        try:
            async with sessionmaker() as session:
                await run_daily_tasks(session, stripe, emailer, notifier)
        except Exception:
            log.exception("daily job failed")
        await asyncio.sleep(interval_seconds)


async def hourly_scheduler_loop(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    emailer: EmailSender,
    interval_seconds: int = 3600,
) -> None:
    """Hourly companion to :func:`scheduler_loop` (same FENCEPOST_ENABLE_SCHEDULER flag).

    Also drives the weekly digest: calling :func:`run_weekly_digest` every hour
    is safe because it gates on the configured weekday and the per-site
    per-week alert_events marker.
    """
    while True:
        # One pass per data region with that region's store; sites of a
        # region without a store are not scanned (never against another
        # region's data). No store at all: the old single pass without one.
        stores: dict[str | None, ClickHouse | None] = dict(clients_for(settings.clickhouse_urls()))
        if not stores:
            stores = {None: None}
        for region, ch in stores.items():
            try:
                async with sessionmaker() as session:
                    await run_hourly_tasks(session, ch, emailer, settings, region=region)
                async with sessionmaker() as session:
                    await run_weekly_digest(session, ch, emailer, settings, region=region)
            except Exception:
                log.exception("hourly job failed (region %s)", region)
        await asyncio.sleep(interval_seconds)


def start_scheduler(app_state: Any, settings: Settings) -> list[asyncio.Task]:
    if not settings.enable_scheduler:
        return []
    return [
        asyncio.create_task(
            scheduler_loop(
                app_state.sessionmaker, app_state.stripe, app_state.emailer, app_state.notifier
            )
        ),
        asyncio.create_task(
            hourly_scheduler_loop(app_state.sessionmaker, settings, app_state.alert_emailer)
        ),
    ]
