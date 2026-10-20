"""Which language a person gets: the app follows it, every email is rendered in it.

Order: the user's own choice (``users.locale``), then the locale the dashboard
sent with the request (sign-up, sign-in link, invite), then the request's
``Accept-Language``, then English.
"""

from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.models import User

Locale = Literal["en", "de"]
LOCALES: tuple[str, ...] = ("en", "de")
DEFAULT: Locale = "en"


def normalize(value: object) -> Locale | None:
    """``de``, ``de-AT``, ``DE`` → ``de``; anything unsupported → None."""
    if not isinstance(value, str):
        return None
    base = value.strip().lower().replace("_", "-").split("-")[0]
    return base if base in LOCALES else None  # type: ignore[return-value]


def from_accept_language(header: str | None) -> Locale | None:
    """The first supported language of an ``Accept-Language`` header, by q-value."""
    if not header:
        return None
    ranked: list[tuple[float, int, str]] = []
    for i, part in enumerate(header.split(",")):
        tag, _, params = part.strip().partition(";")
        q = 1.0
        if params.strip().startswith("q="):
            try:
                q = float(params.strip()[2:])
            except ValueError:
                q = 0.0
        ranked.append((-q, i, tag))
    for neg_q, _, tag in sorted(ranked):
        if neg_q < 0 and (loc := normalize(tag)):
            return loc
    return None


def pick(*candidates: object) -> Locale:
    """The first supported candidate, else English."""
    for c in candidates:
        if loc := normalize(c):
            return loc
    return DEFAULT


async def for_email(db: AsyncSession, email: str, *fallbacks: object) -> Locale:
    """The locale of whoever owns ``email``; ``fallbacks`` for an address without an account."""
    stored = await db.scalar(select(User.locale).where(User.email == email.strip().lower()))
    return pick(stored, *fallbacks)
