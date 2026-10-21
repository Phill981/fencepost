"""Trial / grace / suspension state machine, driven through FakeStripe."""

from datetime import timedelta

from sqlalchemy import select

from fencepost_control.db import utcnow
from fencepost_control.models import Org, Site
from fencepost_control.services.jobs import run_daily_tasks
from tests.conftest import INTERNAL


async def _get_org(app, org_id):
    async with app.state.sessionmaker() as s:
        return await s.get(Org, org_id)


async def _webhook(client, event_type, obj):
    resp = await client.post("/webhooks/stripe", json={"type": event_type, "data": {"object": obj}})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _run_daily(app, now=None):
    async with app.state.sessionmaker() as s:
        return await run_daily_tasks(
            s, app.state.stripe, app.state.emailer, app.state.notifier, now=now
        )


async def test_checkout_completed_activates_plan(client, app, session_user):
    org_id = session_user["org_id"]
    checkout = await client.post(
        f"/api/v1/orgs/{org_id}/billing/checkout", json={"plan": "starter"}
    )
    assert checkout.status_code == 200
    assert checkout.json()["checkout_url"].startswith(
        "http://localhost:5173/fake-stripe/checkout/cs_fake_"
    )
    customer = app.state.stripe.customers[0]["id"]

    await _webhook(
        client,
        "checkout.session.completed",
        {
            "customer": customer,
            "subscription": "sub_1",
            "metadata": {"org_id": org_id, "plan": "starter"},
        },
    )
    org = await _get_org(app, org_id)
    assert org.plan == "starter"
    assert org.trial_ends_at is None
    assert org.stripe_subscription_id == "sub_1"


async def test_payment_failed_starts_grace_then_suspends_and_402s(client, app, session_user, site):
    org_id = session_user["org_id"]
    secret = (await client.post(f"/api/v1/sites/{site['id']}/keys", json={"type": "live"})).json()[
        "secret"
    ]

    # subscribe
    await client.post(f"/api/v1/orgs/{org_id}/billing/checkout", json={"plan": "growth"})
    customer = app.state.stripe.customers[0]["id"]
    await _webhook(
        client,
        "checkout.session.completed",
        {
            "customer": customer,
            "subscription": "sub_2",
            "metadata": {"org_id": org_id, "plan": "growth"},
        },
    )

    # payment fails -> 7-day grace, still served
    await _webhook(client, "invoice.payment_failed", {"customer": customer})
    org = await _get_org(app, org_id)
    assert org.grace_until is not None
    ent = await client.get(
        "/internal/v1/entitlements", headers=INTERNAL | {"X-Fencepost-Key": secret}
    )
    assert ent.status_code == 200

    # grace over -> daily job suspends sites -> entitlements 402 -> SDK goes no-op
    await _run_daily(app, now=utcnow() + timedelta(days=8))
    async with app.state.sessionmaker() as s:
        statuses = (await s.scalars(select(Site.status).where(Site.org_id == org_id))).all()
    assert set(statuses) == {"suspended"}
    ent = await client.get(
        "/internal/v1/entitlements", headers=INTERNAL | {"X-Fencepost-Key": secret}
    )
    assert ent.status_code == 402
    assert ent.json()["status"] == "suspended"


async def test_subscription_deleted_downgrades_to_free(client, app, session_user):
    org_id = session_user["org_id"]
    await client.post(f"/api/v1/orgs/{org_id}/billing/checkout", json={"plan": "agency"})
    customer = app.state.stripe.customers[0]["id"]
    await _webhook(
        client,
        "checkout.session.completed",
        {
            "customer": customer,
            "subscription": "sub_3",
            "metadata": {"org_id": org_id, "plan": "agency"},
        },
    )
    await _webhook(client, "customer.subscription.deleted", {"customer": customer})
    org = await _get_org(app, org_id)
    assert org.plan == "free"
    assert org.stripe_subscription_id is None


async def test_trial_expiry_without_subscription_falls_back_to_free(app, client, session_user):
    org_id = session_user["org_id"]
    org = await _get_org(app, org_id)
    assert org.plan == "growth" and org.trial_ends_at is not None  # 14-day growth trial

    report = await _run_daily(app, now=utcnow() + timedelta(days=15))
    assert report["trials_expired"] == 1
    org = await _get_org(app, org_id)
    assert org.plan == "free"


async def test_daily_job_reports_metered_usage_to_stripe(client, app, session_user, site):
    org_id = session_user["org_id"]
    # attach a stripe customer
    await client.post(f"/api/v1/orgs/{org_id}/billing/checkout", json={"plan": "starter"})

    yesterday = (utcnow() - timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
    await client.post(
        "/internal/v1/usage",
        json=[
            {
                "site_id": site["id"],
                "hour": yesterday.isoformat(),
                "decisions": 1234,
                "fastpath": 1000,
                "blocked": 100,
                "limited": 50,
                "cached": 20,
            }
        ],
        headers=INTERNAL,
    )
    await _run_daily(app)
    assert app.state.stripe.usage_reports[-1]["decisions"] == 1234


async def test_spend_cap_suspends_when_overage_exceeds_cap(client, app, session_user, site):
    org_id = session_user["org_id"]
    cap = await client.put(
        f"/api/v1/orgs/{org_id}/billing/spend-cap", json={"spend_cap_cents": 100}
    )
    assert cap.status_code == 200

    # drive month-to-date decisions far beyond the growth trial quota (5M)
    hour = utcnow().replace(minute=0, second=0, microsecond=0)
    await client.post(
        "/internal/v1/usage",
        json=[{"site_id": site["id"], "hour": hour.isoformat(), "decisions": 6_000_000}],
        headers=INTERNAL,
    )
    report = await _run_daily(app)
    assert report["orgs_suspended"] == 1
    async with app.state.sessionmaker() as s:
        site_row = await s.get(Site, site["id"])
    assert site_row.status == "suspended"


async def test_billing_summary_shows_plan_and_overage(client, session_user):
    org_id = session_user["org_id"]
    resp = await client.get(f"/api/v1/orgs/{org_id}/billing")
    assert resp.status_code == 200
    body = resp.json()
    assert body["plan"] == "growth"
    assert body["included_decisions"] == 5_000_000
    assert body["overage_cents_month_to_date"] == 0


async def _subscribe(client, app, org_id, plan="growth", sub="sub_9"):
    await client.post(f"/api/v1/orgs/{org_id}/billing/checkout", json={"plan": plan})
    customer = app.state.stripe.customers[0]["id"]
    await _webhook(
        client,
        "checkout.session.completed",
        {"customer": customer, "subscription": sub, "metadata": {"org_id": org_id, "plan": plan}},
    )
    return customer


def _billing_mails(app, needle):
    return [m for m in app.state.emailer.sent if needle in m["subject"]]


async def test_payment_failed_emails_owner_and_invoice_paid_clears_grace(
    client, app, session_user, site
):
    org_id = session_user["org_id"]
    customer = await _subscribe(client, app, org_id)

    await _webhook(
        client,
        "invoice.payment_failed",
        {
            "customer": customer,
            "amount_due": 7900,
            "currency": "eur",
            "hosted_invoice_url": "https://invoice.stripe.local/i/1",
        },
    )
    org = await _get_org(app, org_id)
    (failed,) = _billing_mails(app, "Payment failed")
    assert failed["to"] == "owner@example.com"
    assert org.grace_until.strftime("%-d %b %Y") in failed["subject"]
    assert "€79.00" in failed["body"] and "https://invoice.stripe.local/i/1" in failed["body"]

    # grace over -> suspended; then the invoice is paid -> active again, receipt sent
    await _run_daily(app, now=utcnow() + timedelta(days=8))
    result = await _webhook(
        client,
        "invoice.paid",
        {
            "customer": customer,
            "amount_paid": 7900,
            "currency": "eur",
            "number": "FP-1",
            "period_start": 1789000000,
            "period_end": 1791600000,
        },
    )
    assert "payment recovered" in result["result"]
    org = await _get_org(app, org_id)
    assert org.grace_until is None
    async with app.state.sessionmaker() as s:
        assert (await s.get(Site, site["id"])).status == "active"
    (paid,) = _billing_mails(app, "Payment received")
    assert paid["subject"] == f"Payment received: €79.00 for {org.name}"
    assert "FP-1" in paid["body"] and "payment problem is resolved" in paid["body"]


async def test_zero_invoice_paid_sends_nothing(client, app, session_user):
    customer = await _subscribe(client, app, session_user["org_id"])
    result = await _webhook(client, "invoice.paid", {"customer": customer, "amount_paid": 0})
    assert "invoice paid for" in result["result"]
    assert _billing_mails(app, "Payment received") == []


async def test_trial_ending_email_goes_out_once(client, app, session_user):
    org = await _get_org(app, session_user["org_id"])
    before_end = org.trial_ends_at - timedelta(days=2)

    report = await _run_daily(app, now=org.trial_ends_at - timedelta(days=5))
    assert report["trial_notices"] == 0
    report = await _run_daily(app, now=before_end)
    assert report["trial_notices"] == 1
    report = await _run_daily(app, now=before_end + timedelta(hours=12))
    assert report["trial_notices"] == 0

    (mail,) = _billing_mails(app, "trial")
    assert mail["to"] == "owner@example.com"
    assert mail["subject"].endswith("ends in 2 days")
    assert "Free plan" in mail["body"]
