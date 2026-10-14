"""Per-site usage from usage_hourly."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db, get_site_checked
from fencepost_control.schemas import UsageRowOut
from fencepost_control.services.usage import site_usage

router = APIRouter(tags=["usage"])


@router.get("/sites/{site_id}/usage", response_model=list[UsageRowOut])
async def get_usage(
    site_id: str,
    start: datetime | None = Query(default=None, alias="from"),
    end: datetime | None = Query(default=None, alias="to"),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await get_site_checked(db, actor, site_id)
    return await site_usage(db, site_id, start, end)
