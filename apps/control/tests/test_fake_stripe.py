"""The fake Stripe purchase process, end to end.

Checkout (success, declines, 3-D Secure, cancel, expiry), the Customer Portal
(plan change with proration, cancel at period end, resume, card update,
invoices), dunning through the same webhook path a real Stripe account uses,
owner-only enforcement, persistence across a gateway restart, the dev/test
guard, and that RealStripe offers every gateway method the fake has.
"""

import inspect
import json
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base, utcnow
from fencepost_control.main import create_app
from fencepost_control.models import AuditLog, Org, Site
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import plans
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe, RealStripe, StripeGateway
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.fake_stripe import (
    FakeStripeError,
    luhn_valid,
    sign_payload,
    verify_signature,
    webhook_secret_for,
)
from fencepost_control.services.jobs import run_daily_tasks
from tests.conftest import INTERNAL, login

CARD_OK = {"number": "4242 4242 4242 4242", "exp_month": 12, "exp_year": 34, "cvc": "123"}
T0 = datetime(2026, 10, 1, 12, 0, 0)


def card(number: str) -> dict:
    return {**CARD_OK, "number": number}


async def _org(app, org_id) -> Org:
    async with app.state.sessionmaker() as s:
        return await s.get(Org, org_id)


async def _checkout(client, org_id, plan="growth") -> str:
    resp = await client.post(f"/api/v1/orgs/{org_id}/billing/checkout", json={"plan": plan})
    assert resp.status_code == 200, resp.text
    return resp.json()["checkout_url"].rsplit("/", 1)[1]


async def _pay(client, sid, number="4242424242424242", country="AT", vat_id="", **extra):
    body = {"email": "owner@example.com", "name": "Owner", "country": country,
            "vat_id": vat_id, "card": card(number), **extra}
    return await client.post(f"/fake-stripe/api/checkout/{sid}/pay", json=body)


async def _subscribe(client, org_id, plan="growth", **kw) -> str:
    sid = await _checkout(client, org_id, plan)
    resp = await _pay(client, sid, **kw)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "complete"
    return sid


async def _portal(client, org_id, plan=None) -> str:
    resp = await client.post(f"/api/v1/orgs/{org_id}/billing/portal", json={"plan": plan})
    assert resp.status_code == 200, resp.text
    return resp.json()["portal_url"].rsplit("/", 1)[1]


def _types(fake: FakeStripe) -> list[str]:
    return [e["type"] for e in fake.events]


# --------------------------------------------------------------------------
# Checkout
# --------------------------------------------------------------------------


async def test_checkout_success_emits_stripe_events_and_activates_plan(client, app, session_user):
    org_id = session_user["org_id"]
    fake: FakeStripe = app.state.stripe
    sid = await _checkout(client, org_id, "growth")

    view = (await client.get(f"/fake-stripe/api/checkout/{sid}")).json()
    assert view["status"] == "open" and view["testMode"] is True
    assert view["plan"] == "growth" and view["unitAmountCents"] == 14_900
    assert view["email"] == "owner@example.com"
    assert view["cancelUrl"].endswith("/billing?status=cancelled&plan=growth")

    resp = await _pay(client, sid)
    assert resp.status_code == 200, resp.text
    assert resp.json()["redirectUrl"].endswith(f"/billing?status=success&session_id={sid}")

    # The same event types, in Stripe's order, each through the webhook path.
    assert _types(fake) == [
        "customer.subscription.created", "invoice.paid", "checkout.session.completed"
    ]
    assert fake.deliveries[0] == f"activated growth for {org_id}"
    created = fake.events[0]["data"]["object"]
    assert created["object"] == "subscription" and created["status"] == "active"
    assert created["items"]["data"][0]["price"]["lookup_key"] == "fencepost_growth_monthly"
    completed = fake.events[2]["data"]["object"]
    assert completed["object"] == "checkout.session" and completed["mode"] == "subscription"
    assert completed["metadata"] == {"org_id": org_id, "plan": "growth"}

    org = await _org(app, org_id)
    assert org.plan == "growth" and org.trial_ends_at is None and org.grace_until is None
    assert org.stripe_subscription_id == created["id"]
    assert org.subscription_status == "active" and org.current_period_end is not None

    invoices = (await client.get(f"/api/v1/orgs/{org_id}/billing/invoices")).json()["invoices"]
    assert len(invoices) == 1
    assert invoices[0]["status"] == "paid"
    assert (invoices[0]["subtotal_cents"], invoices[0]["tax_cents"]) == (14_900, 2_980)  # AT 20%
    assert invoices[0]["total_cents"] == 17_880

    # A completed session cannot be paid twice; a second checkout is refused.
    assert (await client.get(f"/fake-stripe/api/checkout/{sid}")).json()["status"] == "complete"
    again = await _pay(client, sid)
    assert again.status_code == 409
    second = await client.post(f"/api/v1/orgs/{org_id}/billing/checkout", json={"plan": "agency"})
    assert second.status_code == 409


@pytest.mark.parametrize(
    ("number", "code", "decline_code", "message"),
    [
        ("4000000000000002", "card_declined", "generic_decline", "Your card was declined."),
        ("4000000000009995", "card_declined", "insufficient_funds", "insufficient funds"),
        ("4000000000000341", "card_declined", "generic_decline", "Your card was declined."),
        ("4111111111111111", "card_declined", "test_mode_live_card", "non test card"),
        ("4242424242424241", "incorrect_number", None, "incorrect"),
    ],
)
async def test_declined_cards_change_nothing(
    client, app, session_user, number, code, decline_code, message
):
    org_id = session_user["org_id"]
    sid = await _checkout(client, org_id, "starter")
    resp = await _pay(client, sid, number)
    assert resp.status_code == 402
    err = resp.json()["error"]
    assert err["type"] == "card_error" and err["code"] == code
    assert err.get("decline_code") == decline_code
    assert message in err["message"]

    assert app.state.stripe.events == []
    org = await _org(app, org_id)
    assert org.plan == "growth" and org.trial_ends_at is not None  # still on the trial
    assert org.stripe_subscription_id is None
    # The session stays open: the customer can retry with another card.
    assert (await _pay(client, sid)).status_code == 200
    assert (await _org(app, org_id)).plan == "starter"


async def test_card_field_validation(client, session_user):
    sid = await _checkout(client, session_user["org_id"], "starter")
    body = {"email": "owner@example.com", "country": "AT",
            "card": {**CARD_OK, "exp_month": 1, "exp_year": 20}}
    resp = await client.post(f"/fake-stripe/api/checkout/{sid}/pay", json=body)
    assert resp.status_code == 402 and resp.json()["error"]["code"] == "invalid_expiry_year"
    body["card"] = {**CARD_OK, "cvc": "1"}
    resp = await client.post(f"/fake-stripe/api/checkout/{sid}/pay", json=body)
    assert resp.json()["error"]["code"] == "incomplete_cvc"
    body["card"] = CARD_OK
    body["email"] = "nope"
    resp = await client.post(f"/fake-stripe/api/checkout/{sid}/pay", json=body)
    assert resp.status_code == 400 and resp.json()["error"]["param"] == "email"
    body["email"] = "owner@example.com"
    body["country"] = "DE"
    body["vat_id"] = "FR123"
    resp = await client.post(f"/fake-stripe/api/checkout/{sid}/pay", json=body)
    assert resp.status_code == 400 and resp.json()["error"]["code"] == "tax_id_invalid"


async def test_3ds_card_needs_confirmation(client, app, session_user):
    org_id = session_user["org_id"]
    sid = await _checkout(client, org_id, "agency")
    resp = await _pay(client, sid, "4000002500003155")
    assert resp.status_code == 200
    assert resp.json() == {"status": "requires_action", "nextAction": "three_d_secure"}
    assert (await client.get(f"/fake-stripe/api/checkout/{sid}")).json()["requiresAction"]
    assert app.state.stripe.events == []

    failed = await client.post(
        f"/fake-stripe/api/checkout/{sid}/authenticate", json={"approve": False}
    )
    assert failed.status_code == 402
    assert failed.json()["error"]["code"] == "payment_intent_authentication_failure"
    assert (await _org(app, org_id)).stripe_subscription_id is None

    assert (await _pay(client, sid, "4000002500003155")).json()["status"] == "requires_action"
    done = await client.post(
        f"/fake-stripe/api/checkout/{sid}/authenticate", json={"approve": True}
    )
    assert done.status_code == 200 and done.json()["status"] == "complete"
    assert (await _org(app, org_id)).plan == "agency"


async def test_cancel_leaves_everything_as_it_was(client, app, session_user):
    org_id = session_user["org_id"]
    sid = await _checkout(client, org_id, "starter")
    view = (await client.get(f"/fake-stripe/api/checkout/{sid}")).json()
    # Cancel is a plain navigation back to cancel_url, like Stripe's "← Back";
    # the plan rides along so the Billing screen keeps it selected.
    assert view["cancelUrl"] == "http://localhost:5173/billing?status=cancelled&plan=starter"
    assert app.state.stripe.events == []
    org = await _org(app, org_id)
    assert org.plan == "growth" and org.stripe_subscription_id is None


async def test_checkout_from_onboarding_cancels_back_to_the_wizard(client, app, session_user):
    org_id = session_user["org_id"]
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/billing/checkout",
        json={"plan": "agency", "return_to": "onboarding"},
    )
    assert resp.status_code == 200, resp.text
    sid = resp.json()["checkout_url"].rsplit("/", 1)[1]
    view = (await client.get(f"/fake-stripe/api/checkout/{sid}")).json()
    assert view["cancelUrl"] == "http://localhost:5173/onboarding?status=cancelled"
    assert view["successUrl"].startswith("http://localhost:5173/billing?status=success")


async def test_checkout_refuses_unknown_plans_and_return_targets(client, session_user):
    org_id = session_user["org_id"]
    for body in (
        {"plan": "free"},
        {"plan": "enterprise"},
        {"plan": "starter", "return_to": "https://evil.example/"},
        {},
    ):
        resp = await client.post(f"/api/v1/orgs/{org_id}/billing/checkout", json=body)
        assert resp.status_code == 422, body
        resp = await client.post("/api/v1/billing/checkout", json=body)
        assert resp.status_code == 422, body


async def test_expired_checkout_session_cannot_be_paid(client, app, session_user):
    fake: FakeStripe = app.state.stripe
    fake.clock = lambda: T0
    sid = await _checkout(client, session_user["org_id"], "starter")
    fake.clock = lambda: T0 + timedelta(hours=25)
    assert (await client.get(f"/fake-stripe/api/checkout/{sid}")).json()["status"] == "expired"
    assert (await _pay(client, sid)).status_code == 409


async def test_unknown_session_is_404(client, session_user):
    resp = await client.get("/fake-stripe/api/checkout/cs_fake_nope")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "resource_missing"


# --------------------------------------------------------------------------
# Webhook-path parity
# --------------------------------------------------------------------------


async def test_fake_events_replayed_over_http_give_the_same_state(client, app, session_user):
    org_id = session_user["org_id"]
    fake: FakeStripe = app.state.stripe
    await _subscribe(client, org_id, "starter")
    after = await _org(app, org_id)
    snapshot = (after.plan, after.stripe_subscription_id, after.subscription_status,
                after.current_period_end, after.trial_ends_at)

    # Reset the org to its trial state and replay the exact signed payloads
    # through POST /webhooks/stripe, as Stripe would deliver them.
    async with app.state.sessionmaker() as s:
        org = await s.get(Org, org_id)
        org.plan, org.stripe_subscription_id, org.subscription_status = "growth", None, None
        org.current_period_end, org.trial_ends_at = None, utcnow() + timedelta(days=10)
        await s.commit()
    for ev in fake.events:
        payload = json.dumps(ev).encode()
        resp = await client.post(
            "/webhooks/stripe", content=payload,
            headers={"stripe-signature": sign_payload(payload, fake.webhook_secret)})
        assert resp.status_code == 200, resp.text
    org = await _org(app, org_id)
    assert (org.plan, org.stripe_subscription_id, org.subscription_status,
            org.current_period_end, org.trial_ends_at) == snapshot

    # A tampered payload with the old signature is rejected.
    payload = json.dumps(fake.events[0]).encode()
    sig = sign_payload(payload, fake.webhook_secret)
    resp = await client.post("/webhooks/stripe", content=payload + b" ",
                             headers={"stripe-signature": sig})
    assert resp.status_code == 400


def test_signature_scheme_matches_stripe():
    payload = b'{"id":"evt_1"}'
    header = sign_payload(payload, "whsec_x", ts=1_700_000_000)
    verify_signature(payload, header, "whsec_x", now=1_700_000_100)
    with pytest.raises(ValueError):
        verify_signature(payload, header, "whsec_other", now=1_700_000_100)
    with pytest.raises(ValueError):
        verify_signature(payload, header, "whsec_x", now=1_700_001_000)  # outside tolerance


async def test_out_of_order_and_foreign_subscription_events_are_safe(client, app, session_user):
    org_id = session_user["org_id"]
    fake: FakeStripe = app.state.stripe
    await _subscribe(client, org_id, "growth")
    sub = fake.events[0]["data"]["object"]

    other = {**sub, "id": "sub_someone_else", "status": "canceled"}
    resp = await client.post("/webhooks/stripe", json={
        "type": "customer.subscription.deleted", "data": {"object": other}})
    assert "is not the org's subscription" in resp.json()["result"]
    assert (await _org(app, org_id)).plan == "growth"

    canceled = {**sub, "status": "canceled"}
    resp = await client.post("/webhooks/stripe", json={
        "type": "customer.subscription.updated", "data": {"object": canceled}})
    assert resp.json()["result"] == f"downgraded {org_id} to free"


# --------------------------------------------------------------------------
# Customer Portal
# --------------------------------------------------------------------------


async def test_upgrade_and_downgrade_with_proration(client, app, session_user):
    org_id = session_user["org_id"]
    fake: FakeStripe = app.state.stripe
    fake.clock = lambda: T0
    await _subscribe(client, org_id, "starter")
    period_end = (await _org(app, org_id)).current_period_end
    assert period_end == datetime(2026, 11, 1, 12, 0, 0)

    fake.clock = lambda: T0 + timedelta(days=15, hours=12)  # half of the 31-day period
    pid = await _portal(client, org_id)
    view = (await client.get(f"/fake-stripe/api/portal/{pid}")).json()
    assert view["subscription"]["plan"] == "starter"
    assert view["paymentMethod"] == {"brand": "visa", "last4": "4242",
                                     "exp_month": 12, "exp_year": 2034}
    assert [p["id"] for p in view["plans"]] == ["starter", "growth", "agency"]

    preview = (await client.post(f"/fake-stripe/api/portal/{pid}/preview",
                                 json={"plan": "growth"})).json()
    assert preview["direction"] == "upgrade" and preview["estimate"] is True
    assert (preview["credit_cents"], preview["charge_cents"]) == (1_450, 7_450)
    assert preview["amount_due_now_cents"] == 7_200  # (7450 - 1450) * 1.2

    resp = await client.post(f"/fake-stripe/api/portal/{pid}/plan", json={"plan": "growth"})
    assert resp.status_code == 200 and resp.json()["plan"] == "growth"
    assert (await _org(app, org_id)).plan == "growth"
    proration_invoice = (await fake.list_invoices((await _org(app, org_id)).stripe_customer_id))[0]
    assert proration_invoice["billing_reason"] == "subscription_update"
    assert proration_invoice["status"] == "paid" and proration_invoice["total_cents"] == 7_200
    async with app.state.sessionmaker() as s:
        actions = (await s.scalars(select(AuditLog.action).where(AuditLog.org_id == org_id))).all()
    assert "billing.plan_changed" in actions

    down = (await client.post(f"/fake-stripe/api/portal/{pid}/preview",
                              json={"plan": "starter"})).json()
    assert down["direction"] == "downgrade" and down["credit_to_balance_cents"] == 7_200
    await client.post(f"/fake-stripe/api/portal/{pid}/plan", json={"plan": "starter"})
    assert (await _org(app, org_id)).plan == "starter"
    portal = (await client.get(f"/fake-stripe/api/portal/{pid}")).json()
    assert portal["customer"]["balanceCents"] == -7_200

    # The credit is applied to the next renewal invoice.
    resp = await client.post(f"/fake-stripe/api/portal/{pid}/test/advance-period")
    assert resp.status_code == 200
    renewal = (await fake.list_invoices((await _org(app, org_id)).stripe_customer_id))[0]
    assert renewal["billing_reason"] == "subscription_cycle"
    assert renewal["total_cents"] == 3_480 and renewal["amount_due_cents"] == 0
    assert (await _org(app, org_id)).current_period_end == datetime(2026, 12, 1, 12, 0, 0)


async def test_portal_deep_link_to_plan_confirmation(client, app, session_user):
    org_id = session_user["org_id"]
    await _subscribe(client, org_id, "starter")
    pid = await _portal(client, org_id, plan="agency")
    flow = (await client.get(f"/fake-stripe/api/portal/{pid}")).json()["flow"]
    assert flow["type"] == "subscription_update_confirm"
    assert flow["subscription_update_confirm"]["plan"] == "agency"


async def test_cancel_at_period_end_resume_and_end(client, app, session_user):
    org_id = session_user["org_id"]
    fake: FakeStripe = app.state.stripe
    await _subscribe(client, org_id, "growth")
    pid = await _portal(client, org_id)

    resp = await client.post(f"/fake-stripe/api/portal/{pid}/cancel")
    assert resp.json()["cancel_at_period_end"] is True
    org = await _org(app, org_id)
    assert org.cancel_at_period_end is True and org.plan == "growth"
    assert fake.events[-1]["data"]["previous_attributes"]["cancel_at_period_end"] is False

    await client.post(f"/fake-stripe/api/portal/{pid}/resume")
    assert (await _org(app, org_id)).cancel_at_period_end is False

    await client.post(f"/fake-stripe/api/portal/{pid}/cancel")
    await client.post(f"/fake-stripe/api/portal/{pid}/test/advance-period")
    assert fake.events[-1]["type"] == "customer.subscription.deleted"
    org = await _org(app, org_id)
    assert org.plan == "free" and org.stripe_subscription_id is None
    assert org.subscription_status == "canceled"
    # With no subscription left, a new checkout is allowed again.
    assert (await client.post(f"/api/v1/orgs/{org_id}/billing/checkout",
                              json={"plan": "starter"})).status_code == 200


async def test_card_update_declines_and_3ds(client, app, session_user):
    org_id = session_user["org_id"]
    await _subscribe(client, org_id, "starter")
    pid = await _portal(client, org_id)
    url = f"/fake-stripe/api/portal/{pid}/payment-method"

    declined = await client.post(url, json={"card": card("4000000000000002")})
    assert declined.status_code == 402
    assert declined.json()["error"]["decline_code"] == "generic_decline"

    pending = await client.post(url, json={"card": card("4000002500003155")})
    assert pending.json()["status"] == "requires_action"
    ok = await client.post(f"/fake-stripe/api/portal/{pid}/authenticate", json={"approve": True})
    assert ok.status_code == 200
    view = (await client.get(f"/fake-stripe/api/portal/{pid}")).json()
    assert view["paymentMethod"]["last4"] == "3155"


async def test_failed_renewal_runs_dunning_like_a_real_failure(client, app, session_user, site):
    org_id = session_user["org_id"]
    fake: FakeStripe = app.state.stripe
    secret = (await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "live"})).json()[
        "secret"
    ]
    await _subscribe(client, org_id, "growth")
    pid = await _portal(client, org_id)
    # 0341 attaches fine; every later charge fails.
    resp = await client.post(f"/fake-stripe/api/portal/{pid}/payment-method",
                             json={"card": card("4000000000000341")})
    assert resp.json() == {"status": "succeeded"}

    await client.post(f"/fake-stripe/api/portal/{pid}/test/advance-period")
    assert "invoice.payment_failed" in _types(fake)
    org = await _org(app, org_id)
    assert org.grace_until is not None and org.subscription_status == "past_due"
    first_grace = org.grace_until

    billing = (await client.get("/api/v1/billing")).json()
    assert billing["graceUntil"] is not None and billing["subscription"]["status"] == "past_due"
    open_invoice = next(i for i in billing["invoices"] if i["status"] == "open")

    # Stripe retries; a retry failing again must not extend the grace window.
    retry = await client.post(f"/fake-stripe/api/portal/{pid}/invoices/{open_invoice['id']}/pay")
    assert retry.status_code == 402
    assert (await _org(app, org_id)).grace_until == first_grace

    # Grace over -> the daily job suspends, the decision API gets 402.
    async with app.state.sessionmaker() as s:
        await run_daily_tasks(s, fake, app.state.emailer, app.state.notifier,
                              now=utcnow() + timedelta(days=8))
    ent = await client.get("/internal/v1/entitlements", params={"key": secret}, headers=INTERNAL)
    assert ent.status_code == 402
    assert (await client.get("/api/v1/billing")).json()["sitesSuspended"] is True

    # A working card pays the open invoice right away: grace ends, sites come back.
    resp = await client.post(f"/fake-stripe/api/portal/{pid}/payment-method",
                             json={"card": CARD_OK})
    assert resp.status_code == 200
    org = await _org(app, org_id)
    assert org.grace_until is None and org.subscription_status == "active"
    async with app.state.sessionmaker() as s:
        statuses = (await s.scalars(select(Site.status).where(Site.org_id == org_id))).all()
    assert set(statuses) == {"active"}
    ent = await client.get("/internal/v1/entitlements", params={"key": secret}, headers=INTERNAL)
    assert ent.status_code == 200


async def test_real_shaped_payment_failed_events_are_idempotent(client, app, session_user):
    """Stripe sends invoice.payment_failed per retry; grace starts at the first one only."""
    org_id = session_user["org_id"]
    await _subscribe(client, org_id, "starter")
    customer = (await _org(app, org_id)).stripe_customer_id
    for _ in range(3):
        resp = await client.post("/webhooks/stripe", json={
            "type": "invoice.payment_failed",
            "data": {"object": {"object": "invoice", "customer": customer, "attempt_count": 1}},
        })
        assert resp.status_code == 200
    async with app.state.sessionmaker() as s:
        failures = (await s.scalars(select(AuditLog).where(
            AuditLog.org_id == org_id, AuditLog.action == "billing.payment_failed"))).all()
    assert len(failures) == 1
    resp = await client.post("/webhooks/stripe", json={
        "type": "invoice.paid", "data": {"object": {"object": "invoice", "customer": customer}}})
    assert resp.json()["result"] == f"payment recovered for {org_id}"
    assert (await _org(app, org_id)).grace_until is None


# --------------------------------------------------------------------------
# Invoices
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("country", "vat_id", "tax", "label"),
    [
        ("AT", "", 2_980, "Austrian VAT 20%"),
        ("DE", "DE123456789", 0, "reverse charge"),
        ("DE", "", 2_980, "VAT 20% (estimate"),
        ("US", "", 0, "outside the EU"),
    ],
)
async def test_invoice_vat_and_document(client, app, session_user, country, vat_id, tax, label):
    org_id = session_user["org_id"]
    await _subscribe(client, org_id, "growth", country=country, vat_id=vat_id)
    billing = (await client.get("/api/v1/billing")).json()
    assert billing["testMode"] is True
    inv = billing["invoices"][0]
    assert inv["amountCents"] == 14_900 + tax and inv["status"] == "paid"
    assert inv["number"].startswith("FPTEST-")

    path = httpx.URL(inv["url"]).path
    doc = await client.get(path)
    assert doc.status_code == 200 and doc.headers["content-type"].startswith("text/html")
    assert "TEST MODE" in doc.text and inv["number"] in doc.text
    assert label in doc.text
    if vat_id:
        assert "Reverse charge" in doc.text and vat_id in doc.text


# --------------------------------------------------------------------------
# Owner-only
# --------------------------------------------------------------------------


async def test_purchase_actions_are_owner_only(client, app, session_user, site):
    org_id = session_user["org_id"]
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/members", json={"email": "teammate@example.com", "role": "admin"}
    )
    assert resp.status_code == 201
    owner_view = (await client.get("/api/v1/billing")).json()
    assert owner_view["canManage"] is True and owner_view["manageReason"] is None

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as admin:
        await login(admin, app, "teammate@example.com")
        view = (await admin.get(f"/api/v1/billing?site={site['id']}")).json()
        assert view["canManage"] is False and "owner" in view["manageReason"]
        assert view["planId"] == "growth"
        for path, body in (
            ("/api/v1/billing/checkout", {"plan": "starter"}),
            ("/api/v1/billing/portal", {}),
        ):
            resp = await admin.post(f"{path}?site={site['id']}", json=body)
            assert resp.status_code == 403, path
        resp = await admin.put(f"/api/v1/billing/spend-cap?site={site['id']}",
                               json={"spendCapCents": 100})
        assert resp.status_code == 403
        for path in ("checkout", "portal"):
            resp = await admin.post(f"/api/v1/orgs/{org_id}/billing/{path}",
                                    json={"plan": "starter"})
            assert resp.status_code == 403
        # Reading invoices is fine for any member.
        assert (await admin.get(f"/api/v1/orgs/{org_id}/billing/invoices")).status_code == 200


async def test_portal_needs_a_billing_account(client, session_user):
    resp = await client.post(f"/api/v1/orgs/{session_user['org_id']}/billing/portal", json={})
    assert resp.status_code == 409


# --------------------------------------------------------------------------
# Dashboard-compat flow (lab mode)
# --------------------------------------------------------------------------


@pytest.fixture
async def open_app():
    settings = Settings(
        _env_file=None, environment="test", database_url="sqlite+aiosqlite://",
        secret_key="test-secret", internal_token="dev-internal-token", auto_create_db=False,
        enable_scheduler=False, resend_api_key=None, stripe_secret_key=None,
        clickhouse_url=None, open_dashboard=True, dashboard_url="http://dash.test",
        base_url="http://control.test",
    )
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool,
                                 connect_args={"check_same_thread": False})
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=settings, engine=engine)
    application.state.emailer = ConsoleEmailer()
    application.state.notifier = RecordingNotifier()
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        await seed_demo(session)
        await session.commit()
    yield application
    await engine.dispose()


async def test_dashboard_billing_flow(open_app):
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        before = (await c.get("/api/v1/billing")).json()
        # The lab org is seeded on Agency (every feature on show), without a trial.
        assert before["planId"] == "agency" and before["subscription"] is None
        assert before["trialDaysLeft"] == 0 and before["trialEndsAt"] is None
        assert before["canManage"] is True and before["hasBillingAccount"] is False
        assert [p["id"] for p in before["plans"]] == ["free", "starter", "growth", "agency"]

        url = (await c.post("/api/v1/billing/checkout", json={"plan": "starter"})).json()["url"]
        assert url.startswith("http://dash.test/fake-stripe/checkout/cs_fake_")
        sid = url.rsplit("/", 1)[1]
        assert (await _pay(c, sid)).status_code == 200

        after = (await c.get("/api/v1/billing")).json()
        assert after["planId"] == "starter" and after["trialDaysLeft"] == 0
        assert after["subscription"]["status"] == "active"
        assert after["invoices"][0]["url"].startswith("http://control.test/fake-stripe/invoices/")

        portal = (await c.post("/api/v1/billing/portal", json={"plan": "agency"})).json()["url"]
        assert portal.startswith("http://dash.test/fake-stripe/portal/bps_fake_")

        cap = await c.put("/api/v1/billing/spend-cap", json={"spendCapCents": 5_000})
        assert cap.json() == {"spendCapCents": 5_000}
        assert (await c.get("/api/v1/billing")).json()["spendCapCents"] == 5_000


# --------------------------------------------------------------------------
# Persistence, guard, gateway parity
# --------------------------------------------------------------------------


async def test_fake_objects_survive_a_gateway_restart(client, app, session_user):
    org_id = session_user["org_id"]
    sid = await _subscribe(client, org_id, "growth")
    customer = (await _org(app, org_id)).stripe_customer_id

    restarted = FakeStripe()
    app.state.stripe = restarted  # bound lazily to the same database on the next request
    view = (await client.get(f"/fake-stripe/api/checkout/{sid}")).json()
    assert view["status"] == "complete"
    assert len(await restarted.list_invoices(customer)) == 1
    sub = await restarted.get_subscription((await _org(app, org_id)).stripe_subscription_id)
    assert sub["plan"] == "growth" and sub["status"] == "active"


def _staging(**overrides) -> Settings:
    values = dict(
        _env_file=None, environment="staging", database_url="sqlite+aiosqlite://",
        secret_key="a-real-secret", internal_token="a-real-token", auto_create_db=False,
        enable_scheduler=False, resend_api_key=None, stripe_secret_key=None, clickhouse_url=None,
        metrics_token="a-metrics-token", billing_offline=True,
    )
    return Settings(**{**values, **overrides})


async def test_hosted_pages_and_fake_webhooks_are_dev_only():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool,
                                 connect_args={"check_same_thread": False})
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=_staging(), engine=engine)
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        assert (await c.get("/fake-stripe/api/checkout/cs_fake_x")).status_code == 404
        assert (await c.get("/fake-stripe/invoices/in_fake_x")).status_code == 404
        unsigned = await c.post("/webhooks/stripe", json={"type": "invoice.paid", "data": {}})
        assert unsigned.status_code == 404
        # Even an event signed with this deployment's own fake secret: FakeStripe
        # never talks to the route outside dev/test, so whoever does is forging.
        fake = application.state.stripe
        payload = json.dumps({
            "type": "checkout.session.completed",
            "data": {"object": {"metadata": {"org_id": "org_x", "plan": "agency"}}},
        }).encode()
        for secret in ("whsec_fake_offline_only", fake.webhook_secret):
            signed = await c.post("/webhooks/stripe", content=payload,
                                  headers={"stripe-signature": sign_payload(payload, secret)})
            assert signed.status_code == 404, signed.text
            assert signed.json()["detail"] == "Stripe webhooks are off (offline billing)"
    await engine.dispose()


def test_fake_webhook_secret_is_derived_per_deployment():
    a, b = webhook_secret_for("secret-a"), webhook_secret_for("secret-b")
    assert a != b and a == webhook_secret_for("secret-a")
    assert "whsec_fake_offline_only" not in (a, b)


async def test_fake_secret_of_another_deployment_is_refused(client, app, session_user):
    payload = json.dumps({"type": "invoice.paid", "data": {"object": {}}}).encode()
    foreign = sign_payload(payload, webhook_secret_for("someone-elses-secret"))
    resp = await client.post("/webhooks/stripe", content=payload,
                             headers={"stripe-signature": foreign})
    assert resp.status_code == 400
    own = sign_payload(payload, app.state.stripe.webhook_secret)
    resp = await client.post("/webhooks/stripe", content=payload,
                             headers={"stripe-signature": own})
    assert resp.status_code == 200, resp.text


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"billing_offline": False}, "no billing configured"),
        ({"stripe_secret_key": "sk_live_x", "billing_offline": False},
         "FENCEPOST_STRIPE_WEBHOOK_SECRET is empty"),
        ({"stripe_secret_key": "sk_live_x"}, "pick one"),
    ],
)
def test_production_refuses_to_start_without_safe_billing(overrides, message):
    with pytest.raises(RuntimeError, match=message):
        create_app(settings=_staging(**overrides))


def test_startup_log_says_how_billing_runs(caplog):
    with caplog.at_level("INFO", logger="fencepost.billing"):
        create_app(settings=_staging())
        create_app(settings=_staging(
            billing_offline=False, stripe_secret_key="sk_live_x", stripe_webhook_secret="whsec_x"))
    lines = [r.getMessage() for r in caplog.records if r.name == "fencepost.billing"]
    assert any("OFFLINE (FENCEPOST_BILLING_OFFLINE=1)" in line for line in lines)
    assert any("live Stripe (webhooks need a valid Stripe signature)" in line for line in lines)


def _gateway_methods() -> set[str]:
    return {n for n, _ in inspect.getmembers(StripeGateway) if not n.startswith("_")}


def test_real_and_fake_implement_every_gateway_method():
    methods = _gateway_methods()
    assert {"create_portal_session", "update_subscription", "list_invoices",
            "preview_plan_change", "set_cancel_at_period_end"} <= methods
    for impl in (RealStripe, FakeStripe):
        for name in methods:
            assert callable(getattr(impl, name, None)), f"{impl.__name__}.{name}"
            want = list(inspect.signature(getattr(StripeGateway, name)).parameters)
            got = list(inspect.signature(getattr(impl, name)).parameters)
            assert got == want, f"{impl.__name__}.{name}: {got} != {want}"


class _Obj(dict):
    def to_dict(self):
        return dict(self)


class _StubStripe:
    """Records stripe-python calls; returns minimal Stripe-shaped objects."""

    class InvalidRequestError(Exception):
        pass

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        stub = self

        def rec(name, result):
            def call(*args, **kwargs):
                stub.calls.append((name, {"args": args, **kwargs}))
                return result(*args, **kwargs) if callable(result) else result
            return call

        sub = _Obj(id="sub_1", customer="cus_1", status="active", metadata={"plan": "starter"},
                   items={"data": [{"id": "si_1", "price": {"lookup_key":
                                                            "fencepost_starter_monthly"}}]})
        self.Price = type("P", (), {"list": staticmethod(rec("Price.list", lambda **kw: {
            "data": [{"id": f"price_{kw['lookup_keys'][0]}"}]}))})
        self.Customer = type("C", (), {"create": staticmethod(rec("Customer.create",
                                                                  {"id": "cus_1"}))})
        self.checkout = type("K", (), {"Session": type("S", (), {"create": staticmethod(
            rec("checkout.Session.create", {"url": "https://checkout.stripe.com/c/x"}))})})
        self.billing_portal = type("B", (), {"Session": type("S", (), {"create": staticmethod(
            rec("billing_portal.Session.create", {"url": "https://billing.stripe.com/p/x"}))})})
        self.Subscription = type("Su", (), {
            "list": staticmethod(rec("Subscription.list", {"data": [sub]})),
            "retrieve": staticmethod(rec("Subscription.retrieve", sub)),
            "modify": staticmethod(rec("Subscription.modify", sub)),
            "cancel": staticmethod(rec("Subscription.cancel", None)),
        })
        self.Invoice = type("I", (), {
            "list": staticmethod(rec("Invoice.list", {"data": [_Obj(
                id="in_1", number="A-1", created=1_760_000_000, status="paid", currency="eur",
                subtotal=1_900, total=2_280, amount_due=2_280, amount_paid=2_280,
                total_taxes=[{"amount": 380}], hosted_invoice_url="https://invoice.stripe.com/i/x",
                invoice_pdf="https://pay.stripe.com/invoice/x/pdf")]})),
            "create_preview": staticmethod(rec("Invoice.create_preview", _Obj(
                amount_due=3_600, currency="eur", period_end=1_762_000_000, total_taxes=[],
                lines={"data": [{"amount": -950, "parent": {"subscription_item_details":
                                                            {"proration": True}}},
                                {"amount": 3_950, "proration": True}]}))),
        })
        self.billing = type("Bi", (), {"MeterEvent": type("M", (), {"create": staticmethod(
            rec("billing.MeterEvent.create", None))})})
        self.Webhook = type("W", (), {"construct_event": staticmethod(
            rec("Webhook.construct_event", None))})

    def called(self, name):
        return [kw for n, kw in self.calls if n == name]


async def test_real_stripe_calls_with_lookup_keys():
    stub = _StubStripe()
    real = RealStripe("sk_test_stub", None, stripe_module=stub)

    url = await real.create_checkout_session("cus_1", "org_1", "growth", "https://s", "https://c")
    assert url == "https://checkout.stripe.com/c/x"
    session = stub.called("checkout.Session.create")[0]
    assert session["line_items"] == [{"price": "price_fencepost_growth_monthly", "quantity": 1},
                                     {"price": "price_fencepost_decisions_metered"}]
    assert session["subscription_data"]["metadata"] == {"org_id": "org_1", "plan": "growth"}
    assert session["tax_id_collection"] == {"enabled": True}

    portal = await real.create_portal_session("cus_1", "https://dash/billing", plan="agency")
    assert portal == "https://billing.stripe.com/p/x"
    flow = stub.called("billing_portal.Session.create")[0]["flow_data"]
    assert flow["type"] == "subscription_update_confirm"
    assert flow["subscription_update_confirm"]["items"] == [
        {"id": "si_1", "price": "price_fencepost_agency_monthly", "quantity": 1}]

    preview = await real.preview_plan_change("sub_1", "growth")
    assert (preview["credit_cents"], preview["charge_cents"]) == (950, 3_950)
    assert preview["amount_due_now_cents"] == 3_600 and preview["direction"] == "upgrade"

    await real.update_subscription("sub_1", "growth")
    modify = stub.called("Subscription.modify")[0]
    assert modify["items"] == [{"id": "si_1", "price": "price_fencepost_growth_monthly"}]
    assert modify["proration_behavior"] == "always_invoice"
    await real.set_cancel_at_period_end("sub_1", True)
    assert stub.called("Subscription.modify")[1]["cancel_at_period_end"] is True

    invoices = await real.list_invoices("cus_1")
    assert invoices[0]["tax_cents"] == 380 and invoices[0]["url"].startswith("https://invoice")

    with pytest.raises(ValueError):
        real.verify_webhook(b"{}", None)  # no webhook secret outside dev/test
    signed = RealStripe("sk_test_stub", "whsec_live", stripe_module=stub)
    assert signed.verify_webhook(b'{"type":"x"}', "t=1,v1=abc") == {"type": "x"}
    assert stub.called("Webhook.construct_event")[0]["args"][2] == "whsec_live"


# --------------------------------------------------------------------------
# Pure helpers
# --------------------------------------------------------------------------


def test_tax_treatment():
    assert plans.tax_treatment("AT", None).rate_pct == 20
    assert plans.tax_treatment("at", "ATU12345678").rate_pct == 20  # domestic: always VAT
    rc = plans.tax_treatment("DE", "DE 123 456 789")
    assert rc.rate_pct == 0 and rc.reverse_charge
    assert plans.tax_treatment("GR", "EL123456789").reverse_charge
    assert not plans.tax_treatment("GR", "GR123456789").reverse_charge  # Greece uses EL
    assert plans.tax_treatment("FR", None).rate_pct == 20
    assert plans.tax_treatment("CH", "CHE123").rate_pct == 0
    assert plans.tax_cents(7_900, 20) == 1_580
    assert plans.tax_cents(-950, 20) == -190
    assert plans.tax_cents(5, 20) == 1


def test_proration_and_periods():
    start, end = datetime(2026, 10, 1), datetime(2026, 11, 1)
    p = plans.proration("starter", "agency", start, end, start + (end - start) / 2)
    assert (p.credit_cents, p.charge_cents) == (1_450, 19_950)
    assert plans.proration("starter", "growth", start, end, end).net_cents == 0
    assert plans.add_month(datetime(2026, 1, 31)) == datetime(2026, 2, 28)
    assert plans.add_month(datetime(2028, 1, 31)) == datetime(2028, 2, 29)
    assert plans.add_month(datetime(2026, 12, 15)) == datetime(2027, 1, 15)
    assert plans.plan_for_lookup_key("fencepost_agency_monthly") == "agency"
    assert plans.plan_for_lookup_key("fencepost_scale_monthly") == "agency"  # legacy price
    assert plans.plan_for_lookup_key("fencepost_free_monthly") is None


def test_luhn_and_unbound_fake():
    assert luhn_valid("4242424242424242") and not luhn_valid("4242424242424241")
    err = FakeStripeError("x", code="y", status=418)
    assert err.to_dict() == {"error": {"type": "invalid_request_error", "code": "y",
                                       "message": "x"}}
