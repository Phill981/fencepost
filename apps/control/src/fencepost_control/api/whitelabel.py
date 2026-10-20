"""White-label client reports for agencies (mounted under /api/v1).

- ``GET /whitelabel``  → the org's branding + effective values, plan gating and
  contrast info. ``PUT /whitelabel`` ``{displayName, logoUrl, accentColor,
  footerText, hideBadge}`` replaces it (null/"" clears a field). Both need the
  admin role (owners and mgmt tokens qualify). The org is the one of the
  selected site (``?site=``, dashboard-compat like /benchmarks/consent); lab
  mode (FENCEPOST_OPEN_DASHBOARD=1) is unauthenticated like the rest.
  Invalid values → 422 ``{"detail", "errors": {field: message}}``; saving
  branding or fetching a report below the agency plan → 402 (plan gate).
- ``GET /whitelabel/report?sites=a,b&range=7d|30d`` → a self-contained,
  printable HTML document. Any member of the sites' org may fetch it. Every
  site must be visible to the caller (otherwise 404 — existence is not
  revealed) and all must belong to one org (400). Lab mode: sites of the lab
  org only.

The report is NOT the public report: it contains exact request counts and top
routes (see services/whitelabel.py), which is why it is authenticated,
org-scoped and ``Cache-Control: private, no-store``.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import DashCtx, _catalog, _regional_clickhouse, dash_ctx
from fencepost_control.api.deps import get_actor, get_db, org_role, require_feature, require_org
from fencepost_control.db import utcnow
from fencepost_control.models import Org, OrgBranding, Site
from fencepost_control.services import whitelabel as svc
from fencepost_control.services.clickhouse import window_for
from fencepost_control.services.security import audit

log = logging.getLogger("fencepost.whitelabel")

router = APIRouter(tags=["whitelabel"])

_REPORT_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": svc.REPORT_CSP,
}


def _branding(row: OrgBranding | None) -> svc.Branding:
    if row is None:
        return svc.Branding()
    return svc.Branding(
        display_name=row.display_name,
        logo_url=row.logo_url,
        accent_color=row.accent_color,
        footer_text=row.footer_text,
        hide_badge=bool(row.hide_badge),
    )


async def _admin_org(request: Request, db: AsyncSession, ctx: DashCtx) -> Org:
    if ctx.org is None:
        raise HTTPException(status_code=404, detail="No organization for this account")
    if not request.app.state.settings.open_dashboard:
        actor = await get_actor(request, db)
        await require_org(db, actor, ctx.org.id, min_role="admin")
    return ctx.org


@router.get("/whitelabel")
async def get_whitelabel(
    request: Request, ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)
):
    org = await _admin_org(request, db, ctx)
    row = await db.get(OrgBranding, org.id)
    return svc.branding_out(_branding(row), org.plan, org.name)


@router.put("/whitelabel")
async def put_whitelabel(
    body: dict,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    org = await _admin_org(request, db, ctx)
    require_feature(org, "white_label")
    try:
        branding = svc.validate_branding(body, org.plan)
    except svc.BrandingError as exc:
        return JSONResponse(
            {"detail": "Invalid branding", "errors": exc.errors}, status_code=422
        )
    except svc.PlanRequired as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
    row = await db.get(OrgBranding, org.id)
    if row is None:
        row = OrgBranding(org_id=org.id)
        db.add(row)
    row.display_name = branding.display_name
    row.logo_url = branding.logo_url
    row.accent_color = branding.accent_color
    row.footer_text = branding.footer_text
    row.hide_badge = branding.hide_badge
    row.updated_by = ctx.actor_label
    row.updated_at = utcnow()
    audit(db, org.id, ctx.actor_label, "org.branding", org.id, {
        "displayName": branding.display_name, "logoUrl": branding.logo_url,
        "accentColor": branding.accent_color, "footerText": branding.footer_text,
        "hideBadge": branding.hide_badge,
    })
    await db.commit()
    return svc.branding_out(branding, org.plan, org.name)


# --------------------------------------------------------------------------
# Client report
# --------------------------------------------------------------------------

def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Site not found")


async def _report_sites(request: Request, db: AsyncSession, ids: list[str]) -> list[Site]:
    """The requested sites, each visible to the caller, all in one org."""
    sites: list[Site] = []
    if request.app.state.settings.open_dashboard:
        first = await db.scalar(
            select(Site).where(Site.status == "active").order_by(Site.created_at, Site.id).limit(1)
        )
        for sid in ids:
            site = await db.get(Site, sid)
            if site is None or first is None or site.org_id != first.org_id:
                raise _not_found()
            sites.append(site)
        return sites
    actor = await get_actor(request, db)
    roles: dict[str, bool] = {}
    for sid in ids:
        site = await db.get(Site, sid)
        if site is None:
            raise _not_found()
        if site.org_id not in roles:
            try:
                await org_role(db, actor, site.org_id)
                roles[site.org_id] = True
            except HTTPException:
                roles[site.org_id] = False
        if not roles[site.org_id]:
            raise _not_found()  # another org's site: same answer as a missing one
        sites.append(site)
    if len({s.org_id for s in sites}) > 1:
        raise HTTPException(status_code=400, detail="All sites must belong to one organization")
    return sites


@router.get("/whitelabel/report", response_class=HTMLResponse)
async def client_report(
    request: Request,
    sites: str = Query(..., description="Comma-separated site ids"),
    range_: str = Query("7d", alias="range", pattern="^(7d|30d)$"),
    db: AsyncSession = Depends(get_db),
):
    ids = list(dict.fromkeys(s.strip() for s in sites.split(",") if s.strip()))
    if not ids:
        raise HTTPException(status_code=422, detail="Pick at least one site")
    if len(ids) > svc.MAX_REPORT_SITES:
        raise HTTPException(status_code=422, detail=f"At most {svc.MAX_REPORT_SITES} sites")
    picked = await _report_sites(request, db, ids)
    org = await db.get(Org, picked[0].org_id)
    require_feature(org, "white_label")
    branding = _branding(await db.get(OrgBranding, org.id))

    ch = _regional_clickhouse(request, db)  # the picked sites may span data regions
    if ch is None:
        return HTMLResponse(svc.unavailable_report_html(), status_code=503,
                            headers={**_REPORT_HEADERS, "Retry-After": "60"})
    now = utcnow()
    win = window_for(range_, now=now)
    try:
        catalog = await _catalog(db)
        rows, route_rows = await svc.fetch_report_rows(ch, [s.id for s in picked], win)
    except Exception:
        log.warning("client report query failed", exc_info=True)
        return HTMLResponse(svc.unavailable_report_html(), status_code=503,
                            headers={**_REPORT_HEADERS, "Retry-After": "60"})
    win_to = min(win.end, now)
    sections = [
        svc.site_section(
            svc.ReportSite(id=s.id, name=s.name, domains=list(s.domains or [])),
            rows.get(s.id, []), route_rows.get(s.id, []), catalog,
            range_key=range_, win_from=win.start, win_to=win_to, now=now,
        )
        for s in picked
    ]
    html = svc.render_client_report(
        branding=branding, org_name=org.name, plan=org.plan, sections=sections,
        range_key=range_, win_from=win.start, win_to=win_to, now=now,
    )
    return HTMLResponse(html, headers=_REPORT_HEADERS)
