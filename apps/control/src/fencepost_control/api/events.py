"""Events query: proxies ClickHouse when FENCEPOST_CLICKHOUSE_URL is set,
otherwise returns deterministic demo data flagged "demo": true."""

import hashlib
import random
from datetime import datetime, timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db, get_site_checked
from fencepost_control.db import utcnow
from fencepost_control.services.regions import site_region

router = APIRouter(tags=["events"])

DEMO_FAMILIES = ["gptbot", "claudebot", "perplexitybot", "ccbot", "bytespider", "googlebot"]
DEMO_VERDICTS = ["allow", "limit", "cache", "block"]
DEMO_ROUTES = ["/", "/blog/*", "/api/*", "/docs/*", "/pricing"]


def _demo_events(
    site_id: str,
    family: str | None,
    verdict: str | None,
    route: str | None,
    start: datetime,
    end: datetime,
    limit: int,
) -> list[dict]:
    """Deterministic pseudo-events so the dashboard works standalone."""
    seed = hashlib.sha256(f"{site_id}|{family}|{verdict}|{route}".encode()).hexdigest()
    rng = random.Random(seed)
    span = max(int((end - start).total_seconds()), 1)
    events = []
    for i in range(limit):
        fam = family or rng.choice(DEMO_FAMILIES)
        ver = verdict or rng.choice(DEMO_VERDICTS)
        rt = route or rng.choice(DEMO_ROUTES)
        at = start + timedelta(seconds=rng.randrange(span))
        events.append(
            {
                "id": f"evt_demo_{seed[:8]}_{i}",
                "site_id": site_id,
                "at": at.isoformat(),
                "family": fam,
                "verdict": ver,
                "route": rt,
                "ua": f"{fam}/1.0 (+https://example.com/bot)",
                "ip": f"203.0.113.{rng.randrange(256)}",
                "latency_ms": rng.randrange(1, 9),
            }
        )
    events.sort(key=lambda e: e["at"], reverse=True)
    return events


@router.get("/sites/{site_id}/events")
async def query_events(
    site_id: str,
    request: Request,
    family: str | None = None,
    verdict: str | None = None,
    route: str | None = None,
    start: datetime | None = Query(default=None, alias="from"),
    end: datetime | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=500),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id)
    now = utcnow()
    start_n = (start.replace(tzinfo=None) if start else now - timedelta(hours=24))
    end_n = (end.replace(tzinfo=None) if end else now)

    # Only the store of the site's data region; none configured → demo rows.
    clickhouse_url = request.app.state.settings.clickhouse_urls().get(site_region(site))
    if not clickhouse_url:
        return {
            "demo": True,
            "events": _demo_events(site_id, family, verdict, route, start_n, end_n, limit),
        }

    conds = [f"site_id = '{site_id}'"]
    conds.append(f"at >= toDateTime('{start_n:%Y-%m-%d %H:%M:%S}')")
    conds.append(f"at <= toDateTime('{end_n:%Y-%m-%d %H:%M:%S}')")
    for col, val in (("family", family), ("verdict", verdict), ("route", route)):
        if val:
            if "'" in val or "\\" in val:
                raise HTTPException(status_code=400, detail=f"Invalid {col} filter")
            conds.append(f"{col} = '{val}'")
    sql = (
        "SELECT id, site_id, at, family, verdict, route, ua, ip, latency_ms FROM events "
        f"WHERE {' AND '.join(conds)} ORDER BY at DESC LIMIT {limit} FORMAT JSON"
    )
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(clickhouse_url, content=sql)
        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail="ClickHouse query failed")
        data = resp.json()
    return {"demo": False, "events": data.get("data", [])}
