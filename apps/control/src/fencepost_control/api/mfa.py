"""TOTP two-factor authentication for dashboard users (services/mfa.py).

Enrollment (signed-in user, session cookie only):

* ``GET  /auth/mfa`` → ``{enabled, pending, recovery_codes_remaining}``
* ``POST /auth/mfa/enroll`` → ``{secret, otpauth_uri, qr_svg}`` (a data: URI);
  starts or restarts a pending enrollment. 409 when already enabled.
* ``POST /auth/mfa/activate {code}`` → ``{enabled: true, recovery_codes}``;
  the ten recovery codes are shown exactly once. Other sessions are revoked.
* ``POST /auth/mfa/recovery-codes {code}`` → new codes, the old ones die.
* ``POST /auth/mfa/disable {code}`` (TOTP or recovery code).

Login: with TOTP enabled, no way in creates a session directly. ``POST
/auth/verify`` answers ``{ok, next, mfa_required: true}``; ``GET /auth/callback``
and the GitHub callback redirect to ``<dashboard>/login/verify?mfa=1&next=…``. All three
set the short-lived ``fp_mfa`` cookie. ``POST /auth/mfa/verify {code}`` (TOTP or
recovery code) then creates the session (cookies as in api/auth.py) and
returns ``{ok: true, next, redirect}``. Attempts are rate limited per IP and per user.
"""

import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.auth import login_rate_limit, session_json
from fencepost_control.api.deps import Actor, get_actor, get_db
from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.emails.messages import mfa_locked_email
from fencepost_control.models import Membership, MfaRecoveryCode, User
from fencepost_control.schemas import MfaCode
from fencepost_control.services import locale as loc
from fencepost_control.services import mfa, sessions
from fencepost_control.services.accounts import safe_next
from fencepost_control.services.ratelimit import enforce
from fencepost_control.services.security import audit, mfa_challenge_serializer, sha256_hex

log = logging.getLogger("fencepost.mfa")

router = APIRouter(prefix="/auth/mfa", tags=["auth"])

#: Second-factor attempts per user per 5 minutes (a 6-digit code has 10^6 values).
ATTEMPTS_PER_USER = 5
ATTEMPT_WINDOW_S = 5 * 60


def _user(actor: Actor) -> User:
    if actor.user is None:
        raise HTTPException(status_code=403, detail="MFA belongs to users, not tokens")
    return actor.user


async def _audit_user(db: AsyncSession, user: User, action: str) -> None:
    org_ids = (
        await db.scalars(select(Membership.org_id).where(Membership.user_id == user.id))
    ).all()
    for org_id in org_ids:
        audit(db, org_id, user.email, action, user.id)


async def _remaining_codes(db: AsyncSession, user_id: str) -> int:
    return await db.scalar(
        select(func.count())
        .select_from(MfaRecoveryCode)
        .where(MfaRecoveryCode.user_id == user_id, MfaRecoveryCode.used_at.is_(None))
    )


async def _issue_recovery_codes(db: AsyncSession, user_id: str) -> list[str]:
    await db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user_id))
    codes = mfa.new_recovery_codes()
    for code in codes:
        db.add(MfaRecoveryCode(user_id=user_id, code_hash=sha256_hex(code)))
    return codes


def _secret(settings: Settings, user: User) -> str | None:
    if not user.totp_secret:
        return None
    return mfa.decrypt_secret(settings.secret_key, user.totp_secret)


async def check_second_factor(
    db: AsyncSession, settings: Settings, user: User, code: str, allow_recovery: bool = True
) -> bool:
    """Accept a fresh TOTP code (replay-safe) or an unused recovery code.

    Both are claimed with a conditional UPDATE, so two requests racing with
    the same code cannot both pass.
    """
    secret = _secret(settings, user)
    if secret is not None:
        step = mfa.verify_code(secret, code, user.totp_last_step)
        if step is not None:
            claimed = await db.execute(
                update(User)
                .where(
                    User.id == user.id,
                    or_(User.totp_last_step.is_(None), User.totp_last_step < step),
                )
                .values(totp_last_step=step)
                .execution_options(synchronize_session=False)
            )
            if claimed.rowcount == 1:
                user.totp_last_step = step
                return True
            return False
    if allow_recovery:
        claimed = await db.execute(
            update(MfaRecoveryCode)
            .where(
                MfaRecoveryCode.user_id == user.id,
                MfaRecoveryCode.code_hash == sha256_hex(mfa.normalize_recovery_code(code)),
                MfaRecoveryCode.used_at.is_(None),
            )
            .values(used_at=utcnow())
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount == 1:
            return True
    return False


#: Wrong second-factor codes per user per day before code sign-in pauses for
#: the rest of that day (on top of ATTEMPTS_PER_USER per 5 minutes).
LOCK_FAILURES = 10
LOCK_WINDOW_S = 24 * 60 * 60


async def _attempt_limit(request: Request, user_id: str) -> None:
    limiter = request.app.state.rate_limiter
    if limiter.enabled:
        failed = await limiter.peek("mfa-fail", user_id, LOCK_WINDOW_S)
        if failed.count >= LOCK_FAILURES:
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Try again later.",
                headers={"Retry-After": str(failed.retry_after)},
            )
    await enforce(request, "mfa-user", user_id, ATTEMPTS_PER_USER, ATTEMPT_WINDOW_S)


async def record_failure(request: Request, db: AsyncSession, user: User) -> None:
    """Count a wrong code; at LOCK_FAILURES the account is told (once per pause)."""
    limiter = request.app.state.rate_limiter
    if not limiter.enabled:
        return
    hit = await limiter.hit("mfa-fail", user.id, LOCK_WINDOW_S)
    if hit.count != LOCK_FAILURES:
        return
    settings: Settings = request.app.state.settings
    now = utcnow()
    until = now + timedelta(seconds=hit.retry_after)
    await _audit_user(db, user, "user.mfa_locked")
    await db.commit()
    mail = mfa_locked_email(settings, user.email, LOCK_FAILURES, now, until, loc.pick(user.locale))
    try:
        await request.app.state.emailer.send(user.email, mail.subject, mail.text, html=mail.html)
    except Exception:
        log.warning("mfa lock notice to %s failed", user.id)


async def second_factor_or_400(
    request: Request, db: AsyncSession, user: User, code: str, allow_recovery: bool = True
) -> None:
    """Attempt limits, the check, failure counting: every place that asks for a code."""
    await _attempt_limit(request, user.id)
    settings: Settings = request.app.state.settings
    if not await check_second_factor(db, settings, user, code, allow_recovery=allow_recovery):
        await record_failure(request, db, user)
        raise HTTPException(status_code=400, detail="Invalid code")


@router.get("")
async def mfa_status(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)):
    user = _user(actor)
    enabled = user.totp_enabled_at is not None
    return {
        "enabled": enabled,
        "pending": bool(user.totp_secret) and not enabled,
        "recovery_codes_remaining": await _remaining_codes(db, user.id) if enabled else 0,
    }


@router.post("/enroll")
async def enroll(
    request: Request, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    user = _user(actor)
    if user.totp_enabled_at is not None:
        raise HTTPException(status_code=409, detail="Two-factor authentication is already on")
    settings: Settings = request.app.state.settings
    secret = mfa.new_secret()
    user.totp_secret = mfa.encrypt_secret(settings.secret_key, secret)
    user.totp_last_step = None
    await db.commit()
    uri = mfa.otpauth_uri(secret, user.email)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": mfa.qr_svg_data_uri(uri)}


@router.post("/activate")
async def activate(
    body: MfaCode,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _user(actor)
    settings: Settings = request.app.state.settings
    if user.totp_enabled_at is not None:
        raise HTTPException(status_code=409, detail="Two-factor authentication is already on")
    if _secret(settings, user) is None:
        raise HTTPException(status_code=409, detail="Start enrollment first")
    await second_factor_or_400(request, db, user, body.code, allow_recovery=False)
    user.totp_enabled_at = utcnow()
    if actor.session is not None:
        actor.session.mfa_verified_at = user.totp_enabled_at
    codes = await _issue_recovery_codes(db, user.id)
    await _audit_user(db, user, "user.mfa_enabled")
    await db.commit()
    # Sessions opened before MFA was on never passed it: end them.
    await sessions.revoke_all(db, user.id, keep_id=actor.session.id if actor.session else None)
    return {"enabled": True, "recovery_codes": codes}


@router.post("/recovery-codes")
async def regenerate_codes(
    body: MfaCode,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _user(actor)
    if user.totp_enabled_at is None:
        raise HTTPException(status_code=409, detail="Two-factor authentication is off")
    await second_factor_or_400(request, db, user, body.code)
    codes = await _issue_recovery_codes(db, user.id)
    await _audit_user(db, user, "user.mfa_recovery_codes_regenerated")
    await db.commit()
    return {"recovery_codes": codes}


@router.post("/disable", status_code=204)
async def disable(
    body: MfaCode,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    user = _user(actor)
    if user.totp_enabled_at is None:
        raise HTTPException(status_code=409, detail="Two-factor authentication is off")
    await second_factor_or_400(request, db, user, body.code)
    user.totp_secret = None
    user.totp_enabled_at = None
    user.totp_last_step = None
    await db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user.id))
    await _audit_user(db, user, "user.mfa_disabled")
    await db.commit()


@router.post("/verify", dependencies=[Depends(login_rate_limit)])
async def verify_login(body: MfaCode, request: Request, db: AsyncSession = Depends(get_db)):
    """Second login step: TOTP or recovery code for the pending ``fp_mfa`` challenge."""
    settings: Settings = request.app.state.settings
    challenge = request.cookies.get(settings.mfa_cookie_name)
    try:
        data = mfa_challenge_serializer(settings.secret_key).loads(
            challenge or "", max_age=settings.mfa_challenge_max_age
        )
    except (BadSignature, SignatureExpired) as exc:
        raise HTTPException(status_code=401, detail="Sign-in expired, start again") from exc
    user = await db.get(User, data.get("user_id"))
    if user is None or user.totp_enabled_at is None:
        raise HTTPException(status_code=401, detail="Sign-in expired, start again")
    await second_factor_or_400(request, db, user, body.code)
    await db.commit()
    next_path = safe_next(data.get("next"))
    redirect = settings.dashboard_url.rstrip("/") + next_path
    return await session_json(
        request, db, user, {"ok": True, "next": next_path, "redirect": redirect}, mfa_verified=True
    )
