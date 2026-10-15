"""Reading Stripe-shaped objects (subscriptions, invoices) the same way for both gateways.

Stripe moved fields between API versions (``current_period_end`` from the
subscription to its items, ``invoice.subscription`` to
``invoice.parent.subscription_details``, ``total_tax_amounts`` to
``total_taxes``); the readers here accept both shapes so the webhook and the
billing API do not care which API version an account is pinned to.
"""

from datetime import UTC, datetime
from typing import Any

from fencepost_control.services.plans import PLANS, plan_for_lookup_key


def to_ts(dt: datetime) -> int:
    """Naive-UTC datetime -> unix seconds (Stripe timestamps)."""
    return int(dt.replace(tzinfo=UTC).timestamp())


def from_ts(ts: int | float | None) -> datetime | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(int(ts), UTC).replace(tzinfo=None)


def _items(sub: dict[str, Any]) -> list[dict[str, Any]]:
    return list(((sub.get("items") or {}).get("data")) or [])


def plan_from_subscription(sub: dict[str, Any]) -> str | None:
    """The paid plan of a subscription: the price lookup key wins over metadata.

    Metadata is written once at checkout and goes stale after a plan change in
    the Customer Portal; the price on the item is always current.
    """
    for item in _items(sub):
        plan = plan_for_lookup_key((item.get("price") or {}).get("lookup_key"))
        if plan:
            return plan
    plan = (sub.get("metadata") or {}).get("plan")
    return plan if plan in PLANS and plan != "free" else None


def plan_item(sub: dict[str, Any]) -> dict[str, Any] | None:
    """The licensed (flat monthly) item of a subscription."""
    for item in _items(sub):
        if plan_for_lookup_key((item.get("price") or {}).get("lookup_key")):
            return item
    items = _items(sub)
    return items[0] if items else None


def period_of(sub: dict[str, Any]) -> tuple[datetime | None, datetime | None]:
    item = plan_item(sub) or {}
    start = sub.get("current_period_start", item.get("current_period_start"))
    end = sub.get("current_period_end", item.get("current_period_end"))
    return from_ts(start), from_ts(end)


def subscription_summary(sub: dict[str, Any]) -> dict[str, Any]:
    start, end = period_of(sub)
    item = plan_item(sub) or {}
    price = item.get("price") or {}
    return {
        "id": sub.get("id"),
        "plan": plan_from_subscription(sub),
        "status": sub.get("status"),
        "cancel_at_period_end": bool(sub.get("cancel_at_period_end")),
        "current_period_start": start,
        "current_period_end": end,
        "unit_amount_cents": price.get("unit_amount"),
        "currency": price.get("currency") or "eur",
    }


def invoice_subscription(inv: dict[str, Any]) -> str | None:
    if inv.get("subscription"):
        sub = inv["subscription"]
        return sub if isinstance(sub, str) else sub.get("id")
    details = ((inv.get("parent") or {}).get("subscription_details")) or {}
    sub = details.get("subscription")
    return sub if isinstance(sub, str) or sub is None else sub.get("id")


def invoice_tax_cents(inv: dict[str, Any]) -> int:
    if inv.get("tax") is not None:
        return int(inv["tax"])
    rows = inv.get("total_taxes") or inv.get("total_tax_amounts") or []
    return sum(int(r.get("amount") or 0) for r in rows)


def invoice_summary(inv: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": inv.get("id"),
        "number": inv.get("number"),
        "created": from_ts(inv.get("created")),
        "status": inv.get("status"),
        "currency": inv.get("currency") or "eur",
        "subtotal_cents": int(inv.get("subtotal") or 0),
        "tax_cents": invoice_tax_cents(inv),
        "total_cents": int(inv.get("total") or 0),
        "amount_due_cents": int(inv.get("amount_due") or 0),
        "amount_paid_cents": int(inv.get("amount_paid") or 0),
        "billing_reason": inv.get("billing_reason"),
        "url": inv.get("hosted_invoice_url"),
        "pdf_url": inv.get("invoice_pdf"),
        "livemode": bool(inv.get("livemode")),
    }
