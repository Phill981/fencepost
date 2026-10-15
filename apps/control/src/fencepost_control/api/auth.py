"""Auth: email magic link, GitHub OAuth, server-side sessions, CSRF token.

Cookies (names get a ``__Host-`` prefix when FENCEPOST_ENVIRONMENT=production,
which also makes them ``Secure``; all are ``Path=/``, no ``Domain``,
``SameSite=Lax``):

* session (``fp_session``) — HttpOnly, signed ``{"sid": …}``; the session
  itself lives in ``user_sessions`` and is checked on every request.
* ``fp_csrf`` — readable by JavaScript on purpose: the double-submit CSRF
  token the SPA echoes in ``X-CSRF-Token`` (middleware.py). Also served by
  ``GET /auth/csrf`` for a dashboard on another origin.
* ``fp_mfa`` — HttpOnly, 5 minutes: the pending second login step of a user
  with TOTP enabled (api/mfa.py).
"""

import logging
from datetime import timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, SignatureExpired
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db
from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.models import Membership, Org, User
from fencepost_control.schemas import MagicLinkRequest, MeOut
from fencepost_control.services import sessions
from fencepost_control.services.ratelimit import client_ip, enforce
from fencepost_control.services.security import (
    csrf_token_for,
    magic_link_serializer,
    mfa_challenge_serializer,
    sha256_hex,
    sign_session,
)

log = logging.getLogger("fencepost.auth")

router = APIRouter(prefix="/auth", tags=["auth"])

LOGIN_WINDOW_S = 10 * 60
EMAIL_WINDOW_S = 15 * 60


def _cookie_kwargs(settings: Settings) -> dict:
    return {"path": "/", "samesite": "lax", "secure": settings.secure_cookies}


async def login_rate_limit(request: Request) -> None:
    """Per-IP ceiling on every sign-in step (magic link, callback, OAuth, MFA)."""
    settings: Settings = request.app.state.settings
    await enforce(
        request, "login-ip", client_ip(request), settings.rate_limit_login_per_ip, LOGIN_WINDOW_S
    )


def _set_session_cookie(response: Response, settings: Settings, secret: str) -> None:
    response.set_cookie(
        settings.session_cookie_name,
        sign_session(settings.secret_key, {"sid": secret}),
        max_age=settings.session_max_age,
        httponly=True,
        **_cookie_kwargs(settings),
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf_token_for(settings.secret_key, secret),
        max_age=settings.session_max_age,
        httponly=False,  # the SPA must read it to echo it
        **_cookie_kwargs(settings),
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    for name in (
        settings.session_cookie_name,
        settings.csrf_cookie_name,
        settings.mfa_cookie_name,
    ):
        response.delete_cookie(name, **_cookie_kwargs(settings))


async def start_session(request: Request, response: Response, db: AsyncSession, user: User):
    """Create a server-side session for ``user`` and set its cookies on ``response``."""
    settings: Settings = request.app.state.settings
    secret = await sessions.create_session(db, settings, user, request.headers.get("user-agent"))
    _set_session_cookie(response, settings, secret)
    response.delete_cookie(settings.mfa_cookie_name, **_cookie_kwargs(settings))


async def _finish_login(request: Request, db: AsyncSession, user: User) -> Response:
    """Session + redirect, or — with TOTP enabled — the pending second step."""
    settings: Settings = request.app.state.settings
    if user.totp_enabled_at is not None:
        response = RedirectResponse(f"{settings.dashboard_url}/login?mfa=1", status_code=302)
        response.set_cookie(
            settings.mfa_cookie_name,
            mfa_challenge_serializer(settings.secret_key).dumps({"user_id": user.id}),
            max_age=settings.mfa_challenge_max_age,
            httponly=True,
            **_cookie_kwargs(settings),
        )
        return response
    response = RedirectResponse(settings.dashboard_url, status_code=302)
    await start_session(request, response, db, user)
    return response


async def _login_user(db: AsyncSession, email: str) -> User:
    """Fetch or create the user; first login creates a personal org with a growth trial."""
    email = email.strip().lower()
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email)
        db.add(user)
        await db.flush()
        org = Org(
            name=f"{email.split('@')[0]}'s org",
            plan="growth",
            trial_ends_at=utcnow() + timedelta(days=14),
        )
        db.add(org)
        await db.flush()
        db.add(Membership(user_id=user.id, org_id=org.id, role="owner"))
        await db.commit()
    return user


@router.post("/magic-link", dependencies=[Depends(login_rate_limit)])
async def request_magic_link(body: MagicLinkRequest, request: Request):
    settings = request.app.state.settings
    # Per address too: one IP range must not be able to flood someone's inbox.
    await enforce(
        request,
        "login-email",
        sha256_hex(body.email.lower()),
        settings.rate_limit_login_per_email,
        EMAIL_WINDOW_S,
    )
    token = magic_link_serializer(settings.secret_key).dumps({"email": body.email.lower()})
    link = f"{settings.base_url}/auth/callback?token={token}"
    await request.app.state.emailer.send(
        body.email,
        "Sign in to Fencepost",
        f"Click to sign in (valid 15 minutes):\n\n{link}\n",
    )
    return {"sent": True}


@router.get("/callback", dependencies=[Depends(login_rate_limit)])
async def magic_link_callback(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    settings = request.app.state.settings
    try:
        data = magic_link_serializer(settings.secret_key).loads(
            token, max_age=settings.magic_link_max_age
        )
    except SignatureExpired as exc:
        raise HTTPException(status_code=400, detail="Magic link expired") from exc
    except BadSignature as exc:
        raise HTTPException(status_code=400, detail="Invalid magic link") from exc

    user = await _login_user(db, data["email"])
    return await _finish_login(request, db, user)


@router.get("/github", dependencies=[Depends(login_rate_limit)])
async def github_login(request: Request):
    settings = request.app.state.settings
    if not (settings.github_client_id and settings.github_client_secret):
        raise HTTPException(
            status_code=503,
            detail=(
                "GitHub OAuth is not configured. Set FENCEPOST_GITHUB_CLIENT_ID and "
                "FENCEPOST_GITHUB_CLIENT_SECRET to enable it."
            ),
        )
    redirect_uri = f"{settings.base_url}/auth/github/callback"
    return RedirectResponse(
        "https://github.com/login/oauth/authorize"
        f"?client_id={settings.github_client_id}&redirect_uri={redirect_uri}&scope=user:email"
    )


@router.get("/github/callback", dependencies=[Depends(login_rate_limit)])
async def github_callback(code: str, request: Request, db: AsyncSession = Depends(get_db)):
    settings = request.app.state.settings
    if not (settings.github_client_id and settings.github_client_secret):
        raise HTTPException(status_code=503, detail="GitHub OAuth is not configured.")
    async with httpx.AsyncClient(timeout=10) as client:
        token_resp = await client.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "code": code,
            },
        )
        token_resp.raise_for_status()
        access_token = token_resp.json().get("access_token")
        if not access_token:
            raise HTTPException(status_code=400, detail="GitHub code exchange failed")
        emails_resp = await client.get(
            "https://api.github.com/user/emails",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        emails_resp.raise_for_status()
        primary = next(
            (e["email"] for e in emails_resp.json() if e.get("primary") and e.get("verified")),
            None,
        )
    if not primary:
        raise HTTPException(status_code=400, detail="No verified primary email on GitHub account")
    user = await _login_user(db, primary)
    return await _finish_login(request, db, user)


def _session_secret(request: Request) -> str | None:
    data = getattr(request.state, "session", None) or {}
    return data.get("sid")


def _users_only(actor: Actor) -> User:
    if actor.user is None:
        raise HTTPException(status_code=403, detail="Sessions belong to users, not tokens")
    return actor.user


@router.post("/logout")
async def logout(request: Request, db: AsyncSession = Depends(get_db)):
    """End this session server-side: a copy of the cookie stops working too."""
    await sessions.revoke(db, _session_secret(request))
    response = Response(status_code=204)
    clear_auth_cookies(response, request.app.state.settings)
    return response


@router.post("/logout-all")
async def logout_all(
    request: Request, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    """Revoke every session of the signed-in user, this one included."""
    user = _users_only(actor)
    revoked = await sessions.revoke_all(db, user.id)
    response = Response(status_code=204, headers={"X-Revoked-Sessions": str(revoked)})
    clear_auth_cookies(response, request.app.state.settings)
    return response


@router.get("/sessions")
async def list_sessions(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)):
    user = _users_only(actor)
    current = actor.session.id if actor.session else None
    return [
        {
            "id": s.id,
            "created_at": s.created_at,
            "last_seen_at": s.last_seen_at,
            "expires_at": s.expires_at,
            "user_agent": s.user_agent,
            "current": s.id == current,
        }
        for s in await sessions.list_live(db, user.id)
    ]


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(
    session_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    user = _users_only(actor)
    if not await sessions.revoke_by_id(db, user.id, session_id):
        raise HTTPException(status_code=404, detail="Session not found")


@router.get("/csrf")
async def csrf(request: Request):
    """The CSRF token bound to the caller's session cookie (null without one)."""
    settings = request.app.state.settings
    secret = _session_secret(request)
    return {"token": csrf_token_for(settings.secret_key, secret) if secret else None}


@router.get("/me", response_model=MeOut)
async def me(actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)):
    if actor.user is None:
        org = await db.get(Org, actor.mgmt_org_id)
        return MeOut(
            id="mgmt-token",
            email="",
            orgs=[{"id": org.id, "name": org.name, "role": "admin"}] if org else [],
        )
    rows = (
        await db.execute(
            select(Org, Membership.role)
            .join(Membership, Membership.org_id == Org.id)
            .where(Membership.user_id == actor.user.id)
        )
    ).all()
    return MeOut(
        id=actor.user.id,
        email=actor.user.email,
        orgs=[{"id": o.id, "name": o.name, "plan": o.plan, "role": r} for o, r in rows],
        mfa_enabled=actor.user.totp_enabled_at is not None,
    )
