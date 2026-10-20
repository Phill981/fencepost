"""Slack: signed one-click link buttons and Slack App interactivity.

``GET  /slack/action?token=…``  confirmation page for a webhook URL button
``POST /slack/action``          applies it (form field ``token``) — a POST so
                                link unfurlers / prefetchers never trigger it
``POST /slack/interactions``    Slack App "Request URL" for button clicks

Both paths end in :func:`apply_family_action` (new policy version + audit
log). The site and family always come from an itsdangerous-signed token minted
when the alert was sent, never from free-form Slack fields, so a crafted
payload cannot point an action at another site or family.
"""

import html
import json
import logging
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.actions import _page
from fencepost_control.api.deps import get_db
from fencepost_control.config import Settings
from fencepost_control.models import Site
from fencepost_control.services.alert_config import owner_of_site
from fencepost_control.services.locale import pick
from fencepost_control.services.overrides import UnknownFamilyError, apply_family_action
from fencepost_control.services.slack import (
    ACTION_ID_PREFIX,
    escape_mrkdwn,
    read_button_value,
    read_link_token,
    result_message,
    verify_slack_signature,
)

log = logging.getLogger("fencepost.slack")

router = APIRouter(tags=["slack"])

_VERB = {"block": "Blocked", "allow": "Allowed"}


# --------------------------------------------------------------------------
# Webhook URL buttons (no Slack app needed)
# --------------------------------------------------------------------------

def _invalid_link() -> HTMLResponse:
    return _page(
        "Link expired or invalid",
        "<p class='err'>This Slack action link is no longer valid (links expire after "
        "7 days and cannot be altered). Use the dashboard's Blocked screen instead.</p>",
        status=400,
    )


@router.get("/slack/action", response_class=HTMLResponse)
async def slack_link_confirm(
    request: Request, token: str = Query(...), db: AsyncSession = Depends(get_db)
):
    settings: Settings = request.app.state.settings
    data = read_link_token(settings.secret_key, token)
    if data is None:
        return _invalid_link()
    site = await db.scalar(select(Site).where(Site.id == data["site"]))
    if site is None:
        return _page("Site not found", "<p class='err'>That site no longer exists.</p>", 404)
    fam = html.escape(data["family"])
    verb = data["action"]
    return _page(
        f"{verb.capitalize()} {fam}?",
        f"<p>This sets a site-wide override: <code>{fam}</code> will be "
        f"<strong class='{'err' if verb == 'block' else 'ok'}'>{verb}ed</strong> on "
        f"<strong>{html.escape(site.name)}</strong>.</p>"
        "<form method='post' action='/slack/action'>"
        f"<input type='hidden' name='token' value='{html.escape(token, quote=True)}'>"
        f"<p><button type='submit'>{verb.capitalize()} {fam}</button></p></form>",
    )


@router.post("/slack/action", response_class=HTMLResponse)
async def slack_link_apply(request: Request, db: AsyncSession = Depends(get_db)):
    settings: Settings = request.app.state.settings
    # Parsed by hand: a plain urlencoded form, no python-multipart dependency.
    try:
        form = parse_qs((await request.body()).decode("utf-8"))
    except UnicodeDecodeError:
        form = {}
    token = (form.get("token") or [""])[0]
    data = read_link_token(settings.secret_key, token) if token else None
    if data is None:
        return _invalid_link()
    site = await db.scalar(select(Site).where(Site.id == data["site"]))
    if site is None:
        return _page("Site not found", "<p class='err'>That site no longer exists.</p>", 404)
    try:
        result = await apply_family_action(
            db, site, data["family"], data["action"], actor="slack-link", via="slack-link"
        )
    except UnknownFamilyError:
        return _page(
            "Unknown family",
            f"<p class='err'>Family <code>{html.escape(data['family'])}</code> is not in "
            "the bot catalog any more.</p>",
            status=422,
        )
    fam = html.escape(result["family"])
    verb = _VERB[data["action"]].lower()
    return _page(
        f"{verb.capitalize()}: {fam}",
        f"<p><code>{fam}</code> is now <strong>{verb}</strong> site-wide on "
        f"<strong>{html.escape(site.name)}</strong> (policy v{result['version']}).</p>"
        "<p>The decision API applies this within about 60 seconds.</p>",
    )


# --------------------------------------------------------------------------
# Slack App interactivity
# --------------------------------------------------------------------------

def _response_url_ok(url: str, settings: Settings) -> bool:
    parts = urlsplit(url or "")
    return parts.scheme == "https" and (parts.hostname or "").lower() in (
        settings.slack_response_host_list
    )


async def _post_response(request: Request, url: str, body: dict[str, Any]) -> None:
    """POST to Slack's response_url through the injectable client (app.state.slack_http)."""
    client: httpx.AsyncClient | None = getattr(request.app.state, "slack_http", None)
    try:
        if client is not None:
            await client.post(url, json=body)
        else:
            async with httpx.AsyncClient(timeout=10) as c:
                await c.post(url, json=body)
    except httpx.HTTPError:
        log.warning("slack response_url update failed")


def _err(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status)


@router.post("/slack/interactions")
async def slack_interactions(request: Request, db: AsyncSession = Depends(get_db)):
    settings: Settings = request.app.state.settings
    if not settings.slack_signing_secret:
        return _err(503, "Slack interactivity not configured")

    raw = await request.body()
    if not verify_slack_signature(
        settings.slack_signing_secret,
        request.headers.get("x-slack-request-timestamp"),
        raw,
        request.headers.get("x-slack-signature"),
    ):
        return _err(401, "Invalid Slack signature")

    try:
        form = parse_qs(raw.decode("utf-8"), strict_parsing=False)
        payload = json.loads(form.get("payload", [""])[0])
    except (UnicodeDecodeError, ValueError):
        return _err(400, "Malformed payload")
    if not isinstance(payload, dict) or payload.get("type") != "block_actions":
        return Response(status_code=200)  # nothing we handle; ack so Slack stays quiet

    action = next(
        (
            a
            for a in payload.get("actions") or []
            if isinstance(a, dict)
            and str(a.get("action_id", "")).startswith(ACTION_ID_PREFIX)
            and a.get("value")
        ),
        None,
    )
    if action is None:
        return Response(status_code=200)  # e.g. the "Open in Fencepost" URL button

    data = read_button_value(settings.secret_key, str(action["value"]))
    if data is None or action.get("action_id") != f"{ACTION_ID_PREFIX}{data['action']}":
        log.warning("slack interaction with invalid or mismatched button value rejected")
        return _err(403, "Invalid or expired action")

    site = await db.scalar(select(Site).where(Site.id == data["site"]))
    if site is None:
        return _err(404, "Site not found")

    user = payload.get("user") if isinstance(payload.get("user"), dict) else {}
    user_id = str(user.get("id") or "unknown")[:30]
    handle = str(user.get("username") or user.get("name") or user_id)
    response_url = str(payload.get("response_url") or "")
    original = (payload.get("message") or {}).get("blocks")

    _, owner_locale = await owner_of_site(db, site.id)
    lang = pick(owner_locale)
    except_family = escape_mrkdwn(data["family"])
    try:
        result = await apply_family_action(
            db, site, data["family"], data["action"], actor=f"slack:{user_id}", via="slack"
        )
    except UnknownFamilyError:
        outcome = (
            f"⚠ `{except_family}` ist nicht mehr im Bot-Katalog; nichts wurde geändert."
            if lang == "de"
            else f"⚠ `{except_family}` is no longer in the bot catalog; nothing changed."
        )
        if _response_url_ok(response_url, settings):
            await _post_response(
                request, response_url, {"response_type": "ephemeral", "text": outcome}
            )
        return Response(status_code=200)

    fam, who = escape_mrkdwn(result["family"]), escape_mrkdwn(handle)
    if lang == "de":
        verb = "blockiert" if data["action"] == "block" else "zugelassen"
        outcome = (
            f"✓ {fam} {verb} – von @{who} (Richtlinie v{result['version']}, "
            "aktiv in ca. 60 s)"
        )
    else:
        outcome = (
            f"✓ {_VERB[data['action']]} {fam} — by @{who} "
            f"(policy v{result['version']}, live within ~60 s)"
        )
    if _response_url_ok(response_url, settings):
        await _post_response(request, response_url, result_message(original, outcome))
    elif response_url:
        log.warning("slack response_url host not allowed; message not updated")
    return Response(status_code=200)
