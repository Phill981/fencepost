"""Saved Traffic views: named, validated filter query strings per site.

The stored ``query`` is canonical: only known Traffic filter keys, each at
most once, every value validated by the same parser GET /api/v1/traffic uses
(so a saved view can never hold a filter the API would reject), serialized in
a fixed key order. Paging (``cursor``/``limit``), ``site`` and ``range`` are
deliberately not part of a view: the range is the dashboard's global picker.
"""

from urllib.parse import parse_qsl, urlencode

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.models import SavedFilter
from fencepost_control.services.dashboard_stats import parse_traffic_query

NAME_MAX = 60
PER_SITE_MAX = 50
QUERY_MAX = 2000

#: Every key a saved view may carry, in canonical order. ``flag`` is the
#: dashboard's client-side review-flag filter (flags live in the browser).
FILTER_KEYS = (
    "family", "verdict", "cls", "route", "country", "asn", "q",
    "from", "to", "score_min", "score_max", "flag", "sort", "dir",
)
_INT_KEYS = ("score_min", "score_max")


class SavedFilterError(ValueError):
    """A client error; ``status`` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def clean_name(name: str) -> str:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise SavedFilterError("name must not be empty")
    if len(cleaned) > NAME_MAX:
        raise SavedFilterError(f"name is limited to {NAME_MAX} characters")
    return cleaned


def canonical_query(query: str) -> str:
    """Validate a Traffic filter query string and return its canonical form."""
    raw = (query or "").strip().lstrip("?")
    if len(raw) > QUERY_MAX:
        raise SavedFilterError(f"query is limited to {QUERY_MAX} characters")
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=bool(raw))
    except ValueError as exc:
        raise SavedFilterError("query is not a valid query string") from exc
    values: dict[str, str] = {}
    for key, value in pairs:
        if key not in FILTER_KEYS:
            raise SavedFilterError(f"unknown filter key {key!r}")
        if key in values:
            raise SavedFilterError(f"filter key {key!r} given twice")
        if value.strip():
            values[key] = value.strip()
    if len(values.get("flag", "")) > 40:
        raise SavedFilterError("flag is limited to 40 characters")
    ints: dict[str, int] = {}
    for key in _INT_KEYS:
        if key in values:
            try:
                ints[key] = int(values[key])
            except ValueError as exc:
                raise SavedFilterError(f"{key} must be an integer") from exc
    try:
        parse_traffic_query(
            family=values.get("family"), verdict=values.get("verdict"),
            route=values.get("route"), country=values.get("country"),
            asn=values.get("asn"), cls=values.get("cls"), q=values.get("q"),
            from_=values.get("from"), to=values.get("to"),
            score_min=ints.get("score_min"), score_max=ints.get("score_max"),
            sort=values.get("sort"), dir_=values.get("dir"),
        )
    except ValueError as exc:
        raise SavedFilterError(str(exc)) from exc
    return urlencode([(k, values[k]) for k in FILTER_KEYS if k in values])


def to_out(row: SavedFilter) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "query": row.query,
        "createdBy": row.created_by,
        "createdAt": row.created_at.replace(microsecond=0).isoformat() + "Z",
    }


async def list_for_site(db: AsyncSession, site_id: str) -> list[SavedFilter]:
    rows = await db.scalars(
        select(SavedFilter)
        .where(SavedFilter.site_id == site_id)
        .order_by(func.lower(SavedFilter.name), SavedFilter.id)
    )
    return list(rows.all())


async def create(
    db: AsyncSession, site_id: str, name: str, query: str, created_by: str | None
) -> SavedFilter:
    cleaned = clean_name(name)
    canonical = canonical_query(query)
    count = await db.scalar(
        select(func.count()).select_from(SavedFilter).where(SavedFilter.site_id == site_id)
    )
    if (count or 0) >= PER_SITE_MAX:
        raise SavedFilterError(f"a site can keep at most {PER_SITE_MAX} saved views", 409)
    clash = await db.scalar(
        select(SavedFilter.id).where(
            SavedFilter.site_id == site_id, func.lower(SavedFilter.name) == cleaned.lower()
        )
    )
    if clash is not None:
        raise SavedFilterError(f"a saved view named {cleaned!r} already exists", 409)
    row = SavedFilter(site_id=site_id, name=cleaned, query=canonical, created_by=created_by)
    db.add(row)
    await db.flush()
    return row
