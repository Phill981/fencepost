"""Billing endpoints + Stripe webhook."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db, require_org
from fencepost_control.db import utcnow
from fencepost_control.models import Org
from fencepost_control.schemas import CheckoutRequest, SpendCapRequest
from fencepost_control.services.billing import PLANS, overage_cost_cents
from fencepost_control.services.jobs import apply_stripe_event
from fencepost_control.services.security import audit
from fencepost_control.services.usage import org_decisions_month_to_date

router = APIRouter(tags=["billing"])
webhook_router = APIRouter(tags=["billing"])


@router.get("/orgs/{org_id}/billing")
async def billing_summary(
    org_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await require_org(db, actor, org_id)
    org = await db.get(Org, org_id)
    plan = PLANS[org.plan]
    mtd = await org_decisions_month_to_date(db, org, utcnow())
    return {
        "plan": org.plan,
        "price_eur": plan.price_eur,
        "max_sites": plan.max_sites,
        "included_decisions": plan.included_decisions,
        "decisions_month_to_date": mtd,
        "overage_cents_month_to_date": overage_cost_cents(org.plan, mtd),
        "spend_cap_cents": org.spend_cap_cents,
        "trial_ends_at": org.trial_ends_at,
        "grace_until": org.grace_until,
        "stripe_customer_id": org.stripe_customer_id,
    }


@router.get("/billing/plans")
async def list_plans(_: Actor = Depends(get_actor)):
    return {
        name: {
            "price_eur": p.price_eur,
            "max_sites": p.max_sites,
            "included_decisions": p.included_decisions,
            "overage": "€1 per 100k decisions",
        }
        for name, p in PLANS.items()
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
    stripe = request.app.state.stripe
    settings = request.app.state.settings
    if not org.stripe_customer_id:
        email = actor.user.email if actor.user else f"billing+{org_id}@fencepost.dev"
        org.stripe_customer_id = await stripe.create_customer(email, org_id)
        await db.commit()
    url = await stripe.create_checkout_session(
        org.stripe_customer_id,
        org_id,
        body.plan,
        success_url=f"{settings.dashboard_url}/billing?status=success",
        cancel_url=f"{settings.dashboard_url}/billing?status=cancelled",
    )
    return {"checkout_url": url}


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


@webhook_router.post("/webhooks/stripe")
async def stripe_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    stripe = request.app.state.stripe
    payload = await request.body()
    signature = request.headers.get("stripe-signature")
    try:
        event = stripe.verify_webhook(payload, signature)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook payload/signature") from exc
    result = await apply_stripe_event(
        db, event, request.app.state.emailer, request.app.state.settings
    )
    await db.commit()
    return {"received": True, "result": result}
