"""Public website endpoints: no session, rate limited per client IP.

- ``GET  /public/radar?domain=``  → Scraper Radar (services/radar.py)
- ``POST /public/agency-inquiry`` → the /agencies waitlist form, delivered
  through the configured emailer (console until sending is switched on)
"""

import html
import json
import logging
from functools import lru_cache
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field

from fencepost_control.config import Settings
from fencepost_control.middleware import SessionCsrfMiddleware
from fencepost_control.seed import _bots_file
from fencepost_control.services import radar
from fencepost_control.services.ratelimit import client_ip, enforce

log = logging.getLogger("fencepost.public")

router = APIRouter(prefix="/public", tags=["public"])


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, Any]:
    """packages/bots/bots.json (FENCEPOST_BOTS_FILE in a container), read once."""
    path = _bots_file()
    if path is None:
        return {}
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        log.warning("radar: could not read the bot catalog at %s", path, exc_info=True)
        return {}


def _radar_http(request: Request) -> httpx.AsyncClient:
    """The outbound client; tests inject an httpx.MockTransport client here."""
    client: httpx.AsyncClient | None = getattr(request.app.state, "radar_http", None)
    if client is None:
        # No proxies from the environment: the address checks must see the real target.
        client = httpx.AsyncClient(timeout=radar.TIMEOUT_S, trust_env=False)
        request.app.state.radar_http = client
    return client


def _radar_cache(request: Request) -> radar.RadarCache:
    cache: radar.RadarCache | None = getattr(request.app.state, "radar_cache", None)
    if cache is None:
        cache = radar.RadarCache()
        request.app.state.radar_cache = cache
    return cache


@router.get("/radar")
async def scraper_radar(request: Request, domain: str = Query(..., max_length=300)):
    settings: Settings = request.app.state.settings
    try:
        host = radar.normalize_domain(domain)
    except radar.RadarError as exc:
        raise HTTPException(
            status_code=400, detail={"code": exc.code, "message": exc.detail}
        ) from exc
    cache = _radar_cache(request)
    if (hit := cache.get(host)) is not None:
        body = hit.to_dict()
        body["cached"] = True
        return body
    await enforce(request, "radar", client_ip(request), settings.rate_limit_radar_per_ip, 600)
    catalog = load_catalog()
    if not catalog.get("families"):
        raise HTTPException(status_code=503, detail="The bot catalog is not available.")
    resolver = getattr(request.app.state, "radar_resolver", None) or radar.resolve
    try:
        result = await radar.scan(host, catalog, _radar_http(request), resolver)
    except radar.RadarError as exc:
        status = 400 if exc.code == "not_public" else 422
        raise HTTPException(
            status_code=status, detail={"code": exc.code, "message": exc.detail}
        ) from exc
    cache.put(host, result)
    return result.to_dict()


class AgencyInquiry(BaseModel):
    email: EmailStr
    company: str = Field(default="", max_length=200)
    sites: int | None = Field(default=None, ge=0, le=100_000)
    message: str = Field(default="", max_length=2000)
    # The hidden field a form-filling bot cannot resist; a value means spam.
    website: str = Field(default="", max_length=200)


@router.post("/agency-inquiry", status_code=202)
async def agency_inquiry(request: Request, body: AgencyInquiry):
    settings: Settings = request.app.state.settings
    # No session to bind a CSRF token to, but a form on someone else's page
    # must still not be able to post here.
    if SessionCsrfMiddleware._check_origin(request, settings) is not None:
        raise HTTPException(status_code=403, detail="Cross-origin request refused")
    await enforce(request, "inquiry", client_ip(request), settings.rate_limit_inquiry_per_ip, 3600)
    if body.website:
        # Honeypot tripped: answer like a success, deliver nothing.
        return {"ok": True}
    to = settings.agency_inquiry_to or settings.company_email
    lines = [
        f"From: {body.email}",
        f"Company: {body.company or '-'}",
        f"Client sites: {body.sites if body.sites is not None else '-'}",
        "",
        body.message.strip() or "(no message)",
    ]
    await request.app.state.emailer.send(
        to=to,
        subject=f"Agency inquiry from {body.email}",
        body="\n".join(lines),
        html=f"<pre>{html.escape(chr(10).join(lines))}</pre>",
    )
    return {"ok": True}
