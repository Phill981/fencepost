"""usage_hourly upserts and aggregates."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.models import Org, Site, UsageHourly
from fencepost_control.schemas import UsageCounterIn

COUNTER_FIELDS = ("decisions", "fastpath", "blocked", "limited", "cached")


def _floor_hour(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt.replace(minute=0, second=0, microsecond=0)


async def upsert_usage(session: AsyncSession, counters: list[UsageCounterIn]) -> int:
    """Merge batched counters into usage_hourly (adds increments). Returns rows touched."""
    touched = 0
    for c in counters:
        hour = _floor_hour(c.hour)
        row = await session.get(UsageHourly, (c.site_id, hour))
        if row is None:
            row = UsageHourly(site_id=c.site_id, hour=hour)
            session.add(row)
        for f in COUNTER_FIELDS:
            setattr(row, f, (getattr(row, f) or 0) + getattr(c, f))
        touched += 1
    return touched


async def site_usage(
    session: AsyncSession, site_id: str, start: datetime | None, end: datetime | None
) -> list[UsageHourly]:
    q = select(UsageHourly).where(UsageHourly.site_id == site_id)
    if start:
        q = q.where(UsageHourly.hour >= _floor_hour(start))
    if end:
        q = q.where(UsageHourly.hour <= _floor_hour(end))
    q = q.order_by(UsageHourly.hour)
    return list((await session.scalars(q)).all())


async def org_decisions_between(
    session: AsyncSession, org_id: str, start: datetime, end: datetime
) -> int:
    q = (
        select(func.coalesce(func.sum(UsageHourly.decisions), 0))
        .join(Site, Site.id == UsageHourly.site_id)
        .where(Site.org_id == org_id, UsageHourly.hour >= start, UsageHourly.hour < end)
    )
    return int(await session.scalar(q) or 0)


async def org_decisions_month_to_date(session: AsyncSession, org: Org, now: datetime) -> int:
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return await org_decisions_between(session, org.id, month_start, now + timedelta(hours=1))
