"""FakeStripe: the offline Stripe gateway, used while FENCEPOST_STRIPE_SECRET_KEY is unset.

It behaves like a Stripe account in test mode, end to end:

- ``create_checkout_session`` / ``create_portal_session`` return URLs of fake
  hosted pages (Checkout, Customer Portal) served by the dashboard SPA under
  ``/fake-stripe/…`` and driven by ``api/fake_stripe.py``;
- Stripe's documented test cards decide every payment outcome (TEST_CARDS);
- every state change is delivered as a Stripe-shaped, Stripe-signed webhook
  event through the same ``verify_webhook`` + ``apply_stripe_event`` path the
  real ``POST /webhooks/stripe`` uses.

Objects persist in ``fake_stripe_objects`` once :meth:`FakeStripe.bind` gave it
the app's sessionmaker (so a restart keeps sessions, subscriptions, invoices);
an unbound instance keeps them in memory (unit tests). The hosted pages and
``POST /webhooks/stripe`` for its events are only served in dev/test
environments: without that guard a production deployment without Stripe keys
would hand out paid plans for a test card or a forged event. Outside dev/test
FakeStripe runs only with an explicit ``FENCEPOST_BILLING_OFFLINE=1``.
"""

import contextlib
import copy
import hashlib
import hmac
import html
import json
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fencepost_control.db import utcnow
from fencepost_control.models import FakeStripeObject
from fencepost_control.services.plans import (
    EU_COUNTRIES,
    OVERAGE_CENTS_PER_1M,
    PAID_PLANS,
    PLANS,
    add_month,
    lookup_key,
    overage_cost_cents,
    plan_rank,
    proration,
    tax_cents,
    tax_treatment,
    vat_id_valid,
)
from fencepost_control.services.stripe_objects import (
    from_ts,
    invoice_summary,
    period_of,
    plan_from_subscription,
    plan_item,
    subscription_summary,
    to_ts,
)

FAKE_API_VERSION = "2026-09-30.fake"
CHECKOUT_TTL = timedelta(hours=24)
PORTAL_TTL = timedelta(hours=1)
SIGNATURE_TOLERANCE_S = 300

#: Stripe's documented test card numbers (https://docs.stripe.com/testing) and
#: what each one does. Any other number is refused the way Stripe test mode
#: refuses a real card.
TEST_CARDS: dict[str, tuple[str, str]] = {
    "4242424242424242": ("visa", "succeeds"),
    "5555555555554444": ("mastercard", "succeeds"),
    "4000002500003155": ("visa", "authenticate"),  # 3-D Secure on setup, not on renewals
    "4000000000000002": ("visa", "decline"),
    "4000000000009995": ("visa", "insufficient_funds"),
    "4000000000000341": ("visa", "charge_fails"),  # attaches fine, every charge fails
}

NON_TEST_CARD = (
    "Your card was declined. Your request was in test mode, but used a non test card. "
    "For a list of valid test cards, visit: https://docs.stripe.com/testing."
)


class FakeStripeError(Exception):
    """An API error as Stripe would return it (``error.type/code/message``)."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "resource_missing",
        type_: str = "invalid_request_error",
        status: int = 400,
        decline_code: str | None = None,
        param: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.type = type_
        self.status = status
        self.decline_code = decline_code
        self.param = param

    def to_dict(self) -> dict[str, Any]:
        err: dict[str, Any] = {"type": self.type, "code": self.code, "message": self.message}
        if self.decline_code:
            err["decline_code"] = self.decline_code
        if self.param:
            err["param"] = self.param
        return {"error": err}


def card_error(message: str, code: str, decline_code: str | None = None, param=None):
    return FakeStripeError(
        message, code=code, type_="card_error", status=402, decline_code=decline_code, param=param
    )


def luhn_valid(number: str) -> bool:
    digits = [int(c) for c in number]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return len(digits) >= 12 and total % 10 == 0


@dataclass(frozen=True)
class CardInput:
    number: str
    exp_month: int
    exp_year: int
    cvc: str


def parse_card(form: dict[str, Any], now: datetime) -> tuple[CardInput, str, str]:
    """Validate card fields like Stripe Elements + the API. Returns (card, brand, behaviour)."""
    number = "".join(ch for ch in str(form.get("number") or "") if ch.isdigit())
    if not number:
        raise card_error("Your card number is incomplete.", "incomplete_number", param="number")
    try:
        month = int(form.get("exp_month") or 0)
        year = int(form.get("exp_year") or 0)
    except (TypeError, ValueError):
        month, year = 0, 0
    if year and year < 100:
        year += 2000
    if not 1 <= month <= 12 or not year:
        raise card_error("Your card's expiration date is incomplete.", "invalid_expiry_month",
                         param="exp_month")
    if (year, month) < (now.year, now.month):
        raise card_error("Your card's expiration date is in the past.", "invalid_expiry_year",
                         param="exp_year")
    cvc = str(form.get("cvc") or "").strip()
    if not (cvc.isdigit() and len(cvc) in (3, 4)):
        raise card_error("Your card's security code is incomplete.", "incomplete_cvc", param="cvc")
    if number not in TEST_CARDS:
        if not luhn_valid(number):
            raise card_error("Your card number is incorrect.", "incorrect_number", param="number")
        raise card_error(NON_TEST_CARD, "card_declined", "test_mode_live_card")
    brand, behaviour = TEST_CARDS[number]
    return CardInput(number, month, year, cvc), brand, behaviour


def refuse_attach(behaviour: str) -> None:
    """Cards Stripe declines while being set up (Checkout's first payment, portal update)."""
    if behaviour == "decline":
        raise card_error("Your card was declined.", "card_declined", "generic_decline")
    if behaviour == "insufficient_funds":
        raise card_error(
            "Your card has insufficient funds.", "card_declined", "insufficient_funds"
        )


def webhook_secret_for(secret_key: str) -> str:
    """The deployment's FakeStripe signing secret, derived from FENCEPOST_SECRET_KEY.

    Never a published constant: an event signed with it must come from this
    deployment's own FakeStripe.
    """
    key = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=b"fencepost.fake-stripe", info=b"webhook"
    ).derive(secret_key.encode())
    return "whsec_fake_" + key.hex()


def sign_payload(payload: bytes, secret: str, ts: int | None = None) -> str:
    """A ``Stripe-Signature`` header value (scheme v1: HMAC-SHA256 over ``t.payload``)."""
    ts = int(time.time()) if ts is None else ts
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def verify_signature(
    payload: bytes, header: str, secret: str, now: int | None = None
) -> None:
    parts: dict[str, list[str]] = {}
    for item in header.split(","):
        key, _, value = item.strip().partition("=")
        parts.setdefault(key, []).append(value)
    try:
        ts = int(parts["t"][0])
    except (KeyError, ValueError) as exc:
        raise ValueError("malformed Stripe-Signature header") from exc
    now = int(time.time()) if now is None else now
    if abs(now - ts) > SIGNATURE_TOLERANCE_S:
        raise ValueError("timestamp outside the tolerance zone")
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in parts.get("v1", [])):
        raise ValueError("no signature matches the expected signature")


def _new_id(prefix: str) -> str:
    return f"{prefix}_fake_{secrets.token_hex(12)}"


def price_object(plan: str) -> dict[str, Any]:
    return {
        "id": f"price_fake_{plan}",
        "object": "price",
        "lookup_key": lookup_key(plan),
        "nickname": plan.title(),
        "product": f"prod_fake_{plan}",
        "unit_amount": PLANS[plan].price_eur * 100,
        "currency": "eur",
        "recurring": {"interval": "month", "usage_type": "licensed"},
        "livemode": False,
    }


def fmt_eur(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}€{abs(cents) / 100:,.2f}"


# --------------------------------------------------------------------------
# Storage: one transaction per gateway operation
# --------------------------------------------------------------------------


class _Tx(Protocol):
    async def get(self, oid: str) -> dict[str, Any] | None: ...

    async def put(self, obj: dict[str, Any]) -> None: ...

    async def list(self, obj_type: str, customer: str | None) -> list[dict[str, Any]]: ...


def _customer_of(obj: dict[str, Any]) -> str | None:
    if obj.get("object") == "customer":
        return obj["id"]
    cust = obj.get("customer")
    return cust if isinstance(cust, str) else None


class _MemoryTx:
    def __init__(self, rows: dict[str, dict[str, Any]]) -> None:
        self.rows = rows

    async def get(self, oid):
        row = self.rows.get(oid)
        return copy.deepcopy(row) if row else None

    async def put(self, obj):
        self.rows[obj["id"]] = copy.deepcopy(obj)

    async def list(self, obj_type, customer):
        return [
            copy.deepcopy(r)
            for r in self.rows.values()
            if r.get("object") == obj_type and (customer is None or _customer_of(r) == customer)
        ]


class _DbTx:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, oid):
        row = await self.session.get(FakeStripeObject, oid)
        return copy.deepcopy(row.data) if row else None

    async def put(self, obj):
        row = await self.session.get(FakeStripeObject, obj["id"])
        if row is not None:
            row.data = copy.deepcopy(obj)
            return
        self.session.add(
            FakeStripeObject(
                id=obj["id"], object=obj["object"], customer=_customer_of(obj),
                data=copy.deepcopy(obj),
            )
        )

    async def list(self, obj_type, customer):
        stmt = select(FakeStripeObject).where(FakeStripeObject.object == obj_type)
        if customer is not None:
            stmt = stmt.where(FakeStripeObject.customer == customer)
        return [copy.deepcopy(r.data) for r in (await self.session.scalars(stmt)).all()]


Deliver = Callable[[bytes, str], Awaitable[str]]


class FakeStripe:
    """The offline gateway. Implements StripeGateway plus the hosted-page operations."""

    def __init__(self) -> None:
        # Call records, kept for tests and debugging (also persisted where it matters).
        self.customers: list[dict[str, Any]] = []
        self.checkouts: list[dict[str, Any]] = []
        self.cancelled: list[str] = []
        self.usage_reports: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.deliveries: list[str] = []
        self.clock: Callable[[], datetime] = utcnow
        self.dashboard_url = "http://localhost:5173"
        self.base_url = "http://localhost:8000"
        self.hosted_pages = True
        self.accept_unsigned = True
        # POST /webhooks/stripe accepts this gateway's events only in dev/test;
        # elsewhere FakeStripe delivers in-process and the route refuses all.
        self.external_webhooks = True
        # Unbound (unit tests): a random secret; bind() sets the derived one.
        self.webhook_secret = "whsec_fake_" + secrets.token_hex(32)
        self._sessionmaker: async_sessionmaker[AsyncSession] | None = None
        self._deliver: Deliver | None = None
        self._rows: dict[str, dict[str, Any]] = {}
        self.bound = False

    def bind(
        self,
        *,
        sessionmaker: async_sessionmaker[AsyncSession] | None,
        deliver: Deliver | None,
        dashboard_url: str,
        base_url: str,
        hosted_pages: bool,
        accept_unsigned: bool,
        external_webhooks: bool,
        webhook_secret: str,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._deliver = deliver
        self.dashboard_url = dashboard_url.rstrip("/")
        self.base_url = base_url.rstrip("/")
        self.hosted_pages = hosted_pages
        self.accept_unsigned = accept_unsigned
        self.external_webhooks = external_webhooks
        self.webhook_secret = webhook_secret
        self.bound = True

    # -- plumbing ----------------------------------------------------------

    @contextlib.asynccontextmanager
    async def _tx(self) -> AsyncIterator[_Tx]:
        if self._sessionmaker is None:
            yield _MemoryTx(self._rows)
            return
        async with self._sessionmaker() as session:
            tx = _DbTx(session)
            yield tx
            await session.commit()

    def _now(self) -> datetime:
        return self.clock().replace(microsecond=0)

    def _event(
        self, etype: str, obj: dict[str, Any], previous: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        data: dict[str, Any] = {"object": copy.deepcopy(obj)}
        if previous:
            data["previous_attributes"] = previous
        return {
            "id": _new_id("evt"),
            "object": "event",
            "api_version": FAKE_API_VERSION,
            "created": to_ts(self._now()),
            "livemode": False,
            "pending_webhooks": 1,
            "request": {"id": None, "idempotency_key": None},
            "type": etype,
            "data": data,
        }

    async def _commit_events(self, tx: _Tx, events: list[dict[str, Any]]) -> None:
        for ev in events:
            await tx.put(ev)

    async def _deliver_all(self, events: list[dict[str, Any]]) -> list[str]:
        """Send events like Stripe does: after the state change, signed, one by one."""
        results = []
        for ev in events:
            self.events.append(ev)
            if self._deliver is None:
                continue
            payload = json.dumps(ev, separators=(",", ":"), sort_keys=True).encode()
            result = await self._deliver(payload, sign_payload(payload, self.webhook_secret))
            self.deliveries.append(result)
            results.append(result)
        return results

    async def _require(self, tx: _Tx, oid: str, obj_type: str) -> dict[str, Any]:
        obj = await tx.get(oid)
        if obj is None or obj.get("object") != obj_type:
            raise FakeStripeError(
                f"No such {obj_type}: '{oid}'", code="resource_missing", status=404
            )
        return obj

    # -- StripeGateway -----------------------------------------------------

    async def create_customer(self, email: str, org_id: str) -> str:
        cid = _new_id("cus")
        obj = {
            "id": cid, "object": "customer", "email": email, "name": None,
            "metadata": {"org_id": org_id}, "address": None, "tax_ids": [],
            "tax_exempt": "none", "balance": 0, "invoice_prefix": cid[-6:].upper(),
            "invoice_settings": {"default_payment_method": None},
            "created": to_ts(self._now()), "livemode": False,
        }
        async with self._tx() as tx:
            await tx.put(obj)
        self.customers.append({"id": cid, "email": email, "org_id": org_id})
        return cid

    async def create_checkout_session(
        self, customer_id: str, org_id: str, plan: str, success_url: str, cancel_url: str
    ) -> str:
        now = self._now()
        sid = _new_id("cs")
        url = f"{self.dashboard_url}/fake-stripe/checkout/{sid}"
        async with self._tx() as tx:
            customer = await self._require(tx, customer_id, "customer")
            price = price_object(plan)
            await tx.put({
                "id": sid, "object": "checkout.session", "mode": "subscription",
                "status": "open", "payment_status": "unpaid", "customer": customer_id,
                "customer_email": customer.get("email"), "customer_details": None,
                "metadata": {"org_id": org_id, "plan": plan},
                "line_items": {"data": [{"price": price, "quantity": 1}]},
                "currency": "eur", "amount_subtotal": price["unit_amount"],
                "amount_total": price["unit_amount"], "subscription": None, "invoice": None,
                "success_url": success_url, "cancel_url": cancel_url, "url": url,
                "created": to_ts(now), "expires_at": to_ts(now + CHECKOUT_TTL),
                "livemode": False, "fake_pending_action": None,
            })
        self.checkouts.append({"id": sid, "customer": customer_id, "org_id": org_id, "plan": plan})
        return url

    async def create_portal_session(
        self, customer_id: str, return_url: str, plan: str | None = None
    ) -> str:
        now = self._now()
        pid = _new_id("bps")
        url = f"{self.dashboard_url}/fake-stripe/portal/{pid}"
        async with self._tx() as tx:
            await self._require(tx, customer_id, "customer")
            flow = None
            if plan:
                subs = await self._live_subscriptions(tx, customer_id)
                if subs:
                    flow = {
                        "type": "subscription_update_confirm",
                        "subscription_update_confirm": {"subscription": subs[0]["id"],
                                                        "plan": plan},
                    }
            await tx.put({
                "id": pid, "object": "billing_portal.session", "customer": customer_id,
                "return_url": return_url, "flow": flow, "url": url,
                "created": to_ts(now), "expires_at": to_ts(now + PORTAL_TTL),
                "livemode": False, "fake_pending_action": None,
            })
        return url

    async def get_subscription(self, subscription_id: str) -> dict[str, Any] | None:
        async with self._tx() as tx:
            sub = await tx.get(subscription_id)
        return subscription_summary(sub) if sub and sub.get("object") == "subscription" else None

    async def preview_plan_change(self, subscription_id: str, plan: str) -> dict[str, Any]:
        async with self._tx() as tx:
            sub = await self._require(tx, subscription_id, "subscription")
            customer = await self._require(tx, sub["customer"], "customer")
        return self._preview(sub, customer, plan)

    async def update_subscription(self, subscription_id: str, plan: str) -> dict[str, Any]:
        if plan not in PAID_PLANS:
            raise FakeStripeError(f"Unknown plan '{plan}'", code="parameter_invalid_string")
        now = self._now()
        async with self._tx() as tx:
            sub = await self._require(tx, subscription_id, "subscription")
            if sub["status"] not in ("active", "trialing", "past_due"):
                raise FakeStripeError(
                    "This subscription can no longer be changed.", code="subscription_inactive"
                )
            old = plan_from_subscription(sub)
            if old is None or old == plan:
                return subscription_summary(sub)
            customer = await self._require(tx, sub["customer"], "customer")
            start, end = period_of(sub)
            pr = proration(old, plan, start or now, end or now, now)
            previous = {"items": copy.deepcopy(sub["items"]), "metadata": dict(sub["metadata"])}
            item = plan_item(sub)
            item["price"] = price_object(plan)
            sub["metadata"]["plan"] = plan
            events = [self._event("customer.subscription.updated", sub, previous)]
            if pr.net_cents > 0:
                when = now.date().isoformat()
                lines = [
                    self._line(f"Unused time on {old.title()} after {when}", -pr.credit_cents,
                               now, end, proration=True),
                    self._line(f"Remaining time on {plan.title()} after {when}", pr.charge_cents,
                               now, end, proration=True),
                ]
                inv = await self._new_invoice(tx, customer, sub, lines, "subscription_update",
                                              now, end)
                events += await self._collect(tx, customer, sub, inv)
            elif pr.net_cents < 0:
                rate = tax_treatment(*self._tax_location(customer)).rate_pct
                credit = -pr.net_cents
                customer["balance"] = int(customer.get("balance") or 0) - (
                    credit + tax_cents(credit, rate)
                )
                await tx.put(customer)
            await tx.put(sub)
            await self._commit_events(tx, events)
        await self._deliver_all(events)
        return subscription_summary(sub)

    async def set_cancel_at_period_end(self, subscription_id: str, cancel: bool) -> dict[str, Any]:
        async with self._tx() as tx:
            sub = await self._require(tx, subscription_id, "subscription")
            if sub["status"] in ("canceled", "incomplete_expired"):
                raise FakeStripeError(
                    "This subscription is already canceled.", code="subscription_canceled"
                )
            if bool(sub.get("cancel_at_period_end")) == cancel:
                return subscription_summary(sub)
            previous = {"cancel_at_period_end": not cancel, "cancel_at": sub.get("cancel_at")}
            sub["cancel_at_period_end"] = cancel
            sub["cancel_at"] = sub["current_period_end"] if cancel else None
            sub["canceled_at"] = to_ts(self._now()) if cancel else None
            events = [self._event("customer.subscription.updated", sub, previous)]
            await tx.put(sub)
            await self._commit_events(tx, events)
        await self._deliver_all(events)
        return subscription_summary(sub)

    async def cancel_subscription(self, subscription_id: str) -> None:
        self.cancelled.append(subscription_id)
        async with self._tx() as tx:
            sub = await tx.get(subscription_id)
            if sub is None or sub.get("object") != "subscription" or sub["status"] == "canceled":
                return
            events = self._end_subscription(sub)
            await tx.put(sub)
            await self._commit_events(tx, events)
        await self._deliver_all(events)

    async def list_invoices(self, customer_id: str, limit: int = 12) -> list[dict[str, Any]]:
        async with self._tx() as tx:
            rows = await tx.list("invoice", customer_id)
        rows.sort(key=lambda r: (r.get("created") or 0, r.get("number") or ""), reverse=True)
        return [invoice_summary(r) for r in rows[:limit]]

    async def report_usage(self, customer_id: str, decisions: int, period: str) -> None:
        self.usage_reports.append(
            {"customer": customer_id, "decisions": decisions, "period": period}
        )
        day = datetime.fromisoformat(period)
        async with self._tx() as tx:
            await tx.put({
                "id": _new_id("mev"), "object": "meter_event", "customer": customer_id,
                "event_name": "fencepost_decisions", "value": int(decisions),
                "timestamp": to_ts(day), "period": period,
            })

    def verify_webhook(self, payload: bytes, signature: str | None) -> dict[str, Any]:
        if signature:
            verify_signature(payload, signature, self.webhook_secret)
        elif not self.accept_unsigned:
            raise ValueError("unsigned webhook refused outside dev/test")
        return json.loads(payload)

    # -- hosted Checkout ---------------------------------------------------

    async def checkout_view(self, session_id: str) -> dict[str, Any]:
        async with self._tx() as tx:
            cs = await self._require(tx, session_id, "checkout.session")
            customer = await tx.get(cs["customer"]) or {}
        plan = cs["metadata"]["plan"]
        spec = PLANS[plan]
        status = cs["status"]
        if status == "open" and self._now() > from_ts(cs["expires_at"]):
            status = "expired"
        country, vat_id = self._tax_location(customer)
        return {
            "id": cs["id"],
            "status": status,
            "plan": plan,
            "planName": plan.title(),
            "unitAmountCents": cs["amount_subtotal"],
            "currency": "eur",
            "includedDecisions": spec.included_decisions,
            "maxSites": spec.max_sites,
            "email": (cs.get("customer_details") or {}).get("email") or cs.get("customer_email"),
            "country": country or "AT",
            "vatId": vat_id,
            "successUrl": self._success_url(cs),
            "cancelUrl": cs["cancel_url"],
            "requiresAction": bool(cs.get("fake_pending_action")),
            "expiresAt": from_ts(cs["expires_at"]).isoformat() + "Z",
            "testMode": True,
        }

    async def checkout_pay(self, session_id: str, form: dict[str, Any]) -> dict[str, Any]:
        now = self._now()
        async with self._tx() as tx:
            cs = await self._open_checkout(tx, session_id, now)
            details = self._billing_details(form)
            card, brand, behaviour = parse_card(form.get("card") or {}, now)
            refuse_attach(behaviour)
            if behaviour == "charge_fails":
                # Checkout charges the first invoice right away: this card fails there.
                raise card_error("Your card was declined.", "card_declined", "generic_decline")
            pm = self._payment_method(card, brand, behaviour, cs["customer"], details)
            if behaviour == "authenticate":
                cs["fake_pending_action"] = {"type": "three_d_secure", "payment_method": pm,
                                             "details": details}
                await tx.put(cs)
                return {"status": "requires_action", "nextAction": "three_d_secure"}
            events = await self._complete_checkout(tx, cs, pm, details)
        await self._deliver_all(events)
        return {"status": "complete", "redirectUrl": self._success_url(cs)}

    async def checkout_authenticate(self, session_id: str, approve: bool) -> dict[str, Any]:
        now = self._now()
        async with self._tx() as tx:
            cs = await self._open_checkout(tx, session_id, now)
            pending = cs.get("fake_pending_action")
            if not pending:
                raise FakeStripeError(
                    "Nothing to authenticate.", code="payment_intent_unexpected_state"
                )
            cs["fake_pending_action"] = None
            if not approve:
                await tx.put(cs)
                failed = True
            else:
                failed = False
                events = await self._complete_checkout(
                    tx, cs, pending["payment_method"], pending["details"]
                )
        if failed:
            raise card_error(
                "We are unable to authenticate your payment method. Please choose a different "
                "payment method and try again.",
                "payment_intent_authentication_failure",
            )
        await self._deliver_all(events)
        return {"status": "complete", "redirectUrl": self._success_url(cs)}

    # -- hosted Customer Portal --------------------------------------------

    async def portal_view(self, portal_id: str) -> dict[str, Any]:
        async with self._tx() as tx:
            ps = await self._portal(tx, portal_id)
            customer = await self._require(tx, ps["customer"], "customer")
            subs = await self._live_subscriptions(tx, ps["customer"])
            pm_id = (customer.get("invoice_settings") or {}).get("default_payment_method")
            pm = await tx.get(pm_id) if pm_id else None
            invoices = await tx.list("invoice", ps["customer"])
        invoices.sort(key=lambda r: (r.get("created") or 0, r.get("number") or ""), reverse=True)
        country, vat_id = self._tax_location(customer)
        treat = tax_treatment(country, vat_id)
        sub = subs[0] if subs else None
        return {
            "id": ps["id"],
            "returnUrl": ps["return_url"],
            "flow": ps.get("flow"),
            "testMode": True,
            "customer": {
                "email": customer.get("email"),
                "name": customer.get("name"),
                "country": country,
                "vatId": vat_id,
                "balanceCents": int(customer.get("balance") or 0),
            },
            "tax": {"ratePct": treat.rate_pct, "label": treat.label,
                    "reverseCharge": treat.reverse_charge},
            "paymentMethod": (
                {k: pm["card"][k] for k in ("brand", "last4", "exp_month", "exp_year")}
                if pm else None
            ),
            "subscription": self._sub_out(sub) if sub else None,
            "invoices": [self._invoice_out(i) for i in invoices],
            "plans": [
                {"id": p, "name": p.title(), "priceCents": PLANS[p].price_eur * 100,
                 "includedDecisions": PLANS[p].included_decisions, "maxSites": PLANS[p].max_sites}
                for p in PAID_PLANS
            ],
            "requiresAction": bool(ps.get("fake_pending_action")),
        }

    async def portal_preview(self, portal_id: str, plan: str) -> dict[str, Any]:
        sub_id = await self._portal_subscription(portal_id)
        return await self.preview_plan_change(sub_id, plan)

    async def portal_change_plan(self, portal_id: str, plan: str) -> dict[str, Any]:
        sub_id = await self._portal_subscription(portal_id)
        return await self.update_subscription(sub_id, plan)

    async def portal_set_cancel(self, portal_id: str, cancel: bool) -> dict[str, Any]:
        sub_id = await self._portal_subscription(portal_id)
        return await self.set_cancel_at_period_end(sub_id, cancel)

    async def portal_update_card(self, portal_id: str, form: dict[str, Any]) -> dict[str, Any]:
        now = self._now()
        async with self._tx() as tx:
            ps = await self._portal(tx, portal_id)
            customer = await self._require(tx, ps["customer"], "customer")
            card, brand, behaviour = parse_card(form.get("card") or {}, now)
            refuse_attach(behaviour)
            pm = self._payment_method(card, brand, behaviour, customer["id"], {})
            if behaviour == "authenticate":
                ps["fake_pending_action"] = {"type": "three_d_secure", "payment_method": pm}
                await tx.put(ps)
                return {"status": "requires_action", "nextAction": "three_d_secure"}
            events = await self._attach_and_retry(tx, customer, pm)
        await self._deliver_all(events)
        return {"status": "succeeded"}

    async def portal_authenticate(self, portal_id: str, approve: bool) -> dict[str, Any]:
        async with self._tx() as tx:
            ps = await self._portal(tx, portal_id)
            pending = ps.get("fake_pending_action")
            if not pending:
                raise FakeStripeError(
                    "Nothing to authenticate.", code="setup_intent_unexpected_state"
                )
            ps["fake_pending_action"] = None
            await tx.put(ps)
            events: list[dict[str, Any]] = []
            if approve:
                customer = await self._require(tx, ps["customer"], "customer")
                events = await self._attach_and_retry(tx, customer, pending["payment_method"])
        if not approve:
            raise card_error(
                "We are unable to authenticate your payment method. Please choose a different "
                "payment method and try again.",
                "setup_intent_authentication_failure",
            )
        await self._deliver_all(events)
        return {"status": "succeeded"}

    async def portal_pay_invoice(self, portal_id: str, invoice_id: str) -> dict[str, Any]:
        async with self._tx() as tx:
            ps = await self._portal(tx, portal_id)
            inv = await self._require(tx, invoice_id, "invoice")
            if inv["customer"] != ps["customer"]:
                raise FakeStripeError(f"No such invoice: '{invoice_id}'", status=404)
            if inv["status"] != "open":
                raise FakeStripeError("Invoice is already paid.", code="invoice_not_open")
            customer = await self._require(tx, ps["customer"], "customer")
            sub = await tx.get(inv.get("subscription") or "")
            events = await self._collect(tx, customer, sub, inv)
            if sub:
                await tx.put(sub)
        await self._deliver_all(events)
        if any(e["type"] == "invoice.payment_failed" for e in events):
            raise card_error("Your card was declined.", "card_declined", "generic_decline")
        return {"status": "paid"}

    async def advance_period(self, subscription_id: str) -> dict[str, Any]:
        """TEST MODE tool (like a Stripe test clock): jump to the end of the current period.

        Cancels a subscription set to cancel at period end; otherwise starts the
        next period and charges its invoice (plan + metered overage − credit).
        """
        async with self._tx() as tx:
            sub = await self._require(tx, subscription_id, "subscription")
            if sub["status"] in ("canceled", "incomplete_expired"):
                raise FakeStripeError(
                    "This subscription is canceled.", code="subscription_canceled"
                )
            customer = await self._require(tx, sub["customer"], "customer")
            start, end = period_of(sub)
            if sub.get("cancel_at_period_end"):
                events = self._end_subscription(sub, at=end)
            else:
                plan = plan_from_subscription(sub) or "starter"
                used = sum(
                    int(m.get("value") or 0)
                    for m in await tx.list("meter_event", customer["id"])
                    if start and end and to_ts(start) <= int(m["timestamp"]) < to_ts(end)
                )
                new_end = add_month(end)
                previous = {"current_period_start": sub["current_period_start"],
                            "current_period_end": sub["current_period_end"]}
                self._set_period(sub, end, new_end)
                lines = [self._line(f"{plan.title()} plan (monthly)", PLANS[plan].price_eur * 100,
                                    end, new_end)]
                overage = overage_cost_cents(plan, used)
                if overage:
                    lines.append(self._line(
                        f"Requests over the included {PLANS[plan].included_decisions:,} "
                        f"({used:,} used, {OVERAGE_CENTS_PER_1M / 100:.0f} EUR per 1M)",
                        overage, start, end))
                events = [self._event("customer.subscription.updated", sub, previous)]
                inv = await self._new_invoice(tx, customer, sub, lines, "subscription_cycle",
                                              end, new_end)
                events += await self._collect(tx, customer, sub, inv)
            await tx.put(sub)
            await self._commit_events(tx, events)
        await self._deliver_all(events)
        return subscription_summary(sub)

    async def portal_advance_period(self, portal_id: str) -> dict[str, Any]:
        return await self.advance_period(await self._portal_subscription(portal_id))

    async def invoice_document(self, invoice_id: str) -> str:
        async with self._tx() as tx:
            inv = await self._require(tx, invoice_id, "invoice")
        return render_invoice_html(inv)

    # -- internals ---------------------------------------------------------

    def _success_url(self, cs: dict[str, Any]) -> str:
        return cs["success_url"].replace("{CHECKOUT_SESSION_ID}", cs["id"])

    async def _open_checkout(self, tx: _Tx, session_id: str, now: datetime) -> dict[str, Any]:
        if not self.hosted_pages:
            raise FakeStripeError("Not found", status=404)
        cs = await self._require(tx, session_id, "checkout.session")
        if cs["status"] != "open" or now > from_ts(cs["expires_at"]):
            raise FakeStripeError(
                "This Checkout Session is no longer active.",
                code="checkout_session_inactive", status=409,
            )
        return cs

    async def _portal(self, tx: _Tx, portal_id: str) -> dict[str, Any]:
        if not self.hosted_pages:
            raise FakeStripeError("Not found", status=404)
        ps = await self._require(tx, portal_id, "billing_portal.session")
        if self._now() > from_ts(ps["expires_at"]):
            raise FakeStripeError(
                "This portal session has expired. Open Manage billing again.",
                code="portal_session_expired", status=410,
            )
        return ps

    async def _portal_subscription(self, portal_id: str) -> str:
        async with self._tx() as tx:
            ps = await self._portal(tx, portal_id)
            subs = await self._live_subscriptions(tx, ps["customer"])
        if not subs:
            raise FakeStripeError("This customer has no active subscription.", status=409,
                                  code="no_subscription")
        return subs[0]["id"]

    async def _live_subscriptions(self, tx: _Tx, customer_id: str) -> list[dict[str, Any]]:
        subs = [
            s for s in await tx.list("subscription", customer_id)
            if s["status"] not in ("canceled", "incomplete_expired")
        ]
        subs.sort(key=lambda s: s.get("created") or 0, reverse=True)
        return subs

    @staticmethod
    def _billing_details(form: dict[str, Any]) -> dict[str, Any]:
        email = str(form.get("email") or "").strip()
        if "@" not in email or "." not in email.split("@")[-1]:
            raise FakeStripeError("Your email address is invalid.", code="email_invalid",
                                  param="email")
        country = str(form.get("country") or "").strip().upper()
        if len(country) != 2 or not country.isalpha():
            raise FakeStripeError("Choose your country.", code="country_invalid", param="country")
        vat_id = "".join(str(form.get("vat_id") or "").split()).upper()
        if vat_id and (country not in EU_COUNTRIES or not vat_id_valid(country, vat_id)):
            raise FakeStripeError(
                f"Your VAT ID is not a valid {country} VAT number.", code="tax_id_invalid",
                param="vat_id",
            )
        return {"email": email, "name": str(form.get("name") or "").strip() or None,
                "country": country, "vat_id": vat_id or None}

    @staticmethod
    def _tax_location(customer: dict[str, Any]) -> tuple[str | None, str | None]:
        country = (customer.get("address") or {}).get("country")
        ids = customer.get("tax_ids") or []
        return country, (ids[0]["value"] if ids else None)

    def _payment_method(self, card: CardInput, brand: str, behaviour: str, customer: str,
                        details: dict[str, Any]) -> dict[str, Any]:
        # Only what Stripe would expose: never the full number or the CVC.
        return {
            "id": _new_id("pm"), "object": "payment_method", "type": "card",
            "customer": customer, "created": to_ts(self._now()), "livemode": False,
            "billing_details": {"email": details.get("email"), "name": details.get("name"),
                                "address": {"country": details.get("country")}},
            "card": {"brand": brand, "last4": card.number[-4:], "exp_month": card.exp_month,
                     "exp_year": card.exp_year, "country": "US"},
            "fake_behaviour": behaviour,
        }

    def _set_period(self, sub: dict[str, Any], start: datetime, end: datetime) -> None:
        sub["current_period_start"] = to_ts(start)
        sub["current_period_end"] = to_ts(end)
        for item in sub["items"]["data"]:
            item["current_period_start"] = to_ts(start)
            item["current_period_end"] = to_ts(end)

    def _line(self, description: str, amount: int, start: datetime | None,
              end: datetime | None, proration: bool = False) -> dict[str, Any]:
        return {
            "id": _new_id("il"), "object": "line_item", "description": description,
            "amount": amount, "currency": "eur", "proration": proration,
            "period": {"start": to_ts(start) if start else None,
                       "end": to_ts(end) if end else None},
        }

    async def _new_invoice(self, tx: _Tx, customer: dict[str, Any], sub: dict[str, Any] | None,
                           lines: list[dict[str, Any]], reason: str,
                           start: datetime | None, end: datetime | None) -> dict[str, Any]:
        now = self._now()
        number = len(await tx.list("invoice", None)) + 1
        country, vat_id = self._tax_location(customer)
        treat = tax_treatment(country, vat_id)
        subtotal = sum(line["amount"] for line in lines)
        tax = tax_cents(subtotal, treat.rate_pct)
        total = subtotal + tax
        balance = int(customer.get("balance") or 0)
        applied = min(-balance, total) if balance < 0 and total > 0 else 0
        customer["balance"] = balance + applied
        await tx.put(customer)
        iid = _new_id("in")
        doc = f"{self.base_url}/fake-stripe/invoices/{iid}"
        inv = {
            "id": iid, "object": "invoice", "number": f"FPTEST-{number:04d}",
            "customer": customer["id"], "customer_email": customer.get("email"),
            "customer_name": customer.get("name"),
            "customer_address": customer.get("address"),
            "customer_tax_ids": [{"type": "eu_vat", "value": vat_id}] if vat_id else [],
            "customer_tax_exempt": "reverse" if treat.reverse_charge else "none",
            "subscription": sub["id"] if sub else None,
            "parent": {"type": "subscription_details",
                       "subscription_details": {"subscription": sub["id"] if sub else None,
                                                "metadata": dict((sub or {}).get("metadata")
                                                                 or {})}},
            "billing_reason": reason, "status": "open", "collection_method": "charge_automatically",
            "currency": "eur", "lines": {"object": "list", "data": lines},
            "subtotal": subtotal, "tax": tax,
            "total_taxes": [{"amount": tax, "tax_behavior": "exclusive",
                             "taxability_reason": "reverse_charge" if treat.reverse_charge
                             else ("standard_rated" if treat.rate_pct else "not_collecting"),
                             "rate_pct": treat.rate_pct}],
            "fake_tax_label": treat.label,
            "total": total, "starting_balance": balance, "ending_balance": balance + applied,
            "amount_due": total - applied, "amount_paid": 0, "amount_remaining": total - applied,
            "attempt_count": 0, "attempted": False,
            "created": to_ts(now),
            "period_start": to_ts(start) if start else to_ts(now),
            "period_end": to_ts(end) if end else to_ts(now),
            "status_transitions": {"finalized_at": to_ts(now), "paid_at": None},
            "hosted_invoice_url": doc, "invoice_pdf": doc,
            "livemode": False, "metadata": dict(customer.get("metadata") or {}),
        }
        if sub is not None:
            sub["latest_invoice"] = iid
        return inv

    async def _charge_ok(self, tx: _Tx, customer: dict[str, Any], amount: int) -> bool:
        if amount <= 0:
            return True
        pm_id = (customer.get("invoice_settings") or {}).get("default_payment_method")
        pm = await tx.get(pm_id) if pm_id else None
        # 3155 needs 3-D Secure only on setup; off-session renewals succeed.
        return pm is not None and pm.get("fake_behaviour") in ("succeeds", "authenticate")

    async def _collect(self, tx: _Tx, customer: dict[str, Any], sub: dict[str, Any] | None,
                       inv: dict[str, Any]) -> list[dict[str, Any]]:
        """Charge an open invoice; returns invoice.paid or invoice.payment_failed (+ sub change)."""
        events: list[dict[str, Any]] = []
        inv["attempt_count"] = int(inv.get("attempt_count") or 0) + 1
        inv["attempted"] = True
        ok = await self._charge_ok(tx, customer, inv["amount_due"])
        if ok:
            inv["status"] = "paid"
            inv["amount_paid"] = inv["amount_due"]
            inv["amount_remaining"] = 0
            inv["status_transitions"]["paid_at"] = to_ts(self._now())
            await tx.put(inv)
            events.append(self._event("invoice.paid", inv))
            if sub is not None and sub["status"] == "past_due":
                still_open = [
                    i for i in await tx.list("invoice", customer["id"])
                    if i["status"] == "open" and i["id"] != inv["id"]
                    and i.get("subscription") == sub["id"]
                ]
                if not still_open:
                    sub["status"] = "active"
                    events.append(self._event("customer.subscription.updated", sub,
                                              {"status": "past_due"}))
        else:
            next_try = self._now() + timedelta(days=3)
            inv["next_payment_attempt"] = to_ts(next_try)
            await tx.put(inv)
            events.append(self._event("invoice.payment_failed", inv))
            if sub is not None and sub["status"] == "active":
                sub["status"] = "past_due"
                events.append(self._event("customer.subscription.updated", sub,
                                          {"status": "active"}))
        await self._commit_events(tx, events)
        return events

    async def _attach_and_retry(self, tx: _Tx, customer: dict[str, Any],
                                pm: dict[str, Any]) -> list[dict[str, Any]]:
        await tx.put(pm)
        customer.setdefault("invoice_settings", {})["default_payment_method"] = pm["id"]
        await tx.put(customer)
        events: list[dict[str, Any]] = []
        open_invoices = [i for i in await tx.list("invoice", customer["id"])
                         if i["status"] == "open"]
        open_invoices.sort(key=lambda i: i.get("created") or 0)
        for inv in open_invoices:
            sub = await tx.get(inv.get("subscription") or "")
            events += await self._collect(tx, customer, sub, inv)
            if sub:
                await tx.put(sub)
        return events

    def _end_subscription(self, sub: dict[str, Any], at: datetime | None = None) -> list[dict]:
        ended = at or self._now()
        sub["status"] = "canceled"
        sub["ended_at"] = to_ts(ended)
        sub["canceled_at"] = sub.get("canceled_at") or to_ts(ended)
        return [self._event("customer.subscription.deleted", sub)]

    async def _complete_checkout(self, tx: _Tx, cs: dict[str, Any], pm: dict[str, Any],
                                 details: dict[str, Any]) -> list[dict[str, Any]]:
        now = self._now()
        customer = await self._require(tx, cs["customer"], "customer")
        customer["email"] = details["email"]
        customer["name"] = details.get("name")
        customer["address"] = {"country": details["country"]}
        customer["tax_ids"] = (
            [{"type": "eu_vat", "value": details["vat_id"]}] if details.get("vat_id") else []
        )
        treat = tax_treatment(details["country"], details.get("vat_id"))
        customer["tax_exempt"] = "reverse" if treat.reverse_charge else "none"
        await tx.put(pm)
        customer["invoice_settings"] = {"default_payment_method": pm["id"]}
        await tx.put(customer)

        plan = cs["metadata"]["plan"]
        end = add_month(now)
        sub = {
            "id": _new_id("sub"), "object": "subscription", "customer": customer["id"],
            "status": "active", "cancel_at_period_end": False, "cancel_at": None,
            "canceled_at": None, "ended_at": None, "collection_method": "charge_automatically",
            "currency": "eur", "default_payment_method": pm["id"],
            "metadata": dict(cs["metadata"]), "created": to_ts(now), "start_date": to_ts(now),
            "items": {"object": "list", "data": [{
                "id": _new_id("si"), "object": "subscription_item", "quantity": 1,
                "price": price_object(plan),
            }]},
            "latest_invoice": None, "livemode": False,
        }
        self._set_period(sub, now, end)
        events = [self._event("customer.subscription.created", sub)]
        inv = await self._new_invoice(
            tx, customer, sub,
            [self._line(f"{plan.title()} plan (monthly)", PLANS[plan].price_eur * 100, now, end)],
            "subscription_create", now, end,
        )
        inv["status"] = "paid"
        inv["amount_paid"] = inv["amount_due"]
        inv["amount_remaining"] = 0
        inv["attempt_count"] = 1
        inv["attempted"] = True
        inv["status_transitions"]["paid_at"] = to_ts(now)
        await tx.put(inv)
        await tx.put(sub)
        events.append(self._event("invoice.paid", inv))

        cs["status"] = "complete"
        cs["payment_status"] = "paid"
        cs["subscription"] = sub["id"]
        cs["invoice"] = inv["id"]
        cs["customer_details"] = {
            "email": details["email"], "name": details.get("name"),
            "address": {"country": details["country"]},
            "tax_exempt": customer["tax_exempt"],
            "tax_ids": customer["tax_ids"],
        }
        cs["amount_total"] = inv["total"]
        cs["total_details"] = {"amount_tax": inv["tax"], "amount_discount": 0}
        cs["fake_pending_action"] = None
        await tx.put(cs)
        events.append(self._event("checkout.session.completed", cs))
        await self._commit_events(tx, events)
        return events

    def _preview(self, sub: dict[str, Any], customer: dict[str, Any], plan: str) -> dict:
        if plan not in PAID_PLANS:
            raise FakeStripeError(f"Unknown plan '{plan}'", code="parameter_invalid_string")
        now = self._now()
        old = plan_from_subscription(sub) or plan
        start, end = period_of(sub)
        pr = proration(old, plan, start or now, end or now, now)
        treat = tax_treatment(*self._tax_location(customer))
        net = pr.net_cents
        gross = net + tax_cents(net, treat.rate_pct)
        next_net = PLANS[plan].price_eur * 100
        return {
            "plan": plan,
            "current_plan": old,
            "direction": "upgrade" if plan_rank(plan) > plan_rank(old) else (
                "downgrade" if plan_rank(plan) < plan_rank(old) else "none"),
            "credit_cents": pr.credit_cents,
            "charge_cents": pr.charge_cents,
            "net_cents": net,
            "tax_rate_pct": treat.rate_pct,
            "tax_label": treat.label,
            "amount_due_now_cents": max(gross, 0),
            "credit_to_balance_cents": max(-gross, 0),
            "next_invoice_cents": next_net + tax_cents(next_net, treat.rate_pct),
            "next_invoice_at": end,
            "currency": "eur",
            "estimate": True,
        }

    @staticmethod
    def _sub_out(sub: dict[str, Any]) -> dict[str, Any]:
        s = subscription_summary(sub)
        return {
            "id": s["id"], "plan": s["plan"], "status": s["status"],
            "cancelAtPeriodEnd": s["cancel_at_period_end"],
            "currentPeriodEnd": s["current_period_end"].isoformat() + "Z"
            if s["current_period_end"] else None,
            "unitAmountCents": s["unit_amount_cents"],
        }

    @staticmethod
    def _invoice_out(inv: dict[str, Any]) -> dict[str, Any]:
        s = invoice_summary(inv)
        return {
            "id": s["id"], "number": s["number"],
            "date": s["created"].date().isoformat() if s["created"] else None,
            "status": s["status"], "totalCents": s["total_cents"],
            "amountDueCents": s["amount_due_cents"], "url": s["url"],
            "billingReason": s["billing_reason"],
        }


def render_invoice_html(inv: dict[str, Any]) -> str:
    """A plain printable invoice document, unmistakably marked as a test document."""
    esc = html.escape
    created = from_ts(inv.get("created"))
    rows = "".join(
        f"<tr><td>{esc(line['description'])}</td><td class='n'>{fmt_eur(line['amount'])}</td></tr>"
        for line in inv["lines"]["data"]
    )
    addr = inv.get("customer_address") or {}
    tax_ids = ", ".join(t["value"] for t in inv.get("customer_tax_ids") or [])
    paid = inv["status"] == "paid"
    settled = inv["amount_paid"] if paid else inv["amount_due"]
    reverse = inv.get("customer_tax_exempt") == "reverse"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>TEST invoice {esc(inv['number'])}</title>
<style>
 body {{ font: 14px/1.45 system-ui, sans-serif; color: #2b2b2b; background: #fff;
        max-width: 720px; margin: 40px auto; padding: 0 24px; }}
 .test {{ border: 2px dashed #a66a2c; color: #a66a2c; padding: 10px 14px; font-weight: 600;
          margin-bottom: 24px; }}
 h1 {{ font-size: 20px; margin: 0 0 4px; }}
 table {{ width: 100%; border-collapse: collapse; margin-top: 24px; }}
 td, th {{ padding: 8px 0; border-bottom: 1px solid #d9d5cc; text-align: left; }}
 .n {{ text-align: right; font-family: ui-monospace, monospace; }}
 .muted {{ color: #5a5a57; font-size: 12px; }}
 .grid {{ display: flex; justify-content: space-between; gap: 24px; margin-top: 16px; }}
 @media print {{ .test {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }} }}
</style></head><body>
<div class="test">TEST MODE – not a real invoice. No payment was taken; this document has no
 legal or tax effect.</div>
<h1>Invoice {esc(inv['number'])}</h1>
<p class="muted">Issued {created.date().isoformat() if created else ''} ·
 Status: {'paid' if paid else esc(inv['status'])}</p>
<div class="grid">
 <div><strong>Fencepost (test seller)</strong><br><span class="muted">Austria</span></div>
 <div style="text-align:right">{esc(inv.get('customer_name') or '')}<br>
  {esc(inv.get('customer_email') or '')}<br>
  <span class="muted">{esc(addr.get('country') or '')}
  {(' · VAT ID ' + esc(tax_ids)) if tax_ids else ''}</span></div>
</div>
<table>
 <thead><tr><th>Description</th><th class="n">Amount</th></tr></thead>
 <tbody>{rows}
  <tr><td>Subtotal</td><td class="n">{fmt_eur(inv['subtotal'])}</td></tr>
  <tr><td>{esc(inv.get('fake_tax_label') or 'VAT')}</td>
   <td class="n">{fmt_eur(inv['tax'])}</td></tr>
  <tr><td><strong>Total</strong></td>
   <td class="n"><strong>{fmt_eur(inv['total'])}</strong></td></tr>
  <tr><td>Applied credit balance</td>
   <td class="n">{fmt_eur(inv['amount_due'] - inv['total'])}</td></tr>
  <tr><td><strong>Amount {'paid' if paid else 'due'}</strong></td>
   <td class="n"><strong>{fmt_eur(settled)}</strong></td></tr>
 </tbody>
</table>
{'<p class="muted">Reverse charge: VAT to be accounted for by the recipient '
 '(Art. 196 Council Directive 2006/112/EC).</p>' if reverse else ''}
<p class="muted">VAT shown is an estimate produced by Fencepost's offline test gateway.
 Live invoices are issued by Stripe.</p>
</body></html>"""
