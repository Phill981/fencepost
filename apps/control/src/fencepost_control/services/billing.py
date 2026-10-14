"""Billing: plan catalogue and the Stripe interface (FakeStripe offline, RealStripe wraps SDK)."""

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from fencepost_control.config import Settings

log = logging.getLogger("fencepost.billing")


@dataclass(frozen=True)
class PlanSpec:
    name: str
    price_eur: int  # monthly, in euros
    max_sites: int | None  # None = unlimited
    included_decisions: int  # per month


PLANS: dict[str, PlanSpec] = {
    "free": PlanSpec("free", 0, 1, 500_000),
    "starter": PlanSpec("starter", 19, 3, 5_000_000),
    "growth": PlanSpec("growth", 79, 10, 30_000_000),
    "scale": PlanSpec("scale", 249, None, 150_000_000),
}

OVERAGE_CENTS_PER_100K = 100  # €1 per 100k decisions


def overage_cost_cents(plan: str, decisions: int) -> int:
    spec = PLANS[plan]
    over = max(0, decisions - spec.included_decisions)
    if over == 0:
        return 0
    blocks = -(-over // 100_000)  # ceil
    return blocks * OVERAGE_CENTS_PER_100K


class StripeGateway(Protocol):
    """Every Stripe call goes through this interface."""

    async def create_customer(self, email: str, org_id: str) -> str: ...

    async def create_checkout_session(
        self, customer_id: str, org_id: str, plan: str, success_url: str, cancel_url: str
    ) -> str: ...

    async def cancel_subscription(self, subscription_id: str) -> None: ...

    async def report_usage(self, customer_id: str, decisions: int, period: str) -> None: ...

    def verify_webhook(self, payload: bytes, signature: str | None) -> dict[str, Any]: ...


@dataclass
class FakeStripe:
    """In-memory Stripe used when STRIPE_SECRET_KEY is unset (tests and offline dev)."""

    customers: list[dict[str, Any]] = field(default_factory=list)
    checkouts: list[dict[str, Any]] = field(default_factory=list)
    cancelled: list[str] = field(default_factory=list)
    usage_reports: list[dict[str, Any]] = field(default_factory=list)
    _seq: int = 0

    def _next(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_fake_{self._seq}"

    async def create_customer(self, email: str, org_id: str) -> str:
        cid = self._next("cus")
        self.customers.append({"id": cid, "email": email, "org_id": org_id})
        return cid

    async def create_checkout_session(
        self, customer_id: str, org_id: str, plan: str, success_url: str, cancel_url: str
    ) -> str:
        sid = self._next("cs")
        self.checkouts.append(
            {"id": sid, "customer": customer_id, "org_id": org_id, "plan": plan}
        )
        return f"https://checkout.stripe.local/{sid}"

    async def cancel_subscription(self, subscription_id: str) -> None:
        self.cancelled.append(subscription_id)

    async def report_usage(self, customer_id: str, decisions: int, period: str) -> None:
        self.usage_reports.append(
            {"customer": customer_id, "decisions": decisions, "period": period}
        )

    def verify_webhook(self, payload: bytes, signature: str | None) -> dict[str, Any]:
        import json

        return json.loads(payload)  # no signature verification in fake mode


class RealStripe:
    """Thin wrapper over stripe-python. Only constructed when STRIPE_SECRET_KEY is set."""

    def __init__(self, secret_key: str, webhook_secret: str | None) -> None:
        import stripe

        self._stripe = stripe
        self._stripe.api_key = secret_key
        self._webhook_secret = webhook_secret
        # Price ids are looked up by metadata/lookup_key in a real deployment;
        # kept as lookup keys here.
        self.price_lookup = {p: f"fencepost_{p}_monthly" for p in ("starter", "growth", "scale")}

    async def create_customer(self, email: str, org_id: str) -> str:
        cust = self._stripe.Customer.create(email=email, metadata={"org_id": org_id})
        return cust["id"]

    async def create_checkout_session(
        self, customer_id: str, org_id: str, plan: str, success_url: str, cancel_url: str
    ) -> str:
        prices = self._stripe.Price.list(lookup_keys=[self.price_lookup[plan]], limit=1)
        session = self._stripe.checkout.Session.create(
            mode="subscription",
            customer=customer_id,
            line_items=[{"price": prices["data"][0]["id"], "quantity": 1}],
            success_url=success_url,
            cancel_url=cancel_url,
            metadata={"org_id": org_id, "plan": plan},
        )
        return session["url"]

    async def cancel_subscription(self, subscription_id: str) -> None:
        self._stripe.Subscription.cancel(subscription_id)

    async def report_usage(self, customer_id: str, decisions: int, period: str) -> None:
        self._stripe.billing.MeterEvent.create(
            event_name="fencepost_decisions",
            payload={"stripe_customer_id": customer_id, "value": str(decisions)},
        )

    def verify_webhook(self, payload: bytes, signature: str | None) -> dict[str, Any]:
        if self._webhook_secret:
            event = self._stripe.Webhook.construct_event(
                payload, signature or "", self._webhook_secret
            )
            return dict(event)
        import json

        return json.loads(payload)


def make_stripe(settings: Settings) -> StripeGateway:
    if settings.stripe_secret_key:
        return RealStripe(settings.stripe_secret_key, settings.stripe_webhook_secret)
    log.info("STRIPE_SECRET_KEY unset — using FakeStripe (offline mode)")
    return FakeStripe()
