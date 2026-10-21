"""Who may use the admin API, and the audit trail of what they did.

An admin is a user with ``users.is_admin`` (the registration work's column;
read with ``getattr`` so this works before that column exists) or whose
address is in FENCEPOST_ADMIN_EMAILS. The admin API additionally needs the
caller's session to have passed TOTP within ``admin_session_max_age``
(``UserSession.mfa_verified_at``: stamped by the TOTP sign-in step, the
enrolment's activation and the admin step-up). Mgmt tokens never qualify.

Refusals carry a ``code`` the panel branches on: ``not_admin``,
``mfa_not_enrolled`` (show "enrol two-factor in Settings first"),
``mfa_required`` (ask for a code: step-up).
"""

from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db
from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.models import AdminAudit, User, UserSession


def is_admin(user: User | None, settings: Settings) -> bool:
    if user is None:
        return False
    return bool(user.is_admin) or user.email.lower() in settings.admin_email_list


def _local_host(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost")


def dev_admin_login(email: str | None, settings: Settings) -> bool:
    """Local development only (the owner's explicit choice): a listed admin
    address signs straight into the admin panel, no link and no TOTP.

    All three must hold, so no deployment can reach it by accident: the
    environment is explicitly ``dev`` (not ``test``, so the suite keeps
    checking the real rule; production is the default), the address is in
    FENCEPOST_ADMIN_EMAILS (the operator's own config, never the database
    flag), and the control plane's base URL is a loopback / ``*.localhost``
    host.
    """
    return (
        settings.environment == "dev"
        and bool(email)
        and email.strip().lower() in settings.admin_email_list
        and _local_host(settings.base_url)
    )


async def admin_count(db: AsyncSession, settings: Settings) -> int:
    conds = [User.is_admin.is_(True)]
    if settings.admin_email_list:
        conds.append(User.email.in_(sorted(settings.admin_email_list)))
    return len((await db.scalars(select(User.id).where(or_(*conds)))).all())


ADMIN_ORIGIN_REFUSED = "The admin API answers the admin panel's own origin only"


async def admin_origin_only(request: Request) -> None:
    """With an admin host configured, browsers reach the admin API only from it.

    Checked for every method (reads too): the product and the website are
    credentialed origins of the same control plane, and a script on them must
    not drive or read the admin API with an admin's cookie. A request without
    ``Origin`` passes only when the browser says it is not cross-site
    (``Sec-Fetch-Site``) or it is no browser at all.
    """
    settings: Settings = request.app.state.settings
    if not settings.admin_url:
        return
    origin = request.headers.get("origin")
    if origin is not None:
        if origin.rstrip("/").lower() != settings.admin_url.rstrip("/").lower():
            raise _refuse(403, "admin_origin", ADMIN_ORIGIN_REFUSED)
        return
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        raise _refuse(403, "admin_origin", ADMIN_ORIGIN_REFUSED)


def _refuse(status: int, code: str, detail: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": detail})


def mfa_fresh(session: UserSession | None, settings: Settings) -> bool:
    if session is None or session.mfa_verified_at is None:
        return False
    return utcnow() - session.mfa_verified_at < timedelta(seconds=settings.admin_session_max_age)


def admin_expires_at(session: UserSession | None, settings: Settings):
    if session is None or session.mfa_verified_at is None:
        return None
    return session.mfa_verified_at + timedelta(seconds=settings.admin_session_max_age)


@dataclass
class Admin:
    user: User
    session: UserSession


async def signed_in_admin(request: Request, actor: Actor = Depends(get_actor)) -> Admin:
    """An admin's session, second factor not checked (the panel's status call)."""
    settings: Settings = request.app.state.settings
    if actor.user is None or actor.session is None:
        raise _refuse(403, "not_admin", "The admin panel needs a signed-in user")
    if not is_admin(actor.user, settings):
        raise _refuse(403, "not_admin", "Not an admin")
    return Admin(user=actor.user, session=actor.session)


async def require_admin(request: Request, admin: Admin = Depends(signed_in_admin)) -> Admin:
    settings: Settings = request.app.state.settings
    if dev_admin_login(admin.user.email, settings):
        return admin
    if admin.user.totp_enabled_at is None:
        raise _refuse(403, "mfa_not_enrolled", "Enrol two-factor authentication in Settings first")
    if not mfa_fresh(admin.session, settings):
        raise _refuse(403, "mfa_required", "Confirm with your authenticator code")
    return admin


def record(
    db: AsyncSession,
    admin: Admin,
    action: str,
    target_type: str,
    target_id: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    note: str | None = None,
) -> None:
    """Audit one admin write (committed with the change it describes)."""
    db.add(
        AdminAudit(
            actor_id=admin.user.id,
            actor_email=admin.user.email,
            action=action,
            target_type=target_type,
            target_id=target_id,
            before_json=before,
            after_json=after,
            note=note,
            at=utcnow(),
        )
    )


__all__ = [
    "Admin",
    "admin_origin_only",
    "dev_admin_login",
    "admin_count",
    "admin_expires_at",
    "get_db",
    "is_admin",
    "mfa_fresh",
    "record",
    "require_admin",
    "signed_in_admin",
]
