"""Prometheus-compatible metrics, so customers can pull Fencepost into Grafana.

The exposition format is a handful of lines of text, so it is rendered by hand
rather than pulling in a client library: fewer dependencies in the control
plane, and the output stays obvious.

Counters come from the authoritative stores — per-site decision and block
totals from ``usage_hourly`` in Postgres, ingested events from ClickHouse —
and are cached briefly so a scrape every few seconds cannot turn into a
database load problem.
"""

from __future__ import annotations

import hmac
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import get_db
from fencepost_control.config import DEV_ENVIRONMENTS
from fencepost_control.models import Site, UsageHourly

router = APIRouter(tags=["metrics"])

#: Scrapes are cheap but frequent; serve the same numbers for this long.
CACHE_SECONDS = 30.0

#: Process start, for the uptime gauge.
_STARTED_AT = time.time()


@dataclass
class _Cache:
    at: float = 0.0
    body: str = ""
    lock: Any = field(default=None)


_cache = _Cache()


def _escape(value: str) -> str:
    """Escape a Prometheus label value."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render(
    per_site: list[tuple[str, str, int, int]],
    sites_total: int,
    events_last_hour: int | None,
    uptime_seconds: float,
) -> str:
    """Render the exposition text.

    ``per_site`` is (site_id, site_name, decisions, blocked). ``events_last_hour``
    is None when ClickHouse is not configured — the metric is then omitted
    rather than reported as zero, which would read as "no traffic".
    """
    lines: list[str] = []

    lines.append("# HELP fencepost_decisions_total Decisions evaluated for a site.")
    lines.append("# TYPE fencepost_decisions_total counter")
    for site_id, name, decisions, _ in per_site:
        labels = f'site="{_escape(site_id)}",name="{_escape(name)}"'
        lines.append(f"fencepost_decisions_total{{{labels}}} {decisions}")

    lines.append("# HELP fencepost_blocked_total Requests blocked for a site.")
    lines.append("# TYPE fencepost_blocked_total counter")
    for site_id, name, _, blocked in per_site:
        labels = f'site="{_escape(site_id)}",name="{_escape(name)}"'
        lines.append(f"fencepost_blocked_total{{{labels}}} {blocked}")

    lines.append("# HELP fencepost_sites_total Sites configured in this control plane.")
    lines.append("# TYPE fencepost_sites_total gauge")
    lines.append(f"fencepost_sites_total {sites_total}")

    if events_last_hour is not None:
        lines.append("# HELP fencepost_events_ingested_total Events stored in the last hour.")
        lines.append("# TYPE fencepost_events_ingested_total gauge")
        lines.append(f"fencepost_events_ingested_total {events_last_hour}")

    lines.append("# HELP fencepost_control_uptime_seconds Control-plane process uptime.")
    lines.append("# TYPE fencepost_control_uptime_seconds gauge")
    lines.append(f"fencepost_control_uptime_seconds {uptime_seconds:.0f}")

    return "\n".join(lines) + "\n"


async def _per_site(session: AsyncSession) -> list[tuple[str, str, int, int]]:
    rows = (
        await session.execute(
            select(
                Site.id,
                Site.name,
                func.coalesce(func.sum(UsageHourly.decisions), 0),
                func.coalesce(func.sum(UsageHourly.blocked), 0),
            )
            .select_from(Site)
            .outerjoin(UsageHourly, UsageHourly.site_id == Site.id)
            .group_by(Site.id, Site.name)
            .order_by(Site.id)
        )
    ).all()
    return [(r[0], r[1] or r[0], int(r[2]), int(r[3])) for r in rows]


async def _events_last_hour(request: Request) -> int | None:
    """Count events stored in the last hour, summed over every data region's
    store (a count, not data, so summing across regions is fine); None when
    no ClickHouse is configured or any store fails."""
    injected = getattr(request.app.state, "clickhouse", None)
    if injected is not None:
        stores = [injected]
    else:
        from fencepost_control.api.dashboard import _clickhouses  # local import: avoids a cycle

        stores = list(_clickhouses(request).values())
    if not stores:
        return None
    total = 0
    try:
        for ch in stores:
            # Deliberately a ROW count: this is pipeline health ("events stored"),
            # not traffic volume, so sampled allows count once each.
            rows = await ch.rows(
                "SELECT count() AS c FROM events WHERE ts >= now() - INTERVAL 1 HOUR FORMAT JSON"
            )
            total += int(rows[0]["c"]) if rows else 0
    except Exception:
        return None
    return total


@router.get("/metrics")
async def metrics(
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> Response:
    settings = request.app.state.settings
    if not settings.metrics_enabled:
        raise HTTPException(status_code=404, detail="metrics disabled")

    # Open without a token only in dev/test; production refuses to start
    # without one (main.py) and this keeps a mis-wired app closed anyway.
    if settings.metrics_token or settings.environment not in DEV_ENVIRONMENTS:
        auth = request.headers.get("authorization", "")
        presented = auth[7:] if auth.lower().startswith("bearer ") else ""
        expected = settings.metrics_token or ""
        if not expected or not hmac.compare_digest(presented.encode(), expected.encode()):
            raise HTTPException(status_code=401, detail="metrics token required")

    now = time.time()
    if _cache.body and now - _cache.at < CACHE_SECONDS:
        return Response(_cache.body, media_type="text/plain; version=0.0.4")

    per_site = await _per_site(session)
    body = render(
        per_site=per_site,
        sites_total=len(per_site),
        events_last_hour=await _events_last_hour(request),
        uptime_seconds=now - _STARTED_AT,
    )
    _cache.at, _cache.body = now, body
    return Response(body, media_type="text/plain; version=0.0.4")
