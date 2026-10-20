"""Agency / multi-site portfolio API: GET /api/v1/portfolio.

Every site of the actor's org(s) in one payload (mgmt token → its org;
session user → every org they belong to). Open-dashboard lab mode shows all
sites of the first org (the org owning the oldest active site).

ClickHouse is hit with three grouped queries regardless of site count; when it
is unset or errors the response is the deterministic demo (``demo: true``).
Never 500s on stats.
"""

import logging

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import RangeKey, _catalog, _regional_clickhouse
from fencepost_control.api.deps import get_actor, get_db, require_feature
from fencepost_control.models import Membership, Org, Site
from fencepost_control.services import portfolio as pf

log = logging.getLogger("fencepost.portfolio")

router = APIRouter(tags=["portfolio"])


async def portfolio_sites(request: Request, db: AsyncSession) -> list[Site]:
    """The sites this caller may see, oldest first."""
    if request.app.state.settings.open_dashboard:
        first = await db.scalar(
            select(Site).where(Site.status == "active").order_by(Site.created_at, Site.id).limit(1)
        )
        if first is None:
            return []
        org_ids = [first.org_id]
    else:
        actor = await get_actor(request, db)
        if actor.mgmt_org_id:
            org_ids = [actor.mgmt_org_id]
        else:
            org_ids = list(
                (
                    await db.scalars(
                        select(Membership.org_id).where(Membership.user_id == actor.user.id)
                    )
                ).all()
            )
    if not org_ids:
        return []
    return list(
        (
            await db.scalars(
                select(Site).where(Site.org_id.in_(org_ids)).order_by(Site.created_at, Site.id)
            )
        ).all()
    )


@router.get("/portfolio")
async def portfolio(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    db: AsyncSession = Depends(get_db),
):
    sites = await portfolio_sites(request, db)
    # The portfolio is an Agency feature: every org the caller sees must have it
    # (a member of a free org and an agency org sees the gate for the free one).
    for org_id in dict.fromkeys(s.org_id for s in sites):
        require_feature(await db.get(Org, org_id), "portfolio")
    infos = await pf.site_infos(db, sites)
    # Sites may live in different data regions: each region's store is asked
    # only about its own sites and the rows are merged here (aggregates only).
    ch = _regional_clickhouse(request, db)
    if ch is not None and infos:
        try:
            catalog = await _catalog(db)
            return await pf.portfolio_live(ch, infos, range_, catalog)
        except Exception:
            log.warning("portfolio query failed; serving demo payload", exc_info=True)
    return pf.portfolio_demo(infos, range_)
