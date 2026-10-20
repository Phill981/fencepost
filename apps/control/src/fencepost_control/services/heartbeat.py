"""SDK heartbeat: when an installation last reported, and whether that is stale.

Two sources, the later wins:

* ``api_keys.last_seen_at`` — the entitlements lookup behind ``GET /v1/license``
  (SDK start and every 6 h).
* ``sites.sdk_last_seen_at`` — decide records every authenticated SDK call
  (``/v1/decide``, ``/v1/events``, ``/v1/tables``) per site and flushes the
  latest time to ``POST /internal/v1/heartbeats`` about once a minute.

An installation that serves no traffic makes no decide or event calls, so an
idle site turns ``stale`` too: the state says "not reported", not "broken".
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.models import ApiKey, Site

#: No report for longer than this and the installation shows as stale.
STALE_AFTER = timedelta(minutes=10)


def heartbeat_state(last_seen: datetime | None, now: datetime) -> str:
    """``ok`` (connected), ``stale`` (silent > 10 min) or ``never`` (never seen)."""
    if last_seen is None:
        return "never"
    return "ok" if now - last_seen <= STALE_AFTER else "stale"


def _naive_utc(ts: datetime) -> datetime:
    return ts.astimezone(UTC).replace(tzinfo=None) if ts.tzinfo else ts


async def record_heartbeats(
    db: AsyncSession, seen: list[tuple[str, datetime]], now: datetime
) -> int:
    """Move each known site's ``sdk_last_seen_at`` forward; never backwards and
    never past ``now``. Unknown site ids are ignored. Returns sites updated."""
    latest: dict[str, datetime] = {}
    for site_id, ts in seen:
        at = min(_naive_utc(ts), now)
        if site_id not in latest or at > latest[site_id]:
            latest[site_id] = at
    if not latest:
        return 0
    sites = (await db.scalars(select(Site).where(Site.id.in_(latest)))).all()
    updated = 0
    for site in sites:
        at = latest[site.id]
        if site.sdk_last_seen_at is None or at > site.sdk_last_seen_at:
            site.sdk_last_seen_at = at
            updated += 1
    return updated


async def last_seen_by_site(db: AsyncSession, sites: list[Site]) -> dict[str, datetime]:
    """The later of the site's heartbeat and its newest key use, per site id."""
    ids = [s.id for s in sites]
    out = {s.id: s.sdk_last_seen_at for s in sites if s.sdk_last_seen_at is not None}
    if ids:
        rows = await db.execute(
            select(ApiKey.site_id, func.max(ApiKey.last_seen_at))
            .where(ApiKey.site_id.in_(ids))
            .group_by(ApiKey.site_id)
        )
        for site_id, key_seen in rows.all():
            if key_seen is not None and (site_id not in out or key_seen > out[site_id]):
                out[site_id] = key_seen
    return out
