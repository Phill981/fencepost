"""Pay-per-crawl (beta): the crawl ledger view for the dashboard.

Dashboard-compat style (mounted under /api/v1, open-dashboard aware):

- ``GET /monetize?range=`` → ``{range, beta: true, settlement: "not_live",
  pricing, protocol, perFamily, totals, demo?, note?}`` — see
  services/crawl_ledger.py. Live from the ClickHouse ``crawl_ledger`` table,
  sample-weighted; a deterministic demo (``demo: true``) when ClickHouse is
  absent, errors, or has no ledger table yet. Never 500s. Nothing is settled:
  revenue is what WOULD be billed.
"""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import DashCtx, _catalog, _clickhouse, _policy_doc, dash_ctx
from fencepost_control.api.deps import get_db, require_feature
from fencepost_control.services import crawl_ledger as ledger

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
