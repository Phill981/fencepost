"""The API behind the fake hosted Stripe pages (dashboard SPA, /fake-stripe/…).

Stands in for Stripe's own servers while FakeStripe is the gateway: the
Checkout Session / portal session id in the path is the only credential, as
with Stripe's hosted pages. Every route answers 404 unless FakeStripe is the
gateway AND the environment is dev/test (FakeStripe.hosted_pages), so a
deployment with real keys, or a production one that forgot them, never
serves a pay-with-a-test-card page.
"""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from fencepost_control.api.billing import gateway_for
from fencepost_control.schemas import (
    FakeAuthenticateIn,
    FakeCardUpdateIn,
    FakeCheckoutPayIn,
    FakePlanIn,
)
from fencepost_control.services.fake_stripe import FakeStripe, FakeStripeError

router = APIRouter(prefix="/fake-stripe", tags=["fake-stripe"])


def _fake(request: Request) -> FakeStripe:
    gateway = gateway_for(request)
    if not isinstance(gateway, FakeStripe) or not gateway.hosted_pages:
        raise HTTPException(status_code=404, detail="Not found")
    return gateway


async def _run(coro):
    try:
        return await coro
    except FakeStripeError as exc:
        return JSONResponse(status_code=exc.status, content=exc.to_dict())


# -- Checkout ---------------------------------------------------------------


@router.get("/api/checkout/{session_id}")
async def checkout_view(session_id: str, request: Request):
    return await _run(_fake(request).checkout_view(session_id))


@router.post("/api/checkout/{session_id}/pay")
async def checkout_pay(session_id: str, body: FakeCheckoutPayIn, request: Request):
    return await _run(_fake(request).checkout_pay(session_id, body.model_dump()))


@router.post("/api/checkout/{session_id}/authenticate")
async def checkout_authenticate(session_id: str, body: FakeAuthenticateIn, request: Request):
    return await _run(_fake(request).checkout_authenticate(session_id, body.approve))


# -- Customer Portal ----------------------------------------------------------


@router.get("/api/portal/{portal_id}")
async def portal_view(portal_id: str, request: Request):
    return await _run(_fake(request).portal_view(portal_id))


@router.post("/api/portal/{portal_id}/preview")
async def portal_preview(portal_id: str, body: FakePlanIn, request: Request):
    return await _run(_fake(request).portal_preview(portal_id, body.plan))


@router.post("/api/portal/{portal_id}/plan")
async def portal_change_plan(portal_id: str, body: FakePlanIn, request: Request):
    return await _run(_fake(request).portal_change_plan(portal_id, body.plan))


@router.post("/api/portal/{portal_id}/cancel")
async def portal_cancel(portal_id: str, request: Request):
    return await _run(_fake(request).portal_set_cancel(portal_id, True))


@router.post("/api/portal/{portal_id}/resume")
async def portal_resume(portal_id: str, request: Request):
    return await _run(_fake(request).portal_set_cancel(portal_id, False))


@router.post("/api/portal/{portal_id}/payment-method")
async def portal_payment_method(portal_id: str, body: FakeCardUpdateIn, request: Request):
    return await _run(_fake(request).portal_update_card(portal_id, body.model_dump()))


@router.post("/api/portal/{portal_id}/authenticate")
async def portal_authenticate(portal_id: str, body: FakeAuthenticateIn, request: Request):
    return await _run(_fake(request).portal_authenticate(portal_id, body.approve))


@router.post("/api/portal/{portal_id}/invoices/{invoice_id}/pay")
async def portal_pay_invoice(portal_id: str, invoice_id: str, request: Request):
    return await _run(_fake(request).portal_pay_invoice(portal_id, invoice_id))


@router.post("/api/portal/{portal_id}/test/advance-period")
async def portal_advance_period(portal_id: str, request: Request):
    """TEST MODE tool: end the current billing period now (like a Stripe test clock)."""
    return await _run(_fake(request).portal_advance_period(portal_id))


# -- Invoice document -----------------------------------------------------------


@router.get("/invoices/{invoice_id}", response_class=HTMLResponse)
async def invoice_document(invoice_id: str, request: Request):
    try:
        doc = await _fake(request).invoice_document(invoice_id)
    except FakeStripeError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    return HTMLResponse(
        doc,
        headers={
            "Content-Disposition": f'inline; filename="fencepost-test-invoice-{invoice_id}.html"',
            "X-Robots-Tag": "noindex",
        },
    )
