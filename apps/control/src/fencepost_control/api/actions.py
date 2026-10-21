"""One-click action links from low-confidence emails.

``GET /actions/low-confidence?token=<signed>`` verifies the itsdangerous token
(7-day expiry) and only shows what the link would do, with a button; the
``POST`` of that form applies the block/allow through the same
``family_actions`` override mechanism as the Blocked view. A GET never changes
the policy: mail scanners and link previews open every link in an email.
Both render a tiny self-contained page (house colors, no external assets).
"""

import html
from urllib.parse import parse_qs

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


def _invalid() -> HTMLResponse:
    return _page(
        "Link expired or invalid",
        "<p class='err'>This action link is no longer valid (links expire after "
        "7 days and cannot be altered). Use the dashboard's Blocked screen instead.</p>",
        status=400,
    )


async def _resolve(db: AsyncSession, settings, token: str):
    """(payload, site) for a valid token, or the error page to show instead."""
    payload = read_action_token(settings.secret_key, token) if token else None
    if payload is None:
        return None, _invalid()
    action = str(payload.get("action", ""))
    if action not in OVERRIDE_ACTIONS:
        return None, _page(
            "Unknown action",
            f"<p class='err'>Action <code>{html.escape(action)}</code> is not supported.</p>",
            status=400,
        )
    site = await db.scalar(select(Site).where(Site.id == str(payload.get("site", ""))))
    if site is None:
        return None, _page(
            "Site not found",
            "<p class='err'>The site this link was issued for no longer exists.</p>",
            status=404,
        )
    return (payload, site), None


_VERB = {"allow": "allowed", "block": "blocked", "limit": "limited"}


@router.get("/actions/low-confidence", response_class=HTMLResponse)
async def low_confidence_confirm(
    request: Request,
    token: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    found, error = await _resolve(db, request.app.state.settings, token)
    if error is not None:
        return error
    payload, site = found
    action = str(payload["action"])
    fam = html.escape(str(payload.get("family", "")))
    verb = _VERB.get(action, "cleared for")
    button = {"allow": "Allow", "block": "Block", "limit": "Limit"}.get(action, "Clear")
    return _page(
        f"{button} {fam}?",
        f"<p>This sets a site-wide override: <code>{fam}</code> will be "
        f"<strong class='{'err' if action == 'block' else 'ok'}'>{verb}</strong> on "
        f"<strong>{html.escape(site.name)}</strong>.</p>"
        "<form method='post' action='/actions/low-confidence'>"
        f"<input type='hidden' name='token' value='{html.escape(token, quote=True)}'>"
        f"<p><button type='submit'>{button} {fam}</button></p></form>",
    )


@router.post("/actions/low-confidence", response_class=HTMLResponse)
async def low_confidence_action(request: Request, db: AsyncSession = Depends(get_db)):
    # A plain urlencoded form, parsed by hand (no python-multipart dependency).
    try:
        form = parse_qs((await request.body()).decode("utf-8"))
    except UnicodeDecodeError:
        form = {}
    token = (form.get("token") or [""])[0]
    found, error = await _resolve(db, request.app.state.settings, token)
    if error is not None:
        return error
    payload, site = found
    family = str(payload.get("family", ""))
    action = str(payload["action"])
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

    verb = _VERB.get(action, "cleared for")
    return _page(
        f"{verb.capitalize()}: {html.escape(result['family'])}",
        f"<p><code>{html.escape(result['family'])}</code> is now "
        f"<strong class='{'err' if action == 'block' else 'ok'}'>{verb}</strong> "
        f"site-wide on <strong>{html.escape(site.name)}</strong> "
        f"(policy v{result['version']}).</p>"
        "<p>The decision API applies this within about 60 seconds. You can review "
        "or clear the override on the dashboard's Blocked screen.</p>",
    )
