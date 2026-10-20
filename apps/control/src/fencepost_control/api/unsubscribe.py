"""One-click unsubscribe from notification emails (RFC 8058).

Every notification (alerts, low-confidence, digest) carries
``List-Unsubscribe: <{base_url}/email/unsubscribe?token=…>`` and
``List-Unsubscribe-Post: List-Unsubscribe=One-Click``. Mail providers POST
there without cookies; a person who opens the URL is sent to the dashboard's
``/unsubscribe`` page, which POSTs the same token. The token is the signed
address; it does not expire, so an old email's link keeps working.
Transactional mail (sign-in links, invites, billing) never carries it.
One-click means ALL notifications; Settings → Notifications turns them back
on and switches single kinds (services/notify_prefs.py).
"""

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fencepost_control.api.deps import get_db
from fencepost_control.config import Settings
from fencepost_control.models import EmailSuppression
from fencepost_control.services import notify_prefs
from fencepost_control.services.security import unsubscribe_serializer

router = APIRouter(prefix="/email", tags=["email"])


def unsubscribe_token(settings: Settings, email: str) -> str:
    return unsubscribe_serializer(settings.secret_key).dumps({"email": email.strip().lower()})


def unsubscribe_url(settings: Settings, email: str) -> str:
    token = quote(unsubscribe_token(settings, email), safe="")
    return f"{settings.base_url.rstrip('/')}/email/unsubscribe?token={token}"


def suppression_check(sessionmaker: async_sessionmaker):
    """NotificationEmailer's check: all notifications off, or this kind off."""

    async def is_suppressed(email: str, kind: str | None = None) -> bool:
        async with sessionmaker() as db:
            return not await notify_prefs.allowed(db, email, kind)

    return is_suppressed


def _email_from(settings: Settings, token: str | None) -> str:
    try:
        data = unsubscribe_serializer(settings.secret_key).loads(token or "")
    except BadSignature as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid", "message": "This unsubscribe link is not valid."},
        ) from exc
    email = data.get("email") if isinstance(data, dict) else None
    if not isinstance(email, str) or "@" not in email:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid", "message": "This unsubscribe link is not valid."},
        )
    return email


@router.get("/unsubscribe")
async def unsubscribe_page(request: Request, token: str = ""):
    """A person opened the link: the dashboard page asks before anything changes."""
    settings: Settings = request.app.state.settings
    target = f"{settings.dashboard_url.rstrip('/')}/unsubscribe?token={quote(token, safe='')}"
    return RedirectResponse(target, status_code=303)


@router.post("/unsubscribe")
async def unsubscribe(
    request: Request, token: str | None = None, db: AsyncSession = Depends(get_db)
):
    """One-click (form body ``List-Unsubscribe=One-Click``) or the dashboard page (JSON)."""
    settings: Settings = request.app.state.settings
    if token is None and request.headers.get("content-type", "").startswith("application/json"):
        try:
            body = await request.json()
        except ValueError:
            body = None
        token = body.get("token") if isinstance(body, dict) else None
    email = _email_from(settings, token)
    if await db.get(EmailSuppression, email) is None:
        db.add(EmailSuppression(email=email))
        await db.commit()
    return {"unsubscribed": True}
