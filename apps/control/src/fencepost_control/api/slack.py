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
from fencepost_control.services.locale import from_accept_language, pick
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

#: The /slack/action pages, in the org owner's language (Accept-Language
#: when the link names no site). Values are HTML; the {params} are escaped.
_PAGES: dict[str, dict[str, str]] = {
    "en": {
        "invalid_title": "Link expired or invalid",
        "invalid": "This Slack action link is no longer valid (links expire after 7 days "
        "and cannot be altered). Use the dashboard's Blocked screen instead.",
        "no_site_title": "Site not found",
        "no_site": "That site no longer exists.",
        "unknown_title": "Unknown family",
        "unknown": "Family <code>{family}</code> is not in the bot catalog any more.",
        "confirm_title_block": "Block {family}?",
        "confirm_title_allow": "Allow {family}?",
        "confirm_block": "This sets a site-wide override: <code>{family}</code> will be "
        "<strong class='err'>blocked</strong> on <strong>{site}</strong>.",
        "confirm_allow": "This sets a site-wide override: <code>{family}</code> will be "
        "<strong class='ok'>allowed</strong> on <strong>{site}</strong>.",
        "button_block": "Block {family}",
        "button_allow": "Allow {family}",
        "done_title_block": "Blocked: {family}",
        "done_title_allow": "Allowed: {family}",
        "done_block": "<code>{family}</code> is now <strong>blocked</strong> site-wide on "
        "<strong>{site}</strong> (policy v{version}).",
        "done_allow": "<code>{family}</code> is now <strong>allowed</strong> site-wide on "
        "<strong>{site}</strong> (policy v{version}).",
        "live": "The decision API applies this within about 60 seconds.",
    },
    "de": {
        "invalid_title": "Link abgelaufen oder ungültig",
        "invalid": "Dieser Slack-Aktionslink ist nicht mehr gültig (Links laufen nach "
        "7 Tagen ab und lassen sich nicht verändern). Nutzen Sie stattdessen die Ansicht "
        "„Blockiert“ im Dashboard.",
        "no_site_title": "Website nicht gefunden",
        "no_site": "Diese Website gibt es nicht mehr.",
        "unknown_title": "Unbekannte Bot-Familie",
        "unknown": "Die Bot-Familie <code>{family}</code> ist nicht mehr im Bot-Katalog.",
        "confirm_title_block": "{family} blockieren?",
        "confirm_title_allow": "{family} zulassen?",
        "confirm_block": "Damit gilt für die ganze Website eine Ausnahme: <code>{family}</code> "
        "wird auf <strong>{site}</strong> <strong class='err'>blockiert</strong>.",
        "confirm_allow": "Damit gilt für die ganze Website eine Ausnahme: <code>{family}</code> "
        "wird auf <strong>{site}</strong> <strong class='ok'>zugelassen</strong>.",
        "button_block": "{family} blockieren",
        "button_allow": "{family} zulassen",
        "done_title_block": "Blockiert: {family}",
        "done_title_allow": "Zugelassen: {family}",
        "done_block": "<code>{family}</code> ist jetzt auf <strong>{site}</strong> "
        "websiteweit <strong>blockiert</strong> (Richtlinie v{version}).",
        "done_allow": "<code>{family}</code> ist jetzt auf <strong>{site}</strong> "
        "websiteweit <strong>zugelassen</strong> (Richtlinie v{version}).",
        "live": "Die Decision API übernimmt das innerhalb von etwa 60 Sekunden.",
    },
}


def _t(lang: str, key: str, **params: object) -> str:
    text = _PAGES.get(lang, _PAGES["en"])[key]
    return text.format(**{k: html.escape(str(v), quote=True) for k, v in params.items()})


def _browser_lang(request: Request) -> str:
    return pick(from_accept_language(request.headers.get("accept-language")))


async def _site_lang(db: AsyncSession, site: Site, request: Request) -> str:
    _, owner_locale = await owner_of_site(db, site.id)
    return pick(owner_locale, from_accept_language(request.headers.get("accept-language")))


# --------------------------------------------------------------------------
# Webhook URL buttons (no Slack app needed)
# --------------------------------------------------------------------------

def _invalid_link(lang: str) -> HTMLResponse:
    return _page(
        _t(lang, "invalid_title"), f"<p class='err'>{_t(lang, 'invalid')}</p>", 400, lang
    )


def _no_site(lang: str) -> HTMLResponse:
    return _page(
        _t(lang, "no_site_title"), f"<p class='err'>{_t(lang, 'no_site')}</p>", 404, lang
    )


@router.get("/slack/action", response_class=HTMLResponse)
async def slack_link_confirm(
    request: Request, token: str = Query(...), db: AsyncSession = Depends(get_db)
):
    settings: Settings = request.app.state.settings
    data = read_link_token(settings.secret_key, token)
    if data is None:
        return _invalid_link(_browser_lang(request))
    site = await db.scalar(select(Site).where(Site.id == data["site"]))
    if site is None:
        return _no_site(_browser_lang(request))
    lang = await _site_lang(db, site, request)
    verb, fam = data["action"], data["family"]
    return _page(
        _t(lang, f"confirm_title_{verb}", family=fam),
        f"<p>{_t(lang, f'confirm_{verb}', family=fam, site=site.name)}</p>"
        "<form method='post' action='/slack/action'>"
        f"<input type='hidden' name='token' value='{html.escape(token, quote=True)}'>"
        f"<p><button type='submit'>{_t(lang, f'button_{verb}', family=fam)}</button></p>"
        "</form>",
        lang=lang,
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
        return _invalid_link(_browser_lang(request))
    site = await db.scalar(select(Site).where(Site.id == data["site"]))
    if site is None:
        return _no_site(_browser_lang(request))
    lang = await _site_lang(db, site, request)
    try:
        result = await apply_family_action(
            db, site, data["family"], data["action"], actor="slack-link", via="slack-link"
        )
    except UnknownFamilyError:
        return _page(
            _t(lang, "unknown_title"),
            f"<p class='err'>{_t(lang, 'unknown', family=data['family'])}</p>",
            422,
            lang,
        )
    verb, fam = data["action"], result["family"]
    return _page(
        _t(lang, f"done_title_{verb}", family=fam),
        f"<p>{_t(lang, f'done_{verb}', family=fam, site=site.name, version=result['version'])}"
        f"</p><p>{_t(lang, 'live')}</p>",
        lang=lang,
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
