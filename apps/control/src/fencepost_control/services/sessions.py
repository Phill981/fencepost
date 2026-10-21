"""Server-side dashboard sessions (models.UserSession).

The cookie holds ``{"sid": <random secret>}`` signed with itsdangerous; the
database holds only sha256(secret). A session is valid while it is neither
revoked nor past ``expires_at`` and its user still exists — checked on every
request in ``api/deps.get_actor``, so logout and "log out everywhere" take
effect immediately, even for a copied cookie.
"""

import re
from datetime import timedelta

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.models import User, UserSession
from fencepost_control.services.security import new_session_secret, sha256_hex

#: last_seen_at is refreshed at most this often (avoids a write per request).
TOUCH_INTERVAL = timedelta(minutes=5)
#: Ended sessions (expired or revoked) are deleted this long after they ended.
RETENTION = timedelta(days=30)

# The session list only needs to tell devices apart: browser and OS family,
# no versions (same rules as apps/dashboard/src/lib/account/device.ts). Only
# this label is stored, never the raw User-Agent.
_BROWSERS = (
    (re.compile(r"\bEdg(e|A|iOS)?/"), "Edge"),
    (re.compile(r"\b(OPR|Opera)/"), "Opera"),
    (re.compile(r"\bSamsungBrowser/"), "Samsung Internet"),
    (re.compile(r"\b(Firefox|FxiOS)/"), "Firefox"),
    (re.compile(r"\b(Chrome|CriOS|Chromium)/"), "Chrome"),
    (re.compile(r"\bVersion/[\d.]+.*\bSafari/"), "Safari"),
    (re.compile(r"\bcurl/"), "curl"),
    (re.compile(r"\bpython-(requests|httpx)/"), "Python"),
    (re.compile(r"\bHeadlessChrome/"), "Chrome"),
)
_SYSTEMS = (
    (re.compile(r"\b(iPhone|iPad|iPod)\b"), "iOS"),
    (re.compile(r"\bAndroid\b"), "Android"),
    (re.compile(r"\bCrOS\b"), "ChromeOS"),
    (re.compile(r"\bWindows\b"), "Windows"),
    (re.compile(r"\bMac OS X\b|\bMacintosh\b"), "macOS"),
    (re.compile(r"\bLinux\b"), "Linux"),
)
_LABEL = re.compile(r"^(?P<browser>[A-Za-z ]*)\|(?P<os>[A-Za-z ]*)\Z")


def device_label(user_agent: str | None) -> str | None:
    """``"Chrome|macOS"`` for a User-Agent (``"|"`` parts empty when unknown)."""
    if not user_agent:
        return None
    ua = user_agent[:1000]
    browser = next((name for pattern, name in _BROWSERS if pattern.search(ua)), "")
    os_name = next((name for pattern, name in _SYSTEMS if pattern.search(ua)), "")
    return f"{browser}|{os_name}"


def device(stored: str | None) -> dict[str, str | None]:
    """``{browser, os}`` of a stored label (rows from before labels: parsed now)."""
    match = _LABEL.match(stored or "")
    if match is None:
        match = _LABEL.match(device_label(stored) or "|")
    return {"browser": match["browser"] or None, "os": match["os"] or None}


def device_text(stored: str | None) -> str | None:
    found = device(stored)
    parts = [p for p in (found["browser"], found["os"]) if p]
    return " · ".join(parts) or None


async def create_session(
    db: AsyncSession,
    settings: Settings,
    user: User,
    user_agent: str | None = None,
    mfa_verified: bool = False,
    ip_prefix: str | None = None,
) -> str:
    """Store a new session and return the secret that goes into the cookie.

    ``mfa_verified``: the sign-in passed the TOTP step (stamps ``mfa_verified_at``).
    ``ip_prefix``: the client's /24 or /48, shown in Settings' session list.
    """
    secret = new_session_secret()
    now = utcnow()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=sha256_hex(secret),
            user_agent=device_label(user_agent),
            ip_prefix=ip_prefix,
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(seconds=settings.session_max_age),
            mfa_verified_at=now if mfa_verified else None,
        )
    )
    await db.commit()
    return secret


async def resolve(db: AsyncSession, secret: str | None) -> tuple[UserSession, User] | None:
    if not secret:
        return None
    sess = await db.scalar(select(UserSession).where(UserSession.token_hash == sha256_hex(secret)))
    now = utcnow()
    if sess is None or sess.revoked_at is not None or sess.expires_at <= now:
        return None
    user = await db.get(User, sess.user_id)
    if user is None or user.suspended_at is not None:
        return None
    if now - sess.last_seen_at >= TOUCH_INTERVAL:
        sess.last_seen_at = now
        await db.commit()
    return sess, user


async def revoke(db: AsyncSession, secret: str | None) -> None:
    if not secret:
        return
    await db.execute(
        update(UserSession)
        .where(UserSession.token_hash == sha256_hex(secret), UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    await db.commit()


async def revoke_by_id(db: AsyncSession, user_id: str, session_id: str) -> bool:
    """Revoke one live session of this user; False when there is none."""
    result = await db.execute(
        update(UserSession)
        .where(
            UserSession.id == session_id,
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
    )
    await db.commit()
    return bool(result.rowcount)


async def revoke_all(db: AsyncSession, user_id: str, keep_id: str | None = None) -> int:
    """Revoke every live session of a user (optionally keeping one); returns the count."""
    q = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if keep_id is not None:
        q = q.where(UserSession.id != keep_id)
    result = await db.execute(q.values(revoked_at=utcnow()))
    await db.commit()
    return result.rowcount or 0


async def list_live(db: AsyncSession, user_id: str) -> list[UserSession]:
    now = utcnow()
    rows = await db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.last_seen_at.desc())
    )
    return list(rows.all())


async def purge_ended(db: AsyncSession, now=None) -> int:
    """Delete sessions that expired or were revoked more than RETENTION ago."""
    cutoff = (now or utcnow()) - RETENTION
    result = await db.execute(
        delete(UserSession).where(
            or_(UserSession.expires_at < cutoff, UserSession.revoked_at < cutoff)
        )
    )
    return result.rowcount or 0
