"""AI visibility: AI search/agent crawler activity as a growth signal.

Dashboard-compat style (mounted under /api/v1, open-dashboard aware):

- ``GET /visibility?range=`` → ``{range, buckets, totals, families, routes,
  blockedButValuable, referrals, referralsNote?, demo?}`` — see
  services/visibility.py. Live from ClickHouse; deterministic demo fallback when
  ClickHouse is absent or errors — never 500s. The live path never invents
  referral numbers: ``referrals`` is a list of sample-weighted visits per AI
  assistant host (``[]`` when nothing matched), or ``null`` + ``referralsNote``
  when the events table lacks the referer_host column (an un-migrated
  ClickHouse) or the referral query failed. ``totals.aiReferrals`` sums them.
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import DashCtx, _catalog, _policy_doc, _serve, dash_ctx
from fencepost_control.api.deps import get_db
from fencepost_control.services import visibility as vis

router = APIRouter(tags=["visibility"])

RangeKey = Literal["1h", "24h", "7d", "30d"]


@router.get("/visibility")
async def visibility_view(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    policy_doc = await _policy_doc(db, ctx)
    return await _serve(
        request,
        lambda ch: vis.visibility_live(ch, ctx.site_id, range_, catalog, policy_doc),
        lambda: vis.visibility_demo(range_, catalog, policy_doc),
    )
