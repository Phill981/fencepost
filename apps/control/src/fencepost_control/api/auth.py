"""Auth: sign-in links (single use), sign-up, GitHub OAuth, sessions, CSRF token.

Cookies (names get a ``__Host-`` prefix when FENCEPOST_ENVIRONMENT=production,
which also makes them ``Secure``; all are ``Path=/``, no ``Domain``,
``SameSite=Lax``):

* session (``fp_session``) — HttpOnly, signed ``{"sid": …}``; the session
  itself lives in ``user_sessions`` and is checked on every request.
* ``fp_csrf`` — readable by JavaScript on purpose: the double-submit CSRF
  token the SPA echoes in ``X-CSRF-Token`` (middleware.py). Also served by
  ``GET /auth/csrf`` for a dashboard on another origin.
* ``fp_mfa`` — HttpOnly, 5 minutes: the pending second login step of a user
  with TOTP enabled (api/mfa.py). Every way in — ``POST /auth/verify``,
  ``GET /auth/callback``, the GitHub callback — stops there for such a user.
"""

import logging
from urllib.parse import quote, unquote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.billing import has_live_subscription
from fencepost_control.api.deps import Actor, get_actor, get_db
from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.emails.messages import magic_link_email
from fencepost_control.models import Membership, Org, Site, User
from fencepost_control.schemas import (
    MagicLinkRequest,
    MeOut,
    SignupRequest,
    TourRequest,
    VerifyRequest,
)
from fencepost_control.services import accounts, sessions
from fencepost_control.services.plans import entitlements, normalize_plan
from fencepost_control.services.ratelimit import client_ip, enforce
from fencepost_control.services.security import (
    csrf_token_for,
    mfa_challenge_serializer,
    sha256_hex,
    sign_session,
)

log = logging.getLogger("fencepost.auth")

router = APIRouter(prefix="/auth", tags=["auth"])

NEXT_COOKIE = "fp_next"  # where to land after the GitHub round trip
LOGIN_WINDOW_S = 10 * 60
EMAIL_WINDOW_S = 15 * 60


def _cookie_kwargs(settings: Settings) -> dict:
    return {"path": "/", "samesite": "lax", "secure": settings.secure_cookies}


async def login_rate_limit(request: Request) -> None:
    """Per-IP ceiling on every sign-in step (links, sign-up, verify, OAuth, MFA)."""
    settings: Settings = request.app.state.settings
    await enforce(
        request, "login-ip", client_ip(request), settings.rate_limit_login_per_ip, LOGIN_WINDOW_S
    )


async def _email_rate_limit(request: Request, email: str) -> None:
    # Per address too: one IP range must not be able to flood someone's inbox.
    settings: Settings = request.app.state.settings
    await enforce(
        request,
        "login-email",
        sha256_hex(email.strip().lower()),
        settings.rate_limit_login_per_email,
        EMAIL_WINDOW_S,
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


async def session_json(
    request: Request, db: AsyncSession, user: User, payload: dict, mfa_verified: bool = False
) -> JSONResponse:
    """A JSON answer that signs ``user`` in; it carries the session's CSRF token
    because a dashboard on another origin cannot read the ``fp_csrf`` cookie."""
    settings: Settings = request.app.state.settings
    secret = await sessions.create_session(
        db, settings, user, request.headers.get("user-agent"), mfa_verified=mfa_verified
    )
    response = JSONResponse({**payload, "csrf_token": csrf_token_for(settings.secret_key, secret)})
    _set_session_cookie(response, settings, secret)
    response.delete_cookie(settings.mfa_cookie_name, **_cookie_kwargs(settings))
    return response


def _set_mfa_challenge(response: Response, settings: Settings, user: User, next_path: str):
    response.set_cookie(
        settings.mfa_cookie_name,
        mfa_challenge_serializer(settings.secret_key).dumps(
            {"user_id": user.id, "next": next_path}
        ),
        max_age=settings.mfa_challenge_max_age,
        httponly=True,
        **_cookie_kwargs(settings),
    )


def mfa_login_url(settings: Settings, next_path: str) -> str:
    return (
        f"{settings.dashboard_url.rstrip('/')}/login/verify?mfa=1"
        f"&next={quote(accounts.safe_next(next_path), safe='')}"
    )


async def _finish_redirect(
    request: Request, db: AsyncSession, user: User, next_path: str
) -> Response:
    """Session + redirect to ``next``, or — with TOTP enabled — the second step."""
    settings: Settings = request.app.state.settings
    if user.totp_enabled_at is not None:
        response = RedirectResponse(mfa_login_url(settings, next_path), status_code=302)
        _set_mfa_challenge(response, settings, user, next_path)
        return response
    response = RedirectResponse(_dashboard_redirect(settings, next_path), status_code=302)
    await start_session(request, response, db, user)
    return response


def _dashboard_redirect(settings, next_path: str) -> str:
    return settings.dashboard_url.rstrip("/") + accounts.safe_next(next_path)


@router.get("/config")
async def auth_config(request: Request):
    """What the dashboard needs before anyone signs in. Public: holds no secrets."""
    settings = request.app.state.settings
    return {
        "open_dashboard": settings.open_dashboard,
        "github": bool(settings.github_client_id and settings.github_client_secret),
        "environment": settings.environment,
        "dev_links": accounts.dev_links_enabled(settings),
    }


def _link_response(settings, token: str) -> dict:
    body: dict = {"sent": True}
    if accounts.dev_links_enabled(settings):
        body["dev_link"] = accounts.link_url(settings, token)
    return body


@router.post("/magic-link", dependencies=[Depends(login_rate_limit)])
async def request_magic_link(
    body: MagicLinkRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    settings = request.app.state.settings
    email = body.email.strip().lower()
    await _email_rate_limit(request, email)
    token = accounts.issue_link_token(settings, email, body.next)
    link = accounts.link_url(settings, token)
    # Opening a sign-in link for an unknown address creates the account, so
    # those get the sign-up wording; the response is the same either way.
    new_user = await db.scalar(select(User.id).where(User.email == email)) is None
    mail = magic_link_email(settings, email, link, new_user=new_user)
    await request.app.state.emailer.send(body.email, mail.subject, mail.text, html=mail.html)
    return _link_response(settings, token)


@router.post("/signup", dependencies=[Depends(login_rate_limit)])
async def signup(body: SignupRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Email a link that creates the account (user + org + trial) when opened.

    Nothing is created before the address is proven. An address that already
    has an account gets a plain sign-in link; the response is the same either
    way, so sign-up cannot be used to probe for accounts.
    """
    settings = request.app.state.settings
    if not body.accept_terms:
        raise HTTPException(status_code=422, detail="Accept the terms and privacy policy")
    name, org_name = body.name.strip(), body.org_name.strip()
    if not name or not org_name:
        raise HTTPException(status_code=422, detail="Name and organisation are required")
    email = body.email.strip().lower()
    await _email_rate_limit(request, email)
    exists = await db.scalar(select(User.id).where(User.email == email))
    if exists:
        # An account that picked a paid plan on the pricing page lands in its
        # Billing screen with that checkout opened; the wizard is for new orgs.
        next_path = body.next
        if body.plan and body.plan != "free":
            next_path = f"/billing?checkout={body.plan}"
        token = accounts.issue_link_token(settings, email, next_path)
        mail = magic_link_email(
            settings, email, accounts.link_url(settings, token), already_registered=True
        )
    else:
        signup = {"name": name, "org": org_name}
        if body.plan:
            signup["plan"] = body.plan
        token = accounts.issue_link_token(settings, email, body.next, signup=signup)
        mail = magic_link_email(
            settings, email, accounts.link_url(settings, token), new_user=True, org_name=org_name
        )
    await request.app.state.emailer.send(email, mail.subject, mail.text, html=mail.html)
    return _link_response(settings, token)


def _link_error(exc: accounts.LinkError) -> HTTPException:
    return HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message})


@router.post("/verify", dependencies=[Depends(login_rate_limit)])
async def verify_link(
    body: VerifyRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    """Redeem a sign-in link from the dashboard's landing page; sets the session cookie.

    With TOTP enabled the answer is ``{"ok": true, "mfa_required": true, ...}``
    and only the ``fp_mfa`` challenge cookie is set; ``POST /auth/mfa/verify``
    finishes the sign-in.
    """
    settings = request.app.state.settings
    try:
        user, next_path, created = await accounts.redeem_link(db, settings, body.token)
    except accounts.LinkError as exc:
        raise _link_error(exc) from exc
    if user.totp_enabled_at is not None:
        response = JSONResponse(
            {"ok": True, "next": next_path, "created": created, "mfa_required": True}
        )
        _set_mfa_challenge(response, settings, user, next_path)
        return response
    return await session_json(
        request, db, user, {"ok": True, "next": next_path, "created": created}
    )


@router.get("/callback", dependencies=[Depends(login_rate_limit)])
async def magic_link_callback(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Direct redemption (API clients, scripts); the dashboard uses POST /auth/verify."""
    settings = request.app.state.settings
    try:
        user, next_path, _ = await accounts.redeem_link(db, settings, token)
    except accounts.LinkError as exc:
        raise _link_error(exc) from exc
    return await _finish_redirect(request, db, user, next_path)


@router.get("/github", dependencies=[Depends(login_rate_limit)])
async def github_login(request: Request, next: str | None = None):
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
    response = RedirectResponse(
        "https://github.com/login/oauth/authorize"
        f"?client_id={settings.github_client_id}&redirect_uri={redirect_uri}&scope=user:email"
    )
    response.set_cookie(
        NEXT_COOKIE,
        quote(accounts.safe_next(next), safe=""),
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
    )
    return response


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
    user, _ = await accounts.login_or_create(db, settings, primary)
    next_path = unquote(request.cookies.get(NEXT_COOKIE, ""))
    response = await _finish_redirect(request, db, user, next_path)
    response.delete_cookie(NEXT_COOKIE)
    return response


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
async def me(
    request: Request, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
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
    counts = dict(
        (
            await db.execute(
                select(Site.org_id, func.count())
                .where(Site.org_id.in_([o.id for o, _ in rows]))
                .group_by(Site.org_id)
            )
        ).all()
    )
    return MeOut(
        id=actor.user.id,
        email=actor.user.email,
        name=actor.user.name,
        orgs=[
            {
                "id": o.id,
                "name": o.name,
                "plan": normalize_plan(o.plan),
                "features": entitlements(o.plan),
                "role": r,
                "sites": counts.get(o.id, 0),
                # For the onboarding wizard's plan step (api/billing.py has the full view).
                "intended_plan": o.intended_plan,
                "trial_ends_at": o.trial_ends_at.isoformat() + "Z" if o.trial_ends_at else None,
                "subscribed": has_live_subscription(o),
            }
            for o, r in rows
        ],
        mfa_enabled=actor.user.totp_enabled_at is not None,
        csrf_token=csrf_token_for(request.app.state.settings.secret_key, _session_secret(request)),
        tour_completed_at=_iso(actor.user.tour_completed_at),
    )


def _iso(value) -> str | None:
    return value.isoformat() + "Z" if value else None


@router.post("/tour")
async def tour(
    body: TourRequest, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    """The dashboard tour ended: finished or dismissed both mean "do not show it again".

    The dashboard's "Replay tour" runs client-side, so nothing resets this.
    """
    user = _users_only(actor)
    user.tour_completed_at = utcnow()
    await db.commit()
    log.info("tour %s for %s", body.state, user.email)
    return {"state": body.state, "tour_completed_at": _iso(user.tour_completed_at)}
