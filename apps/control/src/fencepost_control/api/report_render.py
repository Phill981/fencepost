"""Link previews for the public bot report (no auth; mounted without a prefix).

- ``GET /r/{token}``           → small HTML page: OpenGraph/Twitter tags for
  crawlers + a JS redirect to the SPA (``/r/{token}?view=1``) for browsers.
- ``GET /r/{token}/card.svg``  → the og:image summary card.

Same not-found rules as ``GET /public/report/{token}`` (api/report.py
``resolve_share``): unknown, malformed, revoked and suspended-site tokens all
get one identical 404 body without any OpenGraph data, ``Cache-Control:
no-store``. Live shares answer ``Cache-Control: public, max-age=300`` like the
JSON and share its 5-minute in-process aggregate cache. ClickHouse absent or
failing → 503 (never demo numbers), like the JSON.

The share URL stays ``{site_url}/r/{token}`` (the website; ``dashboard_url``
when website and product share one origin): its web server
(sim/nginx.conf in the lab) proxies ``/r/*`` here unless ``?view=1`` is set.
Approach, data rules and the SVG-vs-PNG decision: services/report_render.py.
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import get_db
from fencepost_control.api.report import CACHE_TTL_S, load_report, resolve_share
from fencepost_control.services import report_render as render

router = APIRouter(tags=["report"])

_BASE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": render.PREVIEW_CSP,
}
_LIVE = {**_BASE_HEADERS, "Cache-Control": f"public, max-age={CACHE_TTL_S}"}
_NO_STORE = {**_BASE_HEADERS, "Cache-Control": "no-store"}
_UNAVAILABLE = {**_NO_STORE, "Retry-After": "60"}
_SVG_CSP = "default-src 'none'; style-src 'unsafe-inline'"


def _share_url(request: Request, token: str) -> str:
    return f"{request.app.state.settings.public_site_url}/r/{token}"


@router.api_route("/r/{token}", methods=["GET", "HEAD"], response_class=HTMLResponse)
async def report_preview(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    found = await resolve_share(db, token)
    if found is None:
        return HTMLResponse(render.not_found_html(), status_code=404, headers=_NO_STORE)
    report = await load_report(request, db, *found)
    if report is None:
        return HTMLResponse(render.unavailable_html(), status_code=503, headers=_UNAVAILABLE)
    url = _share_url(request, token)
    return HTMLResponse(render.preview_html(report, url, f"{url}/card.png"), headers=_LIVE)


@router.api_route("/r/{token}/card.png", methods=["GET", "HEAD"])
async def report_card_png(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    """The og:image the big unfurlers render (they ignore SVG)."""
    found = await resolve_share(db, token)
    if found is None:
        return Response("Not Found", status_code=404, media_type="text/plain",
                        headers=_NO_STORE)
    report = await load_report(request, db, *found)
    if report is None:
        return Response("Report temporarily unavailable", status_code=503,
                        media_type="text/plain", headers=_UNAVAILABLE)
    return Response(
        render.card_png(report),
        media_type="image/png",
        headers={**_LIVE, "Access-Control-Allow-Origin": "*"},
    )


@router.api_route("/r/{token}/card.svg", methods=["GET", "HEAD"])
async def report_card(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    found = await resolve_share(db, token)
    if found is None:
        return Response("Not Found", status_code=404, media_type="text/plain",
                        headers=_NO_STORE)
    report = await load_report(request, db, *found)
    if report is None:
        return Response("Report temporarily unavailable", status_code=503,
                        media_type="text/plain", headers=_UNAVAILABLE)
    return Response(
        render.card_svg(report),
        media_type="image/svg+xml",
        headers={**_LIVE, "Content-Security-Policy": _SVG_CSP,
                 "Access-Control-Allow-Origin": "*"},
    )
