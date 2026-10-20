"""Server-side dashboard sessions (models.UserSession).

The cookie holds ``{"sid": <random secret>}`` signed with itsdangerous; the
database holds only sha256(secret). A session is valid while it is neither
revoked nor past ``expires_at`` and its user still exists — checked on every
request in ``api/deps.get_actor``, so logout and "log out everywhere" take
effect immediately, even for a copied cookie.
"""

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.models import User, UserSession
from fencepost_control.services.security import new_session_secret, sha256_hex

#: last_seen_at is refreshed at most this often (avoids a write per request).
TOUCH_INTERVAL = timedelta(minutes=5)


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
            user_agent=(user_agent or "")[:200] or None,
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
