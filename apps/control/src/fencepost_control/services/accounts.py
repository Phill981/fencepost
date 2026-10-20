"""Accounts: sign-in links (single use), sign-up, first-org creation, safe redirects."""

import secrets
from datetime import timedelta
from typing import Any

from itsdangerous import BadSignature, SignatureExpired
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import DEV_ENVIRONMENTS, Settings
from fencepost_control.db import utcnow
from fencepost_control.models import MagicLinkRedemption, Membership, Org, User
from fencepost_control.services import regions as rg
from fencepost_control.services.plans import PLANS, TRIAL_PLAN
from fencepost_control.services.security import audit, magic_link_serializer

DEFAULT_NEXT = "/overview"
# Landing on one of these after sign-in would loop back into the auth flow.
_AUTH_PATHS = ("/login", "/signup")
_MAX_NEXT = 2000


def safe_next(raw: str | None) -> str:
    """A same-origin relative dashboard path, or DEFAULT_NEXT.

    Rejects anything a browser could resolve to another origin: absolute URLs,
    scheme-relative ``//host``, backslashes (``/\\host`` is ``//host`` to
    browsers) and control characters/whitespace (stripped by URL parsers, so
    ``/\\t/host`` would collapse to ``//host``).
    """
    if not raw or len(raw) > _MAX_NEXT:
        return DEFAULT_NEXT
    if not raw.startswith("/") or raw.startswith("//"):
        return DEFAULT_NEXT
    if "\\" in raw or any(ord(c) <= 0x20 or ord(c) == 0x7F for c in raw):
        return DEFAULT_NEXT
    path = raw.split("?", 1)[0].split("#", 1)[0].rstrip("/")
    if any(path == p or path.startswith(p + "/") for p in _AUTH_PATHS):
        return DEFAULT_NEXT
    return raw


def dev_links_enabled(settings: Settings) -> bool:
    """Whether sign-in responses may carry the link itself (local testing only).

    Only in the dev/test environments, and never once real email delivery is
    configured: anyone could otherwise sign in as any address.
    """
    return settings.environment in DEV_ENVIRONMENTS and not settings.resend_api_key


def link_url(settings: Settings, token: str) -> str:
    return f"{settings.dashboard_url.rstrip('/')}/login/verify?token={token}"


def issue_link_token(
    settings: Settings,
    email: str,
    next_path: str | None = None,
    signup: dict[str, str] | None = None,
) -> str:
    payload: dict[str, Any] = {
        "email": email.strip().lower(),
        "nonce": secrets.token_urlsafe(24),
        "next": safe_next(next_path),
    }
    if signup:
        payload["signup"] = signup
    return magic_link_serializer(settings.secret_key).dumps(payload)


class LinkError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


async def create_org_with_owner(
    db: AsyncSession,
    settings: Settings,
    user: User,
    name: str,
    region: str = "eu",
    intended_plan: str | None = None,
) -> Org:
    """An org with ``user`` as owner. A user's first org starts the growth trial.

    ``intended_plan`` is the plan picked on the pricing page; it only steers
    the onboarding wizard's last step (the billed plan changes via Stripe).
    """
    first = not await db.scalar(
        select(func.count()).select_from(Membership).where(Membership.user_id == user.id)
    )
    org = Org(name=name, region=rg.normalize_region(region))
    if intended_plan in PLANS:
        org.intended_plan = intended_plan
    if first:
        org.plan = TRIAL_PLAN
        org.trial_ends_at = utcnow() + timedelta(days=settings.trial_days)
    db.add(org)
    await db.flush()
    db.add(Membership(user_id=user.id, org_id=org.id, role="owner"))
    audit(
        db,
        org.id,
        user.email,
        "org.created",
        org.id,
        {"name": name, "trial": first, "intended_plan": org.intended_plan},
    )
    return org


async def login_or_create(
    db: AsyncSession, settings: Settings, email: str, signup: dict[str, str] | None = None
) -> tuple[User, bool]:
    """Fetch or create the user (+ first org). Returns (user, created). Commits."""
    email = email.strip().lower()
    user = await db.scalar(select(User).where(User.email == email))
    if user is not None:
        return user, False
    user = User(email=email, name=(signup or {}).get("name") or None)
    db.add(user)
    await db.flush()
    org_name = (signup or {}).get("org") or f"{email.split('@')[0]}'s org"
    await create_org_with_owner(
        db, settings, user, org_name, intended_plan=(signup or {}).get("plan")
    )
    await db.commit()
    return user, True


async def redeem_link(
    db: AsyncSession, settings: Settings, token: str
) -> tuple[User, str, bool]:
    """Verify a sign-in link and burn its nonce. Returns (user, next path, created)."""
    try:
        data = magic_link_serializer(settings.secret_key).loads(
            token, max_age=settings.magic_link_max_age
        )
    except SignatureExpired as exc:
        raise LinkError("expired", "This sign-in link has expired.") from exc
    except BadSignature as exc:
        raise LinkError("invalid", "This sign-in link is not valid.") from exc
    nonce, email = data.get("nonce"), data.get("email")
    if not isinstance(nonce, str) or not isinstance(email, str) or not nonce:
        raise LinkError("invalid", "This sign-in link is not valid.")

    now = utcnow()
    await db.execute(
        delete(MagicLinkRedemption).where(
            MagicLinkRedemption.used_at < now - timedelta(seconds=settings.magic_link_max_age)
        )
    )
    used = LinkError("used", "This sign-in link has already been used.")
    if await db.get(MagicLinkRedemption, nonce) is not None:
        raise used
    db.add(MagicLinkRedemption(nonce=nonce, email=email, used_at=now))
    try:
        await db.flush()
    except IntegrityError as exc:  # redeemed concurrently
        await db.rollback()
        raise used from exc
    await db.commit()

    signup = data.get("signup") if isinstance(data.get("signup"), dict) else None
    user, created = await login_or_create(db, settings, email, signup)
    if user.suspended_at is not None:
        raise LinkError("suspended", "This account is suspended. Contact support.")
    return user, safe_next(data.get("next")), created
