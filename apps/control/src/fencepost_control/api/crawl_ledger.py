"""Pay-per-crawl (beta): the crawl ledger view for the dashboard.

Dashboard-compat style (mounted under /api/v1, open-dashboard aware):

- ``GET /monetize?range=`` → ``{range, beta: true, settlement: "not_live",
  pricing, protocol, perFamily, totals, demo?, note?}`` — see
  services/crawl_ledger.py. Live from the ClickHouse ``crawl_ledger`` table,
  sample-weighted; a deterministic demo (``demo: true``) when ClickHouse is
  absent, errors, or has no ledger table yet. Never 500s. Nothing is settled:
  revenue is what WOULD be billed.
- ``GET /monetize/statements…`` → monthly statements per crawler operator
  with receipts, CSV and PDF exports (stage 0, see below).
"""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import DashCtx, _catalog, _clickhouse, _policy_doc, dash_ctx
from fencepost_control.api.deps import get_db, require_feature
from fencepost_control.db import utcnow
from fencepost_control.services import crawl_ledger as ledger
from fencepost_control.services import crawl_statements as statements_svc
from fencepost_control.services.statement_pdf import render_statement_pdf

log = logging.getLogger(__name__)

router = APIRouter(tags=["monetize"])

RangeKey = Literal["1h", "24h", "7d", "30d"]


@router.get("/monetize")
async def monetize(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    require_feature(ctx.org, "pay_per_crawl")
    catalog = await _catalog(db)
    policy_doc = await _policy_doc(db, ctx)
    try:
        return await ledger.monetize_view(
            _clickhouse(request), ctx.site_id, range_, catalog, policy_doc
        )
    except Exception:  # pragma: no cover — monetize_view already degrades to demo
        log.exception("monetize view failed")
        return ledger.monetize_demo(range_, catalog, policy_doc)


# --------------------------------------------------------------------------
# Stage 0 statements: per crawler operator and month, with receipts
# --------------------------------------------------------------------------
#
# - ``GET /monetize/statements?month=YYYY-MM`` → services/crawl_statements
#   ``build_statements`` (default: the current month)
# - ``GET /monetize/statements/{month}/{operator}?offset=&limit=`` → that
#   operator's statement and one page of its receipts (oldest first)
# - ``GET /monetize/statements/{month}/{operator}/export?format=csv|pdf&lang=``
#   → every receipt as CSV (streamed), or the PDF statement
#
# Statements are evidence, so unlike /monetize they never fall back to demo
# numbers when the configured ledger store fails: that is a 503. Only a setup
# without any ClickHouse (dev, tests) gets the deterministic demo, flagged
# ``demo: true`` / ``X-Fencepost-Demo: 1`` and watermarked in the PDF.

DEMO_HEADER = "X-Fencepost-Demo"


def _month_param(month: str, now) -> str:
    try:
        return statements_svc.check_month(month, now)
    except statements_svc.StatementParamError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _operator_param(operator: str) -> str:
    try:
        return statements_svc.check_operator(operator)
    except statements_svc.StatementParamError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _unavailable(exc: statements_svc.StatementUnavailable) -> HTTPException:
    log.warning("pay-per-crawl statement unavailable: %s", exc)
    return HTTPException(status_code=503, detail=f"statement unavailable: {exc}")


async def _statements(request: Request, ctx: DashCtx, db: AsyncSession, month: str):
    """(statements view, ClickHouse or None for the demo)."""
    catalog = await _catalog(db)
    ch = _clickhouse(request)
    now = utcnow()
    if ch is None:
        rows = statements_svc.demo_rows()
        return statements_svc.build_statements(rows, catalog, month, now, demo=True), None, catalog
    try:
        rows = await statements_svc.statement_rows(ch, ctx.site_id, month)
    except statements_svc.StatementUnavailable as exc:
        raise _unavailable(exc) from exc
    return statements_svc.build_statements(rows, catalog, month, now), ch, catalog


def _statement_head(view: dict) -> dict:
    return {k: v for k, v in view.items() if k not in ("operators", "notBillable", "totals")}


@router.get("/monetize/statements")
async def statements(
    request: Request,
    month: str | None = Query(None),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    require_feature(ctx.org, "pay_per_crawl")
    now = utcnow()
    month = _month_param(month or statements_svc.month_key(now), now)
    view, _, _ = await _statements(request, ctx, db, month)
    return JSONResponse(view, headers={"Cache-Control": "no-store"})


@router.get("/monetize/statements/{month}/{operator}")
async def statement_detail(
    request: Request,
    month: str,
    operator: str,
    offset: int = Query(0, ge=0, le=10_000_000),
    limit: int = Query(statements_svc.DEFAULT_PAGE, ge=1, le=statements_svc.MAX_PAGE),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    require_feature(ctx.org, "pay_per_crawl")
    month = _month_param(month, utcnow())
    operator = _operator_param(operator)
    view, ch, catalog = await _statements(request, ctx, db, month)
    op = statements_svc.find_operator(view, operator)
    if op is None:
        raise HTTPException(status_code=404, detail="no statement for this operator and month")
    if ch is None:
        raw = statements_svc.demo_receipts(ctx.site_id, month, operator, offset, limit)
    else:
        try:
            raw = await statements_svc.receipts_page(
                ch, ctx.site_id, month, operator, offset, limit
            )
        except statements_svc.StatementUnavailable as exc:
            raise _unavailable(exc) from exc
    return JSONResponse({
        **_statement_head(view),
        "statement": op,
        "receipts": [statements_svc.receipt_row(r, catalog) for r in raw],
        "receiptCount": op["requests"],
        "offset": offset,
        "limit": limit,
    }, headers={"Cache-Control": "no-store"})


async def _receipt_stream(ch, site_id: str, month: str, operator: str):
    if ch is None:
        for row in statements_svc.demo_receipts(site_id, month, operator):
            yield row
        return
    async for row in statements_svc.iter_receipts(ch, site_id, month, operator):
        yield row


@router.get("/monetize/statements/{month}/{operator}/export")
async def statement_export(
    request: Request,
    month: str,
    operator: str,
    format_: Literal["csv", "pdf"] = Query("csv", alias="format"),
    lang: Literal["en", "de"] = Query("en"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    require_feature(ctx.org, "pay_per_crawl")
    now = utcnow()
    month = _month_param(month, now)
    operator = _operator_param(operator)
    view, ch, catalog = await _statements(request, ctx, db, month)
    op = statements_svc.find_operator(view, operator)
    if op is None:
        raise HTTPException(status_code=404, detail="no statement for this operator and month")
    site_id = ctx.site_id
    stem = f"fencepost-pay-per-crawl-{site_id}-{month}-{operator}"
    headers = {"Cache-Control": "no-store"}
    if view.get("demo"):
        headers[DEMO_HEADER] = "1"
        stem += "-demo"

    stream = _receipt_stream(ch, site_id, month, operator)
    if format_ == "csv":
        # Pull the first page before answering, so a failing store is a 503
        # and not a truncated download.
        try:
            first = await anext(stream, None)
        except statements_svc.StatementUnavailable as exc:
            raise _unavailable(exc) from exc

        async def body():
            yield statements_svc.csv_header()
            if first is None:
                return
            for row in (first,):
                yield statements_svc.csv_line(
                    statements_svc.receipt_row(row, catalog), operator, site_id
                )
            async for row in stream:
                yield statements_svc.csv_line(
                    statements_svc.receipt_row(row, catalog), operator, site_id
                )

        headers["Content-Disposition"] = f'attachment; filename="{stem}.csv"'
        return StreamingResponse(body(), media_type="text/csv; charset=utf-8", headers=headers)

    digest = statements_svc.ReceiptDigest()
    shown: list[dict] = []
    try:
        async for row in stream:
            digest.add(str(row["receipt_id"]))
            if len(shown) < statements_svc.PDF_RECEIPTS:
                shown.append(statements_svc.receipt_row(row, catalog))
    except statements_svc.StatementUnavailable as exc:
        raise _unavailable(exc) from exc
    pdf = render_statement_pdf(
        statements=view, operator=op, receipts=shown, receipt_count=digest.count,
        digest=digest.hexdigest(), site_name=ctx.site.name if ctx.site else site_id,
        site_id=site_id, generated_at=now, lang=lang,
    )
    headers["Content-Disposition"] = f'attachment; filename="{stem}.pdf"'
    return Response(pdf, media_type="application/pdf", headers=headers)
