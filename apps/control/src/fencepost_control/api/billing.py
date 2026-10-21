"""Billing endpoints + Stripe webhook.

Three surfaces over the same service functions:

- org-scoped management API: ``/api/v1/orgs/{id}/billing…`` (session or mgmt token);
- dashboard-compat API: ``/api/v1/billing…`` (resolved like every dashboard
  call via ``dash_ctx``; camelCase shapes mirror apps/dashboard/src/lib/api/billing.ts);
- ``POST /webhooks/stripe``: the only place subscription state changes. FakeStripe
  delivers its events through :func:`process_webhook` too, so the offline flow
  exercises exactly the code a live Stripe account would hit.

Every purchase-side action (checkout, portal, spend cap) is owner-only.
"""

import logging
import math
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import DashCtx, dash_ctx
from fencepost_control.api.deps import Actor, get_actor, get_db, org_role, require_org
from fencepost_control.config import DEV_ENVIRONMENTS, Settings
from fencepost_control.db import utcnow
from fencepost_control.models import Org, Site
from fencepost_control.schemas import (
    CheckoutRequest,
    DashSpendCapRequest,
    PortalRequest,
    SpendCapRequest,
)
from fencepost_control.services import demo_dashboard as demo
from fencepost_control.services import org_mfa
from fencepost_control.services.billing import (
    OVERAGE_CENTS_PER_1M,
    PLANS,
    FakeStripe,
    StripeGateway,
    overage_cost_cents,
)
from fencepost_control.services.emailer import EmailSender
from fencepost_control.services.fake_stripe import FakeStripeError, webhook_secret_for
from fencepost_control.services.jobs import apply_stripe_event
from fencepost_control.services.plans import (
    PAY_PER_CRAWL_COMMISSION_PCT,
    TRIAL_PLAN,
    catalog,
    entitlements,
    normalize_plan,
    plan_out,
    upgrade_url,
)
from fencepost_control.services.security import audit
from fencepost_control.services.usage import org_decisions_month_to_date

log = logging.getLogger("fencepost.billing")

router = APIRouter(tags=["billing"])
dashboard_router = APIRouter(tags=["billing"])
webhook_router = APIRouter(tags=["billing"])

#: Statuses in which the org still has a subscription (a new Checkout would
#: create a second one; plan changes go through the portal instead).
LIVE_SUBSCRIPTION = ("active", "trialing", "past_due", "unpaid", "incomplete")


# --------------------------------------------------------------------------
# Gateway wiring + webhook processing
# --------------------------------------------------------------------------


class WebhookRejected(Exception):
    """Bad payload or signature: the event is not applied."""


async def process_webhook(
    db: AsyncSession,
    gateway: StripeGateway,
    payload: bytes,
    signature: str | None,
    emailer: EmailSender | None = None,
    settings: Settings | None = None,
) -> str:
    """Verify, apply, commit: what POST /webhooks/stripe does for every event."""
    try:
        event = gateway.verify_webhook(payload, signature)
    except Exception as exc:
        raise WebhookRejected(str(exc)) from exc
    result = await apply_stripe_event(db, event, emailer, settings)
    await db.commit()
    log.info("stripe event %s %s: %s", event.get("id"), event.get("type"), result)
    return result


def bind_gateway(app: FastAPI) -> StripeGateway:
    """Give a FakeStripe the app's database and webhook path (idempotent)."""
    gateway = app.state.stripe
    if isinstance(gateway, FakeStripe) and not gateway.bound:
        settings = app.state.settings
        sessionmaker = app.state.sessionmaker
        dev = settings.environment in DEV_ENVIRONMENTS

        async def deliver(payload: bytes, signature: str) -> str:
            async with sessionmaker() as db:
                return await process_webhook(
                    db, app.state.stripe, payload, signature, app.state.emailer, settings
                )

        gateway.bind(
            sessionmaker=sessionmaker,
            deliver=deliver,
            dashboard_url=settings.dashboard_url,
            base_url=settings.base_url,
            hosted_pages=dev,
            accept_unsigned=dev,
            external_webhooks=dev,
            webhook_secret=webhook_secret_for(settings.secret_key),
        )
    return gateway


def gateway_for(request: Request) -> StripeGateway:
    return bind_gateway(request.app)


async def _gateway_call(coro):
    try:
        return await coro
    except HTTPException:
        raise
    except FakeStripeError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    except Exception as exc:
        log.exception("stripe call failed")
        raise HTTPException(status_code=502, detail="Stripe request failed") from exc


# --------------------------------------------------------------------------
# Shared actions
# --------------------------------------------------------------------------


def has_live_subscription(org: Org) -> bool:
    return bool(org.stripe_subscription_id) and (
        org.subscription_status is None or org.subscription_status in LIVE_SUBSCRIPTION
    )


async def _ensure_customer(
    db: AsyncSession, gateway: StripeGateway, org: Org, email: str | None
) -> str:
    if not org.stripe_customer_id:
        org.stripe_customer_id = await _gateway_call(
            gateway.create_customer(email or f"billing+{org.id}@fencepost.dev", org.id)
        )
        await db.commit()
    return org.stripe_customer_id


#: Where Checkout's "← Back" lands, per CheckoutRequest.return_to; the plan
#: travels along so the page can keep it selected (no dead end after a cancel).
CANCEL_PATHS = {
    "billing": "/billing?status=cancelled&plan={plan}",
    "onboarding": "/onboarding?status=cancelled",
}


async def start_checkout(
    request: Request,
    db: AsyncSession,
    org: Org,
    plan: str,
    email: str | None,
    actor: str,
    return_to: str = "billing",
) -> str:
    if has_live_subscription(org):
        raise HTTPException(
            status_code=409,
            detail="This org already has a subscription; change plans in Manage billing.",
        )
    gateway = gateway_for(request)
    dashboard = request.app.state.settings.dashboard_url.rstrip("/")
    customer = await _ensure_customer(db, gateway, org, email)
    url = await _gateway_call(
        gateway.create_checkout_session(
            customer,
            org.id,
            plan,
            success_url=f"{dashboard}/billing?status=success&session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=dashboard + CANCEL_PATHS[return_to].format(plan=plan),
        )
    )
    audit(
        db, org.id, actor, "billing.checkout_started", org.id,
        {"plan": plan, "return_to": return_to},
    )
    await db.commit()
    return url


async def open_portal(
    request: Request, db: AsyncSession, org: Org, plan: str | None, actor: str
) -> str:
    if not org.stripe_customer_id:
        raise HTTPException(
            status_code=409, detail="No billing account yet: choose a plan first."
        )
    if plan and not has_live_subscription(org):
        raise HTTPException(status_code=409, detail="No subscription to change: use Upgrade.")
    gateway = gateway_for(request)
    dashboard = request.app.state.settings.dashboard_url.rstrip("/")
    url = await _gateway_call(
        gateway.create_portal_session(
            org.stripe_customer_id, f"{dashboard}/billing?status=portal", plan=plan
        )
    )
    audit(db, org.id, actor, "billing.portal_opened", org.id, {"plan": plan})
    await db.commit()
    return url


async def org_invoices(request: Request, org: Org, limit: int = 12) -> list[dict[str, Any]]:
    """Invoices from the gateway; an unreachable Stripe degrades to an empty list."""
    if not org.stripe_customer_id:
        return []
    try:
        return await gateway_for(request).list_invoices(org.stripe_customer_id, limit=limit)
    except Exception:
        log.warning("listing invoices failed", exc_info=True)
        return []


def _iso(dt) -> str | None:
    return dt.isoformat() + "Z" if dt else None


# --------------------------------------------------------------------------
# Org-scoped management API
# --------------------------------------------------------------------------


@router.get("/orgs/{org_id}/billing")
async def billing_summary(
    org_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await require_org(db, actor, org_id)
    org = await db.get(Org, org_id)
    plan_id = normalize_plan(org.plan)
    plan = PLANS[plan_id]
    mtd = await org_decisions_month_to_date(db, org, utcnow())
    return {
        "plan": plan_id,
        "price_eur": plan.price_eur,
        "price_from": plan.price_from,
        "max_sites": plan.max_sites,
        "included_decisions": plan.included_decisions,
        "included_requests": plan.included_decisions,
        "features": entitlements(plan_id),
        "decisions_month_to_date": mtd,
        "overage_cents_month_to_date": overage_cost_cents(org.plan, mtd),
        "overage_cents_per_1m": OVERAGE_CENTS_PER_1M,
        "spend_cap_cents": org.spend_cap_cents,
        "trial_ends_at": org.trial_ends_at,
        "grace_until": org.grace_until,
        "stripe_customer_id": org.stripe_customer_id,
        "subscription_id": org.stripe_subscription_id,
        "subscription_status": org.subscription_status,
        "cancel_at_period_end": org.cancel_at_period_end,
        "current_period_end": org.current_period_end,
    }


@router.get("/billing/plans")
async def list_plans(request: Request, _: Actor = Depends(get_actor)):
    """The plan catalogue + feature matrix (services/plans.py), keyed by plan id."""
    cat = catalog(request.app.state.settings.trial_days)
    return {
        **{p["id"]: {**p, "included_decisions": p["included_requests"]} for p in cat["plans"]},
        "overage": f"€{OVERAGE_CENTS_PER_1M / 100:.0f} per additional 1M requests, pro-rated",
        "features": cat["features"],
        "trial_plan": cat["trial_plan"],
        "trial_days": cat["trial_days"],
        "commission_pct": cat["commission_pct"],
    }


@router.post("/orgs/{org_id}/billing/checkout")
async def create_checkout(
    org_id: str,
    body: CheckoutRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="owner")
    org = await db.get(Org, org_id)
    email = actor.user.email if actor.user else None
    url = await start_checkout(
        request, db, org, body.plan, email, actor.label, return_to=body.return_to
    )
    return {"checkout_url": url}


@router.post("/orgs/{org_id}/billing/portal")
async def create_portal(
    org_id: str,
    body: PortalRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="owner")
    org = await db.get(Org, org_id)
    return {"portal_url": await open_portal(request, db, org, body.plan, actor.label)}


@router.get("/orgs/{org_id}/billing/invoices")
async def list_org_invoices(
    org_id: str,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id)
    org = await db.get(Org, org_id)
    return {"invoices": await org_invoices(request, org)}


@router.put("/orgs/{org_id}/billing/spend-cap")
async def set_spend_cap(
    org_id: str,
    body: SpendCapRequest,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await require_org(db, actor, org_id, min_role="owner")
    org = await db.get(Org, org_id)
    org.spend_cap_cents = body.spend_cap_cents
    audit(
        db,
        org_id,
        actor.label,
        "billing.spend_cap_set",
        org_id,
        {"spend_cap_cents": body.spend_cap_cents},
    )
    await db.commit()
    return {"spend_cap_cents": org.spend_cap_cents}


# --------------------------------------------------------------------------
# Dashboard-compat API (/api/v1/billing…)
# --------------------------------------------------------------------------

OWNER_ONLY = "Only an org owner can change the plan, payment details or spend cap."


async def billing_ctx(request: Request, db: AsyncSession = Depends(get_db)) -> DashCtx:
    """dash_ctx, but still resolving the org when no site is active.

    dash_ctx only considers active sites; once a lapsed grace period suspends
    them all, the Billing screen is the one page that must keep working.
    """
    try:
        ctx = await dash_ctx(request, db)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        ctx = None
    if ctx is not None and ctx.org is not None:
        return ctx
    if request.app.state.settings.open_dashboard:
        site = await db.scalar(select(Site).order_by(Site.created_at, Site.id).limit(1))
        org = await db.get(Org, site.org_id) if site else None
        return DashCtx(site=site, org=org, actor_label="open-dashboard")
    actor = await get_actor(request, db)
    if actor.mgmt_org_id:
        org_ids = [actor.mgmt_org_id]
    else:
        org_ids = await org_mfa.usable_org_ids(db, actor.user)
    # Prefer the org whose (suspended) sites the dashboard showed, then any org.
    site = await db.scalar(
        select(Site).where(Site.org_id.in_(org_ids)).order_by(Site.created_at, Site.id).limit(1)
    )
    org = await db.get(Org, site.org_id) if site else await db.scalar(
        select(Org).where(Org.id.in_(org_ids)).order_by(Org.created_at, Org.id).limit(1)
    )
    if org is None:
        raise HTTPException(status_code=404, detail="No org for this account")
    return DashCtx(site=None, org=org, actor_label=actor.label)


async def _viewer(request: Request, db: AsyncSession, ctx: DashCtx) -> tuple[str, str | None]:
    """(role, email) of whoever looks at the Billing screen. Lab mode has no accounts."""
    if request.app.state.settings.open_dashboard:
        return "owner", None
    actor = await get_actor(request, db)
    role = await org_role(db, actor, ctx.org.id)
    return role, actor.user.email if actor.user else None


async def _require_owner(request: Request, db: AsyncSession, ctx: DashCtx) -> str | None:
    if ctx.org is None:
        raise HTTPException(status_code=404, detail="No org for this account")
    role, email = await _viewer(request, db, ctx)
    if role != "owner":
        raise HTTPException(status_code=403, detail=OWNER_ONLY)
    return email


def _plan_out(name: str) -> dict[str, Any]:
    p = plan_out(name)
    return {
        "id": name,
        "name": p["name"],
        "priceEur": p["price_eur"],
        "priceFrom": p["price_from"],
        "maxSites": p["max_sites"],
        "includedDecisions": p["included_requests"],
        "features": p["features"],
    }


def plan_view(org: Org | None, trial_days: int) -> dict[str, Any]:
    """``GET /api/v1/plan``: what the org may do, for upgrade hints on every screen.

    The same matrix the pricing page embeds (services/plans.catalog); the
    dashboard never decides a gate itself, it only renders what this says.
    """
    plan_id = normalize_plan(org.plan) if org is not None else TRIAL_PLAN
    cat = catalog(trial_days)
    return {
        "planId": plan_id,
        "plan": plan_id.capitalize(),
        "features": entitlements(plan_id),
        "featureSpecs": [
            {"key": f["key"], "minPlan": f["min_plan"], "kind": f["kind"], "label": f["label"]}
            for f in cat["features"]
        ],
        "plans": [_plan_out(name) for name in PLANS],
        "upgradeUrls": {name: upgrade_url(name) for name in PLANS if name != "free"},
        "overagePer1mCents": OVERAGE_CENTS_PER_1M,
        "commissionPct": PAY_PER_CRAWL_COMMISSION_PCT,
        "trialPlan": cat["trial_plan"],
        "trialDays": cat["trial_days"],
        "trialEndsAt": _iso(org.trial_ends_at) if org is not None else None,
    }


@dashboard_router.get("/plan")
async def dashboard_plan(request: Request, ctx: DashCtx = Depends(billing_ctx)):
    return plan_view(ctx.org, request.app.state.settings.trial_days)


@dashboard_router.get("/billing")
async def dashboard_billing(
    request: Request, ctx: DashCtx = Depends(billing_ctx), db: AsyncSession = Depends(get_db)
):
    if ctx.org is None:
        return demo.billing()
    org = ctx.org
    plan_id = normalize_plan(org.plan)
    spec = PLANS[plan_id]
    now = utcnow()
    used = await org_decisions_month_to_date(db, org, now)
    trial_days = 0
    if org.trial_ends_at and org.trial_ends_at > now:
        trial_days = math.ceil((org.trial_ends_at - now).total_seconds() / 86_400)
    role, _ = await _viewer(request, db, ctx)
    suspended = await db.scalar(
        select(Site.id).where(Site.org_id == org.id, Site.status == "suspended").limit(1)
    )
    invoices = await org_invoices(request, org)
    subscription = None
    if org.stripe_subscription_id:
        subscription = {
            "id": org.stripe_subscription_id,
            "status": org.subscription_status or "active",
            "currentPeriodEnd": _iso(org.current_period_end),
            "cancelAtPeriodEnd": bool(org.cancel_at_period_end),
        }
    return {
        "plan": plan_id.capitalize(),
        "planId": plan_id,
        # Named Usd for older clients; the value is the plan's EUR price (see currency).
        "pricePerMonthUsd": spec.price_eur,
        "priceFrom": spec.price_from,
        "currency": "EUR",
        "includedRequests": spec.included_decisions,
        "usedRequests": int(used),
        "overageCents": overage_cost_cents(org.plan, int(used)),
        "overagePer1mCents": OVERAGE_CENTS_PER_1M,
        "commissionPct": PAY_PER_CRAWL_COMMISSION_PCT,
        "features": entitlements(plan_id),
        "trialPlan": TRIAL_PLAN,
        "spendCapUsd": (org.spend_cap_cents or 25_000) // 100,
        "spendCapCents": org.spend_cap_cents,
        "trialDaysLeft": trial_days,
        "trialEndsAt": _iso(org.trial_ends_at),
        "graceUntil": _iso(org.grace_until),
        "sitesSuspended": suspended is not None,
        "subscription": subscription,
        "invoices": [
            {
                "id": inv["id"],
                "number": inv["number"],
                "date": inv["created"].date().isoformat() if inv["created"] else None,
                "amountUsd": inv["total_cents"] / 100,
                "amountCents": inv["total_cents"],
                "status": inv["status"],
                "url": inv["url"] or inv["pdf_url"],
            }
            for inv in invoices
        ],
        "portalUrl": "",
        "plans": [_plan_out(name) for name in PLANS],
        "canManage": role == "owner",
        "manageReason": None if role == "owner" else OWNER_ONLY,
        "hasBillingAccount": bool(org.stripe_customer_id),
        "testMode": isinstance(gateway_for(request), FakeStripe),
    }


@dashboard_router.post("/billing/checkout")
async def dashboard_checkout(
    body: CheckoutRequest,
    request: Request,
    ctx: DashCtx = Depends(billing_ctx),
    db: AsyncSession = Depends(get_db),
):
    email = await _require_owner(request, db, ctx)
    url = await start_checkout(
        request, db, ctx.org, body.plan, email, ctx.actor_label, return_to=body.return_to
    )
    return {"url": url}


@dashboard_router.post("/billing/portal")
async def dashboard_portal(
    body: PortalRequest,
    request: Request,
    ctx: DashCtx = Depends(billing_ctx),
    db: AsyncSession = Depends(get_db),
):
    await _require_owner(request, db, ctx)
    return {"url": await open_portal(request, db, ctx.org, body.plan, ctx.actor_label)}


@dashboard_router.put("/billing/spend-cap")
async def dashboard_spend_cap(
    body: DashSpendCapRequest,
    request: Request,
    ctx: DashCtx = Depends(billing_ctx),
    db: AsyncSession = Depends(get_db),
):
    await _require_owner(request, db, ctx)
    ctx.org.spend_cap_cents = body.spendCapCents
    audit(db, ctx.org.id, ctx.actor_label, "billing.spend_cap_set", ctx.org.id,
          {"spend_cap_cents": body.spendCapCents})
    await db.commit()
    return {"spendCapCents": ctx.org.spend_cap_cents}


# --------------------------------------------------------------------------
# Webhook
# --------------------------------------------------------------------------


@webhook_router.post("/webhooks/stripe")
async def stripe_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    payload = await request.body()
    signature = request.headers.get("stripe-signature")
    gateway = gateway_for(request)
    if isinstance(gateway, FakeStripe) and not gateway.external_webhooks:
        # Offline billing outside dev/test: no real Stripe can be calling.
        raise HTTPException(status_code=404, detail="Stripe webhooks are off (offline billing)")
    try:
        result = await process_webhook(
            db,
            gateway,
            payload,
            signature,
            request.app.state.emailer,
            request.app.state.settings,
        )
    except WebhookRejected as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook payload/signature") from exc
    return {"received": True, "result": result}
