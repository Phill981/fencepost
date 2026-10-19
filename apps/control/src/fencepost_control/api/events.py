"""Events query: proxies ClickHouse when FENCEPOST_CLICKHOUSE_URL is set,
otherwise returns deterministic demo data flagged "demo": true."""

import hashlib
import random
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db, get_site_checked
from fencepost_control.db import utcnow
from fencepost_control.services.clickhouse import (
    ClickHouse,
    ClickHouseError,
    format_ch_datetime,
    parse_ch_datetime,
)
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
                "verified": fam in ("gptbot", "googlebot"),
                "score": rng.randrange(0, 100),
                "mode": "monitor",
                "status": 200,
                "ip_prefix": f"203.0.113.{rng.randrange(0, 256, 8)}/24",
                "ua_hash": str(rng.getrandbits(64)),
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

    # The shared client turns URL userinfo into basic auth and raises
    # ClickHouseError on any non-200; filters travel as query parameters.
    ch = ClickHouse(clickhouse_url, client=getattr(request.app.state, "clickhouse_client", None))
    conds = ["site_id = {site:String}", "ts >= {from:DateTime}", "ts <= {to:DateTime}"]
    params = {"site": site_id, "from": format_ch_datetime(start_n), "to": format_ch_datetime(end_n)}
    for col, val in (("family", family), ("verdict", verdict), ("route", route)):
        if val:
            conds.append(f"{col} = {{{col}:String}}")
            params[col] = val
    sql = (
        "SELECT request_id, site_id, ts, family, verified, score, verdict, mode, route, status, "
        f"ip_prefix, ua_hash, latency_us FROM events WHERE {' AND '.join(conds)} "
        f"ORDER BY ts DESC LIMIT {limit} FORMAT JSON"
    )
    try:
        rows = await ch.rows(sql, params)
    except ClickHouseError as exc:
        raise HTTPException(status_code=502, detail="ClickHouse query failed") from exc
    # Stored rows never carry a raw IP or User-Agent (see 001_events.sql):
    # the API exposes the /24 or /48 prefix and the UA hash, nothing more.
    events = [
        {
            "id": row["request_id"],
            "site_id": row["site_id"],
            "at": parse_ch_datetime(str(row["ts"])).isoformat(),
            "family": row["family"],
            "verified": bool(int(row["verified"])),
            "score": int(row["score"]),
            "verdict": row["verdict"],
            "mode": row["mode"],
            "route": row["route"],
            "status": int(row["status"]),
            "ip_prefix": row["ip_prefix"],
            "ua_hash": str(row["ua_hash"]),
            "latency_ms": round(int(row["latency_us"]) / 1000, 2),
        }
        for row in rows
    ]
    return {"demo": False, "events": events}
