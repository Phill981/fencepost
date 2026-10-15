"""Data regions: which analytics store a site's events live in, and when it may change.

A site's ``data_region`` ("eu" by default, "us" opt-in) is the single source of
truth for where its events are stored. The control plane hands it to the
decision API through the entitlements endpoint, decide signs it into the
site's license JWT and routes every event batch to that region's ClickHouse /
Kafka topic (services/decide/internal/events/region.go), and every read in
this app goes to that region's ClickHouse (services/clickhouse.py
``RegionalClickHouse`` / ``api/dashboard._clickhouse``).

Immutability
------------
A site's region may change only while nothing has been stored under the old
one. Concretely, :func:`region_lock_reason` refuses a change when either

* any of the site's API keys has been seen by the decision API
  (``ApiKey.last_seen_at``): a license JWT carrying the current region exists
  and stays valid for up to 24 h, so events would keep flowing to the old
  region after the change; or
* any configured regional store holds events for the site (history would be
  split across two regions), or a store cannot be asked (fail closed).

Moving an existing site's history between regions ("move") is out of scope:
create a new site in the other region instead.
"""

from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.models import ApiKey, Site

DEFAULT_REGION = "eu"
#: Every region the platform knows, default first.
REGIONS: tuple[str, ...] = ("eu", "us")


@dataclass(frozen=True)
class RegionInfo:
    id: str
    label: str
    location: str


REGION_INFO: dict[str, RegionInfo] = {
    "eu": RegionInfo("eu", "EU", "Germany / Finland"),
    "us": RegionInfo("us", "US", "United States"),
}


def normalize_region(value: str | None) -> str:
    """Canonical region name ('' / None → the default region)."""
    v = (value or "").strip().lower()
    return v or DEFAULT_REGION


def site_region(site: Site | None) -> str:
    return normalize_region(site.data_region if site is not None else None)


def in_region(region: str | None) -> list:
    """SQL filter for the sites of one data region (None → every site).

    Background jobs run once per region with that region's ClickHouse, so a
    site is only ever scanned against its own store.
    """
    if region is None:
        return []
    region = normalize_region(region)
    if region == DEFAULT_REGION:
        return [
            or_(Site.data_region == region, Site.data_region.is_(None), Site.data_region == "")
        ]
    return [Site.data_region == region]


def is_known(region: str) -> bool:
    return normalize_region(region) in REGIONS


class RegionError(ValueError):
    """A region change was refused; ``status`` is the HTTP status to answer."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


LOCK_LICENSED = (
    "The data region is fixed: the site's SDK key has already been used, so a "
    "license naming this region exists and events may already be stored there."
)
LOCK_EVENTS = (
    "The data region is fixed: events for this site are already stored in its "
    "region. Changing it would split the site's history across two regions."
)
LOCK_UNKNOWN = (
    "The data region cannot be changed right now: the analytics store could not "
    "confirm the site has no stored events. Try again later."
)


async def site_has_events(ch, site_id: str) -> bool:
    """True when ``ch`` stores any event row for the site."""
    rows = await ch.rows(
        "SELECT 1 AS present FROM events WHERE site_id = {site:String} LIMIT 1 FORMAT JSON",
        {"site": site_id},
    )
    return bool(rows)


async def region_lock_reason(db: AsyncSession, site: Site, clients: dict) -> str | None:
    """Why this site's region can no longer change, or None while it still may.

    ``clients`` maps region → ClickHouse for every configured store; all of
    them are asked (events could only be in the site's own region, but a
    legacy single-store deployment stored everything in one place).
    """
    seen = await db.scalar(
        select(ApiKey.id)
        .where(ApiKey.site_id == site.id, ApiKey.last_seen_at.is_not(None))
        .limit(1)
    )
    if seen is not None:
        return LOCK_LICENSED
    for ch in clients.values():
        try:
            if await site_has_events(ch, site.id):
                return LOCK_EVENTS
        except Exception:
            return LOCK_UNKNOWN
    return None


def check_target(region: str, clients: dict) -> str:
    """Validate a requested region; returns it normalised or raises RegionError.

    When this deployment has analytics stores configured, the target must be
    one of them: a site must never be pointed at a region nobody stores (its
    events would be dropped). A deployment without any store (dev, demo)
    accepts every known region.
    """
    target = normalize_region(region)
    if target not in REGIONS:
        raise RegionError(
            f"Unknown data region '{region}'. Choose one of: {', '.join(REGIONS)}.", 422
        )
    if clients and target not in clients:
        raise RegionError(
            f"The {REGION_INFO[target].label} region is not available on this deployment "
            "(no analytics store is configured for it).",
            422,
        )
    return target


async def change_site_region(db: AsyncSession, site: Site, region: str, clients: dict) -> bool:
    """Apply a region change under the immutability rule. True when it changed.

    Setting the current region again is always a no-op success.
    """
    target = check_target(region, clients)
    if target == site_region(site):
        return False
    reason = await region_lock_reason(db, site, clients)
    if reason is not None:
        raise RegionError(reason, 409)
    site.data_region = target
    return True
