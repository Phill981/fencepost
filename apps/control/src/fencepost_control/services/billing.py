"""Billing: the Stripe interface (FakeStripe offline, RealStripe wraps stripe-python).

Everything the product does with Stripe goes through :class:`StripeGateway`;
both implementations provide every method, so going live is only a matter of
setting FENCEPOST_STRIPE_SECRET_KEY / FENCEPOST_STRIPE_WEBHOOK_SECRET and
creating the prices (apps/control/README.md, "Going live with Stripe").
Normalised return shapes come from services/stripe_objects.py.
"""

import json
import logging
from typing import Any, Protocol

from fencepost_control.config import DEV_ENVIRONMENTS, Settings
from fencepost_control.db import utcnow
from fencepost_control.services.fake_stripe import FakeStripe
from fencepost_control.services.plans import (
    METERED_LOOKUP_KEY,
    OVERAGE_CENTS_PER_1M,
    PAID_PLANS,
    PLANS,
    PlanSpec,
    lookup_key,
    overage_cost_cents,
    plan_rank,
    plan_spec,
)
from fencepost_control.services.stripe_objects import (
    from_ts,
    invoice_summary,
    plan_from_subscription,
    plan_item,
    subscription_summary,
    to_ts,
)

log = logging.getLogger("fencepost.billing")

__all__ = [
    "OVERAGE_CENTS_PER_1M",
    "PAID_PLANS",
    "PLANS",
    "FakeStripe",
    "PlanSpec",
    "RealStripe",
    "StripeGateway",
    "make_stripe",
    "overage_cost_cents",
]


class StripeGateway(Protocol):
    """Every Stripe call goes through this interface."""

    async def create_customer(self, email: str, org_id: str) -> str: ...

    async def create_checkout_session(
        self, customer_id: str, org_id: str, plan: str, success_url: str, cancel_url: str
    ) -> str: ...

    async def create_portal_session(
        self, customer_id: str, return_url: str, plan: str | None = None
    ) -> str:
        """Customer Portal URL; with ``plan`` it opens straight on confirming that plan."""
        ...

    async def get_subscription(self, subscription_id: str) -> dict[str, Any] | None: ...

    async def preview_plan_change(self, subscription_id: str, plan: str) -> dict[str, Any]: ...

    async def update_subscription(self, subscription_id: str, plan: str) -> dict[str, Any]: ...

    async def set_cancel_at_period_end(
        self, subscription_id: str, cancel: bool
    ) -> dict[str, Any]: ...

    async def cancel_subscription(self, subscription_id: str) -> None: ...

    async def list_invoices(self, customer_id: str, limit: int = 12) -> list[dict[str, Any]]: ...

    async def report_usage(self, customer_id: str, decisions: int, period: str) -> None: ...

    def verify_webhook(self, payload: bytes, signature: str | None) -> dict[str, Any]: ...


class RealStripe:
    """Thin wrapper over stripe-python. Only constructed when STRIPE_SECRET_KEY is set.

    stripe-python is synchronous; calls are short and few (checkout, portal,
    the Billing screen's invoice list), so they run inline.
    """

    def __init__(
        self,
        secret_key: str,
        webhook_secret: str | None,
        *,
        allow_unsigned: bool = False,
        automatic_tax: bool = False,
        stripe_module: Any = None,
    ) -> None:
        if stripe_module is None:
            import stripe as stripe_module

        self._stripe = stripe_module
        self._stripe.api_key = secret_key
        self._webhook_secret = webhook_secret
        self._allow_unsigned = allow_unsigned
        self._automatic_tax = automatic_tax
        self.price_lookup = {p: lookup_key(p) for p in PAID_PLANS}
        self._price_ids: dict[str, str | None] = {}

    def _price_id(self, key: str, required: bool = True) -> str | None:
        if key not in self._price_ids:
            prices = self._stripe.Price.list(lookup_keys=[key], active=True, limit=1)
            data = prices["data"]
            self._price_ids[key] = data[0]["id"] if data else None
        if required and not self._price_ids[key]:
            del self._price_ids[key]
            raise RuntimeError(f"no active Stripe price with lookup_key {key!r}")
        return self._price_ids.get(key)

    async def create_customer(self, email: str, org_id: str) -> str:
        cust = self._stripe.Customer.create(email=email, metadata={"org_id": org_id})
        return cust["id"]

    async def create_checkout_session(
        self, customer_id: str, org_id: str, plan: str, success_url: str, cancel_url: str
    ) -> str:
        line_items: list[dict[str, Any]] = [
            {"price": self._price_id(self.price_lookup[plan]), "quantity": 1}
        ]
        metered = self._price_id(METERED_LOOKUP_KEY, required=False)
        if metered:
            line_items.append({"price": metered})
        params: dict[str, Any] = {
            "mode": "subscription",
            "customer": customer_id,
            "line_items": line_items,
            "success_url": success_url,
            "cancel_url": cancel_url,
            "metadata": {"org_id": org_id, "plan": plan},
            "subscription_data": {"metadata": {"org_id": org_id, "plan": plan}},
            "billing_address_collection": "required",
            "tax_id_collection": {"enabled": True},
            "customer_update": {"address": "auto", "name": "auto"},
        }
        if self._automatic_tax:
            params["automatic_tax"] = {"enabled": True}
        session = self._stripe.checkout.Session.create(**params)
        return session["url"]

    async def create_portal_session(
        self, customer_id: str, return_url: str, plan: str | None = None
    ) -> str:
        params: dict[str, Any] = {"customer": customer_id, "return_url": return_url}
        if plan:
            subs = self._stripe.Subscription.list(customer=customer_id, status="active", limit=1)
            if subs["data"]:
                sub = subs["data"][0].to_dict()
                item = plan_item(sub)
                params["flow_data"] = {
                    "type": "subscription_update_confirm",
                    "subscription_update_confirm": {
                        "subscription": sub["id"],
                        "items": [{"id": item["id"], "price": self._price_id(lookup_key(plan)),
                                   "quantity": 1}],
                    },
                    "after_completion": {
                        "type": "redirect",
                        "redirect": {"return_url": return_url},
                    },
                }
        session = self._stripe.billing_portal.Session.create(**params)
        return session["url"]

    def _subscription(self, subscription_id: str) -> dict[str, Any]:
        return self._stripe.Subscription.retrieve(subscription_id).to_dict()

    async def get_subscription(self, subscription_id: str) -> dict[str, Any] | None:
        try:
            return subscription_summary(self._subscription(subscription_id))
        except self._stripe.InvalidRequestError:
            return None

    async def preview_plan_change(self, subscription_id: str, plan: str) -> dict[str, Any]:
        sub = self._subscription(subscription_id)
        old = plan_from_subscription(sub) or plan
        item = plan_item(sub)
        upgrade = plan_rank(plan) > plan_rank(old)
        preview = self._stripe.Invoice.create_preview(
            customer=sub["customer"],
            subscription=subscription_id,
            subscription_details={
                "items": [{"id": item["id"], "price": self._price_id(lookup_key(plan))}],
                "proration_behavior": "always_invoice" if upgrade else "create_prorations",
                "proration_date": to_ts(utcnow()),
            },
        ).to_dict()
        lines = (preview.get("lines") or {}).get("data") or []

        def is_proration(line: dict[str, Any]) -> bool:
            details = ((line.get("parent") or {}).get("subscription_item_details")) or {}
            return bool(line.get("proration") or details.get("proration"))

        prorations = [ln for ln in lines if is_proration(ln)]
        credit = -sum(ln["amount"] for ln in prorations if ln["amount"] < 0)
        charge = sum(ln["amount"] for ln in prorations if ln["amount"] > 0)
        due = int(preview.get("amount_due") or 0)
        tax = invoice_summary(preview)["tax_cents"]
        return {
            "plan": plan,
            "current_plan": old,
            "direction": "upgrade" if upgrade else (
                "downgrade" if plan_rank(plan) < plan_rank(old) else "none"),
            "credit_cents": credit,
            "charge_cents": charge,
            "net_cents": charge - credit,
            "tax_rate_pct": None,
            "tax_label": "VAT (Stripe Tax)" if tax else "No VAT",
            "amount_due_now_cents": due if upgrade else 0,
            "credit_to_balance_cents": max(credit - charge, 0),
            "next_invoice_cents": plan_spec(plan).price_eur * 100,
            "next_invoice_at": from_ts(preview.get("period_end")),
            "currency": preview.get("currency") or "eur",
            "estimate": True,
        }

    async def update_subscription(self, subscription_id: str, plan: str) -> dict[str, Any]:
        sub = self._subscription(subscription_id)
        old = plan_from_subscription(sub) or plan
        item = plan_item(sub)
        updated = self._stripe.Subscription.modify(
            subscription_id,
            items=[{"id": item["id"], "price": self._price_id(lookup_key(plan))}],
            proration_behavior=(
                "always_invoice" if plan_rank(plan) > plan_rank(old) else "create_prorations"
            ),
            metadata={**(sub.get("metadata") or {}), "plan": plan},
        )
        return subscription_summary(updated.to_dict())

    async def set_cancel_at_period_end(self, subscription_id: str, cancel: bool) -> dict[str, Any]:
        updated = self._stripe.Subscription.modify(subscription_id, cancel_at_period_end=cancel)
        return subscription_summary(updated.to_dict())

    async def cancel_subscription(self, subscription_id: str) -> None:
        self._stripe.Subscription.cancel(subscription_id)

    async def list_invoices(self, customer_id: str, limit: int = 12) -> list[dict[str, Any]]:
        page = self._stripe.Invoice.list(customer=customer_id, limit=limit)
        return [invoice_summary(inv.to_dict()) for inv in page["data"]]

    async def report_usage(self, customer_id: str, decisions: int, period: str) -> None:
        self._stripe.billing.MeterEvent.create(
            event_name="fencepost_decisions",
            payload={"stripe_customer_id": customer_id, "value": str(decisions)},
            identifier=f"{customer_id}:{period}",
        )

    def verify_webhook(self, payload: bytes, signature: str | None) -> dict[str, Any]:
        if self._webhook_secret:
            # Raises on a bad/missing signature; the verified bytes are then
            # parsed as plain JSON (nested StripeObjects are not dicts).
            self._stripe.Webhook.construct_event(payload, signature or "", self._webhook_secret)
        elif not self._allow_unsigned:
            raise ValueError("FENCEPOST_STRIPE_WEBHOOK_SECRET is not set")
        return json.loads(payload)


def billing_mode(settings: Settings) -> str:
    """How billing runs in this deployment, for the startup log; raises when unsafe.

    Outside dev/test: live Stripe needs the key AND the webhook secret, and
    FakeStripe (no key) needs an explicit FENCEPOST_BILLING_OFFLINE=1, under
    which nobody can buy a plan and POST /webhooks/stripe refuses every event.
    """
    dev = settings.environment in DEV_ENVIRONMENTS
    if settings.stripe_secret_key:
        if settings.billing_offline:
            raise RuntimeError(
                "FENCEPOST_BILLING_OFFLINE=1 and FENCEPOST_STRIPE_SECRET_KEY are both set; "
                "pick one"
            )
        if not settings.stripe_webhook_secret:
            if not dev:
                raise RuntimeError(
                    "FENCEPOST_STRIPE_SECRET_KEY is set but FENCEPOST_STRIPE_WEBHOOK_SECRET is "
                    "empty: set the endpoint's signing secret (whsec_…) from the Stripe dashboard"
                )
            return "live Stripe, webhook signatures NOT checked (dev/test without a secret)"
        return "live Stripe (webhooks need a valid Stripe signature)"
    if dev:
        return (
            "FakeStripe (offline, dev/test): test-card Checkout and portal pages, "
            "webhooks signed with this deployment's derived fake secret"
        )
    if not settings.billing_offline:
        raise RuntimeError(
            f"no billing configured in environment {settings.environment!r}: set "
            "FENCEPOST_STRIPE_SECRET_KEY + FENCEPOST_STRIPE_WEBHOOK_SECRET, or "
            "FENCEPOST_BILLING_OFFLINE=1 to run without payments"
        )
    return (
        "OFFLINE (FENCEPOST_BILLING_OFFLINE=1): no payments, plans change only in the "
        "admin panel, POST /webhooks/stripe refuses every event"
    )


def make_stripe(settings: Settings) -> StripeGateway:
    if settings.stripe_secret_key:
        return RealStripe(
            settings.stripe_secret_key,
            settings.stripe_webhook_secret,
            allow_unsigned=settings.environment in DEV_ENVIRONMENTS,
            automatic_tax=settings.stripe_automatic_tax,
        )
    return FakeStripe()
