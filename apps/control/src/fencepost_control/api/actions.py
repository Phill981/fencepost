"""One-click action links from low-confidence emails.

``GET /actions/low-confidence?token=<signed>`` verifies the itsdangerous token
(7-day expiry) and applies the block/allow through the same ``family_actions``
override mechanism as the Blocked view, then renders a tiny self-contained
confirmation page (house colors, no external assets).
"""

import html

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import get_db
from fencepost_control.models import Site
from fencepost_control.services.lowconf import read_action_token
from fencepost_control.services.overrides import (
    OVERRIDE_ACTIONS,
    UnknownFamilyError,
    apply_family_action,
)

router = APIRouter(tags=["actions"])

_PAGE = """<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fencepost</title>
<style>
  body {{ margin: 0; background: #f6f4ef; color: #2a2722;
         font: 15px/1.5 ui-sans-serif, system-ui, sans-serif;
         display: flex; min-height: 100vh; align-items: center; justify-content: center; }}
  .card {{ background: #edeae2; border: 1px solid #d8d3c7; border-radius: 4px;
          padding: 28px 32px; max-width: 460px; margin: 16px; }}
  .mark {{ width: 14px; height: 14px; background: #6b7f6a; border-radius: 3px;
          display: inline-block; vertical-align: -2px; margin-right: 8px; }}
  h1 {{ font-size: 17px; margin: 0 0 10px; }}
  p {{ margin: 8px 0; color: #4c463d; }}
  code {{ font-family: ui-monospace, monospace; font-size: 13px; background: #ffffff;
         border: 1px solid #d8d3c7; border-radius: 3px; padding: 1px 5px; }}
  .ok {{ color: #6b7f6a; }} .err {{ color: #8a3b3b; }}
</style>
</head>
<body>
<div class="card">
<h1><span class="mark"></span>{title}</h1>
{body}
</div>
</body>
</html>"""


def _page(title: str, body: str, status: int = 200, lang: str = "en") -> HTMLResponse:
    """``title`` and ``body`` are HTML: callers escape everything they interpolate."""
    return HTMLResponse(_PAGE.format(title=title, body=body, lang=lang), status_code=status)


@router.get("/actions/low-confidence", response_class=HTMLResponse)
async def low_confidence_action(
    request: Request,
    token: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    settings = request.app.state.settings
    payload = read_action_token(settings.secret_key, token)
    if payload is None:
        return _page(
            "Link expired or invalid",
            "<p class='err'>This action link is no longer valid (links expire after "
            "7 days and cannot be altered). Use the dashboard's Blocked screen instead.</p>",
            status=400,
        )

    family = str(payload.get("family", ""))
    action = str(payload.get("action", ""))
    site_id = str(payload.get("site", ""))
    if action not in OVERRIDE_ACTIONS:
        return _page(
            "Unknown action",
            f"<p class='err'>Action <code>{html.escape(action)}</code> is not supported.</p>",
            status=400,
        )
    site = await db.scalar(select(Site).where(Site.id == site_id))
    if site is None:
        return _page(
            "Site not found",
            "<p class='err'>The site this link was issued for no longer exists.</p>",
            status=404,
        )

    try:
        result = await apply_family_action(
            db, site, family, action, actor="low-confidence-link", via="email-link"
        )
    except UnknownFamilyError:
        return _page(
            "Unknown family",
            f"<p class='err'>Family <code>{html.escape(family)}</code> is not in the "
            "bot catalog any more.</p>",
            status=422,
        )

    verb = {"allow": "allowed", "block": "blocked", "limit": "limited"}.get(
        action, "cleared for"
    )
    return _page(
        f"{verb.capitalize()}: {html.escape(result['family'])}",
        f"<p><code>{html.escape(result['family'])}</code> is now "
        f"<strong class='{'err' if action == 'block' else 'ok'}'>{verb}</strong> "
        f"site-wide on <strong>{html.escape(site.name)}</strong> "
        f"(policy v{result['version']}).</p>"
        "<p>The decision API applies this within about 60 seconds. You can review "
        "or clear the override on the dashboard's Blocked screen.</p>",
    )
