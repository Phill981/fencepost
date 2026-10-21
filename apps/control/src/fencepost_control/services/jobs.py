"""Org lifecycle (trial/grace/suspension), Stripe webhook application, and the daily job."""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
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
from fencepost_control.services import locale as loc
from fencepost_control.services import notify_prefs, sessions, webhook_queue
from fencepost_control.services.alerts import Notifier, evaluate_alerts
from fencepost_control.services.anomaly import scan_anomalies
from fencepost_control.services.billing import PLANS, StripeGateway, overage_cost_cents
from fencepost_control.services.clickhouse import ClickHouse, clients_for
from fencepost_control.services.digest import send_weekly_digests
from fencepost_control.services.emailer import EmailSender
from fencepost_control.services.lowconf import _owner_email, scan_low_confidence
from fencepost_control.services.plans import normalize_plan
from fencepost_control.services.security import audit
from fencepost_control.services.stripe_objects import plan_from_subscription, subscription_summary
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
    session: AsyncSession,
    org: Org,
    emailer: EmailSender | None,
    build: Callable[[str], RenderedEmail],
    kind: str | None = None,
) -> bool:
    """Send a billing email, built in the owner's language. Never raises: billing state wins.

    ``kind``: an optional reminder (``trial_ending``) the owner may have turned
    off (services/notify_prefs.py); payment and invoice mail pass none.
    """
    if emailer is None:
        return False
    owner = await _owner_email(session, org.id)
    if not owner:
        log.warning("billing email for org %s: no owner email", org.id)
        return False
    if kind and not await notify_prefs.allowed(session, owner, kind):
        log.info("billing email %s for org %s skipped: turned off", kind, org.id)
        return False
    mail = build(await loc.for_email(session, owner))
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


GRACE_DAYS = 7
#: The org audit log (Settings → Audit log) is kept this long.
AUDIT_RETENTION_DAYS = 730


async def activate_plan(session: AsyncSession, org: Org, plan: str, subscription_id: str | None):
    before = org.plan
    org.plan = plan
    org.trial_ends_at = None
    org.grace_until = None
    org.subscription_status = org.subscription_status or "active"
    if subscription_id:
        org.stripe_subscription_id = subscription_id
    await set_sites_status(session, org.id, "active")
    audit(session, org.id, "stripe", "billing.plan_activated", org.id, {"from": before, "to": plan})


async def start_grace(session: AsyncSession, org: Org, grace_days: int, now: datetime) -> bool:
    """Open the grace window at the FIRST failed payment; False when one is already open.

    Stripe retries a failed invoice several times and sends invoice.payment_failed
    for every attempt; restarting the window on each would mean never suspending.
    """
    if org.grace_until is not None:
        return False
    org.grace_until = now + timedelta(days=grace_days)
    audit(
        session,
        org.id,
        "stripe",
        "billing.payment_failed",
        org.id,
        {"grace_until": org.grace_until.isoformat()},
    )
    return True


async def end_grace(session: AsyncSession, org: Org) -> bool:
    """A paid invoice closes the grace window and un-suspends sites a lapsed grace suspended."""
    if org.grace_until is None:
        return False
    org.grace_until = None
    await set_sites_status(session, org.id, "active")
    audit(session, org.id, "stripe", "billing.payment_recovered", org.id, {})
    return True


async def downgrade_to_free(session: AsyncSession, org: Org, reason: str) -> None:
    before = org.plan
    org.plan = "free"
    org.stripe_subscription_id = None
    org.trial_ends_at = None
    org.grace_until = None
    org.cancel_at_period_end = False
    org.current_period_end = None
    audit(
        session,
        org.id,
        "system",
        "billing.downgraded",
        org.id,
        {"from": before, "to": "free", "reason": reason},
    )


def _mirror_subscription(org: Org, sub: dict[str, Any]) -> None:
    summary = subscription_summary(sub)
    org.subscription_status = summary["status"]
    org.cancel_at_period_end = summary["cancel_at_period_end"]
    org.current_period_end = summary["current_period_end"]


async def _sync_subscription(
    session: AsyncSession, org: Org, etype: str, sub: dict[str, Any]
) -> str:
    sub_id = sub.get("id")
    status = sub.get("status")
    current = org.stripe_subscription_id
    if etype == "customer.subscription.updated" and current and sub_id and sub_id != current:
        return f"ignored {etype}: {sub_id} is not the org's subscription"
    if status == "incomplete":  # first payment still pending (e.g. 3-D Secure)
        return f"ignored {etype}: subscription incomplete"
    if status in ("canceled", "incomplete_expired"):
        _mirror_subscription(org, sub)
        await downgrade_to_free(session, org, f"subscription {status}")
        return f"downgraded {org.id} to free"
    plan = plan_from_subscription(sub)
    _mirror_subscription(org, sub)
    if plan is None:
        return f"synced {etype} for {org.id}: no known plan price"
    if sub_id != current and status in ("active", "trialing"):
        await activate_plan(session, org, plan, sub_id)
        return f"activated {plan} for {org.id}"
    if plan != org.plan:
        before = org.plan
        org.plan = plan
        audit(session, org.id, "stripe", "billing.plan_changed", org.id,
              {"from": before, "to": plan})
        return f"changed {org.id} from {before} to {plan}"
    return f"synced {etype} for {org.id}: {status}"


async def apply_stripe_event(
    session: AsyncSession,
    event: dict[str, Any],
    emailer: EmailSender | None = None,
    settings: Settings | None = None,
) -> str:
    """Apply a Stripe webhook event. Returns a short description of what happened.

    Real and FakeStripe events take exactly this path (api/billing.py). Stripe
    does not guarantee delivery order, so every branch is idempotent. With an
    ``emailer``, the first failed payment and every paid invoice also email the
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
        plan = normalize_plan(metadata.get("plan")) if metadata.get("plan") else "starter"
        if plan not in PLANS:
            return f"ignored {etype}: unknown plan {plan}"
        if obj.get("customer") and not org.stripe_customer_id:
            org.stripe_customer_id = obj["customer"]
        sub_id = obj.get("subscription")
        if sub_id and sub_id == org.stripe_subscription_id and org.plan == plan:
            return f"already active: {plan} for {org.id}"
        await activate_plan(session, org, plan, sub_id)
        return f"activated {plan} for {org.id}"
    if etype in ("customer.subscription.created", "customer.subscription.updated"):
        return await _sync_subscription(session, org, etype, obj)
    if etype == "invoice.paid":
        recovered = await end_grace(session, org)
        amount = obj.get("amount_paid")
        if amount or recovered:  # no receipt for zero-amount invoices
            start, end = _ts(obj.get("period_start")), _ts(obj.get("period_end"))
            period = (start, end) if start and end else None
            await _email_owner(
                session,
                org,
                emailer,
                lambda locale: invoice_paid_email(
                    cfg,
                    org.name,
                    amount,
                    currency=obj.get("currency"),
                    invoice_number=obj.get("number"),
                    period=period,
                    invoice_url=obj.get("hosted_invoice_url"),
                    recovered=recovered,
                    locale=locale,
                ),
            )
        if recovered:
            return f"payment recovered for {org.id}"
        return f"invoice paid for {org.id}"
    if etype == "invoice.payment_failed":
        if not await start_grace(session, org, GRACE_DAYS, utcnow()):
            return f"grace already running for {org.id}"
        await _email_owner(
            session,
            org,
            emailer,
            lambda locale: payment_failed_email(
                cfg,
                org.name,
                org.plan,
                org.grace_until,
                grace_days=GRACE_DAYS,
                amount_cents=obj.get("amount_due"),
                currency=obj.get("currency"),
                invoice_url=obj.get("hosted_invoice_url"),
                locale=locale,
            ),
        )
        return f"grace started for {org.id}"
    if etype == "customer.subscription.deleted":
        current = org.stripe_subscription_id
        if current and obj.get("id") and obj["id"] != current:
            return f"ignored {etype}: {obj['id']} is not the org's subscription"
        org.subscription_status = "canceled"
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
    alert_emailer: EmailSender | None = None,
) -> dict[str, Any]:
    """The daily job: trial notices + expiry, grace enforcement, spend caps, metering, alerts.

    Callable directly (tests, one-off CLI) or from the periodic scheduler task.
    ``alert_emailer``: the notification sender for rule alerts (unsubscribe
    headers, preferences); ``emailer`` when omitted.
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
            delivered = await _email_owner(
                session,
                org,
                emailer,
                lambda locale, org=org: trial_ending_email(
                    cfg, org.name, org.plan, org.trial_ends_at, now, locale=locale
                ),
                kind="trial_ending",
            )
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

    fired = await evaluate_alerts(session, alert_emailer or emailer, notifier, now)
    report["alerts_fired"] = len(fired)
    # Retention (docs/security/data-retention in docs/security/README.md):
    # ended sessions after 30 days, the org audit log after 24 months.
    report["sessions_purged"] = await sessions.purge_ended(session, now)
    report["audit_rows_purged"] = (
        await session.execute(
            delete(AuditLog).where(AuditLog.at < now - timedelta(days=AUDIT_RETENTION_DAYS))
        )
    ).rowcount or 0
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
    notifier: Notifier | None = None,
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
            fired = await scan(
                session, clickhouse, emailer, settings, now, region=region, notifier=notifier
            )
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
    notifier: Notifier | None = None,
) -> dict[str, Any]:
    """The weekly job: the "Your week in bots" digest.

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
    fired = await send_weekly_digests(
        session, clickhouse, emailer, settings, now, region=region, notifier=notifier
    )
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
    alert_emailer: EmailSender | None = None,
) -> None:
    """Simple asyncio periodic task (enable with FENCEPOST_ENABLE_SCHEDULER=1)."""
    while True:
        try:
            async with sessionmaker() as session:
                await run_daily_tasks(
                    session, stripe, emailer, notifier, alert_emailer=alert_emailer
                )
        except Exception:
            log.exception("daily job failed")
        await asyncio.sleep(interval_seconds)


async def hourly_scheduler_loop(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    emailer: EmailSender,
    interval_seconds: int = 3600,
    notifier: Notifier | None = None,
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
                    await run_hourly_tasks(
                        session, ch, emailer, settings, region=region, notifier=notifier
                    )
                async with sessionmaker() as session:
                    await run_weekly_digest(
                        session, ch, emailer, settings, region=region, notifier=notifier
                    )
            except Exception:
                log.exception("hourly job failed (region %s)", region)
        await asyncio.sleep(interval_seconds)


def start_scheduler(app_state: Any, settings: Settings) -> list[asyncio.Task]:
    """The periodic tasks: the alert-webhook queue worker (FENCEPOST_WEBHOOK_WORKER,
    on by default, safe on every replica), the daily and hourly jobs
    (FENCEPOST_ENABLE_SCHEDULER, one replica)."""
    tasks: list[asyncio.Task] = []
    if settings.webhook_worker:
        tasks.append(
            asyncio.create_task(
                webhook_queue.worker_loop(
                    app_state.sessionmaker,
                    lambda: app_state.notifier.webhooks,
                    settings.secret_key,
                    interval_seconds=settings.webhook_queue_interval,
                )
            )
        )
    if not settings.enable_scheduler:
        return tasks
    return tasks + [
        asyncio.create_task(
            scheduler_loop(
                app_state.sessionmaker,
                app_state.stripe,
                app_state.emailer,
                app_state.notifier,
                alert_emailer=app_state.alert_emailer,
            )
        ),
        asyncio.create_task(
            hourly_scheduler_loop(
                app_state.sessionmaker,
                settings,
                app_state.alert_emailer,
                notifier=app_state.notifier,
            )
        ),
    ]
