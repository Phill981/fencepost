"""Accounts: sign-in links (single use), two-step sign-up, consents, safe redirects.

Sign-up is two steps. Step 1 (``POST /auth/signup``) emails a link that
carries the name, the consent and the newsletter choice; nothing exists until
that link is opened, which creates the user (``email_verified_at`` set,
consent rows written) but no org. Step 2 (``POST /auth/signup/company``)
creates the org with the company details and starts the trial; until then
``/auth/me`` reports ``needs_company`` and the dashboard keeps the user there.
"""

import secrets
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from itsdangerous import BadSignature, SignatureExpired
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import DEV_ENVIRONMENTS, Settings
from fencepost_control.db import utcnow
from fencepost_control.models import (
    CONSENT_DOCUMENTS,
    LegalConsent,
    MagicLinkRedemption,
    Membership,
    Org,
    User,
)
from fencepost_control.services import legal
from fencepost_control.services import locale as loc
from fencepost_control.services import regions as rg
from fencepost_control.services import signup as su
from fencepost_control.services.plans import PLANS, TRIAL_PLAN
from fencepost_control.services.security import audit, magic_link_serializer, sha256_hex

DEFAULT_NEXT = "/overview"
COMPANY_PATH = "/signup/company"
# Landing on one of these after sign-in would loop back into the auth flow.
_AUTH_PATHS = ("/login", "/signup")
# ...except sign-up's company step, which is where a new account continues.
_ALLOWED_AUTH_PATHS = (COMPANY_PATH,)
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
    if path in _ALLOWED_AUTH_PATHS:
        return raw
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
    signup: dict[str, Any] | None = None,
    locale: str | None = None,
) -> str:
    payload: dict[str, Any] = {
        "email": email.strip().lower(),
        "nonce": secrets.token_urlsafe(24),
        "next": safe_next(next_path),
    }
    if signup:
        payload["signup"] = signup
    if locale:
        # The language the link was requested in; a new account starts with it.
        payload["locale"] = locale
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


def grant_admin(settings: Settings, user: User) -> bool:
    """FENCEPOST_ADMIN_EMAILS → ``is_admin``. Only grants; revoking is explicit."""
    if not user.is_admin and user.email in settings.admin_email_list:
        user.is_admin = True
        return True
    return False


def consent_meta(ip: str | None, user_agent: str | None) -> dict[str, str | None]:
    """What a consent row keeps about the request: the IP's network, the UA's hash."""
    return {
        "ip_prefix": su.ip_prefix(ip),
        "ua_hash": sha256_hex(user_agent) if user_agent else None,
    }


async def record_consents(
    db: AsyncSession,
    user: User,
    source: str,
    meta: dict[str, Any] | None = None,
    accepted_at=None,
) -> list[LegalConsent]:
    """One row per consent document at its current version (services/legal.py)."""
    await legal.refresh_versions(db)
    meta = meta or {}
    rows = []
    for document in CONSENT_DOCUMENTS:
        row = LegalConsent(
            user_id=user.id,
            document=document,
            version=legal.current_version(document),
            accepted_at=accepted_at or utcnow(),
            ip_prefix=meta.get("ip_prefix"),
            user_agent_hash=meta.get("ua_hash"),
            source=source,
        )
        db.add(row)
        rows.append(row)
    return rows


async def has_consent(db: AsyncSession, user_id: str) -> bool:
    """Whether the user ever accepted both documents (any version)."""
    found = set(
        (
            await db.scalars(
                select(LegalConsent.document).where(LegalConsent.user_id == user_id).distinct()
            )
        ).all()
    )
    return all(d in found for d in CONSENT_DOCUMENTS)


def set_marketing(user: User, opt_in: bool) -> None:
    if bool(opt_in) != bool(user.marketing_opt_in) or user.marketing_opt_in_at is None:
        user.marketing_opt_in = bool(opt_in)
        user.marketing_opt_in_at = utcnow()


def _from_iso(value: Any):
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


async def login_or_create(
    db: AsyncSession,
    settings: Settings,
    email: str,
    signup: dict[str, Any] | None = None,
    *,
    consent_source: str = "signup",
    profile: dict[str, str | None] | None = None,
    locale: str | None = None,
) -> tuple[User, bool]:
    """Fetch or create the user (no org: sign-up step 2 creates it). Commits.

    Called once the address is proven (a link opened, GitHub's verified
    email). ``signup`` is step 1's payload from the link: names, consent
    (with the request's IP prefix and UA hash), newsletter choice.
    ``profile`` fills names a new account does not have yet (GitHub).
    """
    email = email.strip().lower()
    user = await db.scalar(select(User).where(User.email == email))
    created = user is None
    if user is None:
        signup = signup or {}
        first = (signup.get("first_name") or (profile or {}).get("first_name") or None)
        last = (signup.get("last_name") or (profile or {}).get("last_name") or None)
        user = User(
            email=email,
            first_name=first,
            last_name=last,
            name=su.display_name(first, last) or signup.get("name") or None,
            locale=loc.normalize(locale),
        )
        db.add(user)
        await db.flush()
        if signup.get("consent"):
            await record_consents(
                db,
                user,
                consent_source,
                signup.get("consent_meta"),
                accepted_at=_from_iso(signup.get("consent_at")),
            )
        if "marketing" in signup:
            set_marketing(user, bool(signup.get("marketing")))
    if user.email_verified_at is None:
        user.email_verified_at = utcnow()
    grant_admin(settings, user)
    await db.commit()
    return user, created


async def has_org(db: AsyncSession, user_id: str) -> bool:
    return bool(
        await db.scalar(
            select(func.count()).select_from(Membership).where(Membership.user_id == user_id)
        )
    )


def _link_data(settings: Settings, token: str) -> tuple[dict[str, Any], str, str]:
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
    return data, nonce, email


async def preview_link(db: AsyncSession, settings: Settings, token: str) -> dict[str, Any]:
    """What a sign-in link would do, without redeeming it (the confirm step)."""
    data, nonce, email = _link_data(settings, token)
    if await db.get(MagicLinkRedemption, nonce) is not None:
        raise LinkError("used", "This sign-in link has already been used.")
    return {"email": email, "signup": isinstance(data.get("signup"), dict)}


async def redeem_link(
    db: AsyncSession, settings: Settings, token: str
) -> tuple[User, str, bool]:
    """Verify a sign-in link and burn its nonce. Returns (user, next path, created)."""
    data, nonce, email = _link_data(settings, token)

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
    user, created = await login_or_create(db, settings, email, signup, locale=data.get("locale"))
    if user.suspended_at is not None:
        raise LinkError("suspended", "This account is suspended. Contact support.")
    next_path = safe_next(data.get("next"))
    if needs_company_step(next_path) and not await has_org(db, user.id):
        next_path = company_path(next_path, (signup or {}).get("plan"))
    return user, next_path, created


def needs_company_step(next_path: str) -> bool:
    """Every org-less account goes through step 2, except one joining by invite."""
    return not next_path.startswith("/invite/")


def company_path(next_path: str | None = None, plan: str | None = None) -> str:
    """Sign-up step 2, keeping the pricing-page plan and where to go afterwards."""
    params: dict[str, str] = {}
    if plan in PLANS:
        params["plan"] = plan
    target = safe_next(next_path)
    if target not in (DEFAULT_NEXT, COMPANY_PATH) and not target.startswith(COMPANY_PATH):
        params["next"] = target
    return COMPANY_PATH + (f"?{urlencode(params)}" if params else "")


async def complete_company(
    db: AsyncSession,
    settings: Settings,
    user: User,
    *,
    company_name: str,
    website: str,
    country: str,
    vat_id: str | None,
    company_size: str,
    primary_goals: list[str],
    job_role: str,
    heard_about: str | None = None,
    intended_plan: str | None = None,
) -> Org:
    """Sign-up step 2: the user's first org, with its company details. Commits.

    Values must already be validated (services/signup.py). The org's data
    region (the default for new sites) follows the country's suggestion.
    """
    org = await create_org_with_owner(
        db,
        settings,
        user,
        company_name,
        region=su.suggested_region(country),
        intended_plan=intended_plan,
    )
    org.country = country
    org.vat_id = vat_id
    org.website = website
    org.company_size = company_size
    org.primary_goals = primary_goals
    user.job_role = job_role
    user.heard_about = heard_about or None
    await db.commit()
    return org
