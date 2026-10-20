"""Bot-free analytics export: GET /api/v1/export/human-traffic.

Per route and per hour/day: human requests, automated requests, automated
share, the automated breakdown and the top automated families, so a customer
can compare Fencepost's human counts with their analytics' pageviews.

- ``range``: 1h | 24h | 7d | 30d (default 7d)
- ``granularity``: hour | day (default day; day needs range >= 24h → else 422)
- ``format``: json | csv (default json). CSV has a stable header
  (services.export.CSV_COLUMNS) and downloads as an attachment.
- ``methods``: get | all (default get: GET requests, the closest server-side
  analogue of a pageview)
- ``site``: optional site id (auth-checked by dash_ctx, like every dashboard API)

Read-only. Demo payload (``"demo": true`` in JSON, ``X-Fencepost-Demo: 1``
on both formats) when ClickHouse is unset or fails; never 500s.
"""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import DashCtx, _catalog, _clickhouse, dash_ctx
from fencepost_control.api.deps import get_db, require_feature
from fencepost_control.db import utcnow
from fencepost_control.services.export import (
    ExportParamError,
    ExportQuery,
    demo_human_traffic,
    export_window,
    human_traffic,
    to_csv,
)

log = logging.getLogger("fencepost.export")

router = APIRouter(tags=["export"])

DEMO_HEADER = "X-Fencepost-Demo"


@router.get("/export/human-traffic")
async def human_traffic_export(
    request: Request,
    range_: Literal["1h", "24h", "7d", "30d"] = Query("7d", alias="range"),
    granularity: Literal["hour", "day"] = Query("day"),
    format_: Literal["json", "csv"] = Query("json", alias="format"),
    methods: Literal["get", "all"] = Query("get"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    require_feature(ctx.org, "analytics_export")
    q = ExportQuery(range_key=range_, granularity=granularity, methods=methods)
    now = utcnow()
    try:
        export_window(q, now)  # validate before touching ClickHouse
    except ExportParamError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    body = None
    ch = _clickhouse(request)
    if ch is not None:
        try:
            catalog = await _catalog(db)
            body = await human_traffic(ch, ctx.site_id, q, catalog, now)
        except Exception:
            log.warning("human-traffic export: ClickHouse failed; serving demo", exc_info=True)
    if body is None:
        body = demo_human_traffic(q, ctx.site_id, now)
    body["site"] = ctx.site_id
    body["generatedAt"] = now.replace(microsecond=0).isoformat() + "Z"

    headers = {"Cache-Control": "no-store"}
    if body.get("demo"):
        headers[DEMO_HEADER] = "1"
    if format_ == "csv":
        filename = f"fencepost-human-traffic-{ctx.site_id}-{range_}-{granularity}.csv"
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        return Response(to_csv(body), media_type="text/csv; charset=utf-8", headers=headers)
    return JSONResponse(body, headers=headers)
