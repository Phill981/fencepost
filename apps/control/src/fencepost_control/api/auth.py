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

import base64
import hashlib
import hmac
import logging
import secrets
from functools import cache
from urllib.parse import quote, unquote, urlencode
from zoneinfo import available_timezones as _zones

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from itsdangerous import BadSignature
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.billing import has_live_subscription
from fencepost_control.api.deps import Actor, get_actor, get_db
from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.emails.messages import magic_link_email
from fencepost_control.models import EmailSuppression, Membership, Org, Site, User
from fencepost_control.schemas import (
    CompanyRequest,
    MagicLinkRequest,
    MeOut,
    MeUpdate,
    ProfileUpdate,
    SignupRequest,
    TourRequest,
    VerifyRequest,
)
from fencepost_control.services import accounts, email_change, notify_prefs, org_mfa, sessions
from fencepost_control.services import locale as loc
from fencepost_control.services import signup as su
from fencepost_control.services.emailer import EmailDeliveryError
from fencepost_control.services.plans import entitlements, normalize_plan
from fencepost_control.services.ratelimit import client_ip, enforce
from fencepost_control.services.security import (
    csrf_token_for,
    github_signup_serializer,
    github_state_serializer,
    mfa_challenge_serializer,
    sha256_hex,
    sign_session,
)

log = logging.getLogger("fencepost.auth")

router = APIRouter(prefix="/auth", tags=["auth"])

NEXT_COOKIE = "fp_next"  # where to land after the GitHub round trip
# Sign-up's "Continue with GitHub" carries the consent + newsletter choice
# through the round trip (signed, 10 minutes).
GITHUB_SIGNUP_COOKIE = "fp_gh_signup"
# OAuth state + PKCE verifier of the round trip this browser started (signed).
GITHUB_STATE_COOKIE = "fp_gh_state"
GITHUB_STATE_REFUSED = "This GitHub sign-in did not start in this browser or took too long."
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
        sha256_hex(email),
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
    secret = await sessions.create_session(
        db,
        settings,
        user,
        request.headers.get("user-agent"),
        ip_prefix=su.ip_prefix(client_ip(request)),
    )
    _set_session_cookie(response, settings, secret)
    response.delete_cookie(settings.mfa_cookie_name, **_cookie_kwargs(settings))


async def session_json(
    request: Request, db: AsyncSession, user: User, payload: dict, mfa_verified: bool = False
) -> JSONResponse:
    """A JSON answer that signs ``user`` in; it carries the session's CSRF token
    because a dashboard on another origin cannot read the ``fp_csrf`` cookie."""
    settings: Settings = request.app.state.settings
    secret = await sessions.create_session(
        db,
        settings,
        user,
        request.headers.get("user-agent"),
        mfa_verified=mfa_verified,
        ip_prefix=su.ip_prefix(client_ip(request)),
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
        "github": bool(settings.github_client_id and settings.github_client_secret),
        "environment": settings.environment,
        "dev_links": accounts.dev_links_enabled(settings),
        "block_disposable_emails": settings.block_disposable_emails,
    }


def _field_error(exc: su.SignupError) -> HTTPException:
    return HTTPException(status_code=422, detail=exc.detail())


def _checked_email(settings: Settings, raw: str) -> str:
    """Normalised address; 422 for a malformed one or a throwaway-mail domain."""
    try:
        email = su.normalize_email(raw)
    except su.SignupError as exc:
        raise _field_error(exc) from exc
    if settings.block_disposable_emails and su.is_disposable(email):
        raise _field_error(
            su.SignupError(
                "email",
                "disposable_email",
                "Please use your work email; throwaway addresses are not accepted.",
            )
        )
    return email


async def _deliver(request: Request, email: str, mail) -> None:
    try:
        await request.app.state.emailer.send(email, mail.subject, mail.text, html=mail.html)
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "email_failed",
                "message": "We could not send the email just now. Try again in a minute.",
            },
        ) from exc


def _link_response(settings, token: str) -> dict:
    body: dict = {"sent": True}
    if accounts.dev_links_enabled(settings):
        body["dev_link"] = accounts.link_url(settings, token)
    return body


def _requested_locale(request: Request, sent: str | None) -> str | None:
    """The dashboard's language for this request; None when nothing says (stays unset)."""
    return loc.normalize(sent) or loc.from_accept_language(request.headers.get("accept-language"))


@router.post("/magic-link", dependencies=[Depends(login_rate_limit)])
async def request_magic_link(
    body: MagicLinkRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    settings = request.app.state.settings
    email = _checked_email(settings, body.email)
    await _email_rate_limit(request, email)
    requested = _requested_locale(request, body.locale)
    token = accounts.issue_link_token(settings, email, body.next, locale=requested)
    link = accounts.link_url(settings, token)
    # Opening a sign-in link for an unknown address creates the account (no
    # org: sign-up step 2 follows), so those get the sign-up wording; the
    # response is the same either way.
    stored = await db.execute(select(User.id, User.locale).where(User.email == email))
    row = stored.first()
    new_user = row is None
    locale = loc.pick(row.locale if row else None, requested)
    mail = magic_link_email(settings, email, link, new_user=new_user, locale=locale)
    await _deliver(request, email, mail)
    return _link_response(settings, token)


@router.post("/signup", dependencies=[Depends(login_rate_limit)])
async def signup(body: SignupRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Sign-up step 1: email a link that creates the account when opened.

    Nothing is created before the address is proven. The link carries the
    names, the consent (time, IP prefix, UA hash — written as consent rows
    when the account is created) and the newsletter choice. An address that
    already has an account gets a plain sign-in link; the response is the
    same either way, so sign-up cannot be used to probe for accounts.
    """
    settings = request.app.state.settings
    if not body.accept_terms:
        raise _field_error(
            su.SignupError("accept_terms", "terms_required", "Accept the terms and privacy policy")
        )
    try:
        first = su.clean_name("first_name", body.first_name)
        last = su.clean_name("last_name", body.last_name)
    except su.SignupError as exc:
        raise _field_error(exc) from exc
    email = _checked_email(settings, body.email)
    await _email_rate_limit(request, email)
    requested = _requested_locale(request, body.locale)
    exists = (await db.execute(select(User.id, User.locale).where(User.email == email))).first()
    if exists:
        # An account that picked a paid plan on the pricing page lands in its
        # Billing screen with that checkout opened; the wizard is for new orgs.
        next_path = body.next
        if body.plan and body.plan != "free":
            next_path = f"/billing?checkout={body.plan}"
        token = accounts.issue_link_token(settings, email, next_path)
        mail = magic_link_email(
            settings,
            email,
            accounts.link_url(settings, token),
            already_registered=True,
            locale=loc.pick(exists.locale, requested),
        )
    else:
        signup_data = {
            "first_name": first,
            "last_name": last,
            "consent": True,
            "consent_at": utcnow().isoformat(),
            "consent_meta": accounts.consent_meta(
                client_ip(request), request.headers.get("user-agent")
            ),
            "marketing": body.marketing_opt_in,
        }
        if body.plan:
            signup_data["plan"] = body.plan
        token = accounts.issue_link_token(
            settings, email, body.next, signup=signup_data, locale=requested
        )
        mail = magic_link_email(
            settings,
            email,
            accounts.link_url(settings, token),
            new_user=True,
            first_name=first,
            locale=loc.pick(requested),
        )
    await _deliver(request, email, mail)
    return _link_response(settings, token)


@router.post("/signup/company", status_code=201)
async def signup_company(
    body: CompanyRequest,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    """Sign-up step 2: the company. Creates the first org and starts the trial.

    Only for a signed-in user without an org (409 otherwise). Accounts that a
    sign-in link or GitHub created also send their names and the consent here.
    """
    settings: Settings = request.app.state.settings
    user = _users_only(actor)
    if await accounts.has_org(db, user.id):
        raise HTTPException(
            status_code=409,
            detail={"code": "has_org", "message": "This account already has an organisation."},
        )
    consent_missing = not await accounts.has_consent(db, user.id)
    try:
        if consent_missing and not body.accept_terms:
            raise su.SignupError(
                "accept_terms", "terms_required", "Accept the terms and privacy policy"
            )
        first = su.clean_name("first_name", body.first_name or user.first_name)
        last = su.clean_name("last_name", body.last_name or user.last_name)
        company_name = su.clean_name("company_name", body.company_name, 200)
        website = su.normalize_website(body.website)
        country = su.check_country(body.country)
        vat_id = su.normalize_vat(country, body.vat_id)
        goals = su.check_goals(list(body.primary_goals))
    except su.SignupError as exc:
        raise _field_error(exc) from exc
    user.first_name, user.last_name = first, last
    user.name = su.display_name(first, last)
    if consent_missing:
        await accounts.record_consents(
            db,
            user,
            "signup",
            accounts.consent_meta(client_ip(request), request.headers.get("user-agent")),
        )
    if body.marketing_opt_in is not None:
        accounts.set_marketing(user, body.marketing_opt_in)
    org = await accounts.complete_company(
        db,
        settings,
        user,
        company_name=company_name,
        website=website,
        country=country,
        vat_id=vat_id,
        company_size=body.company_size,
        primary_goals=goals,
        job_role=body.job_role,
        heard_about=(body.heard_about or "").strip() or None,
        intended_plan=body.plan,
    )
    return {
        "org": {
            "id": org.id,
            "name": org.name,
            "plan": org.plan,
            "intended_plan": org.intended_plan,
            "region": org.region,
            "website": org.website,
        },
        "next": "/onboarding",
    }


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


@router.post("/verify/preview", dependencies=[Depends(login_rate_limit)])
async def preview_link(body: VerifyRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """The address a sign-in link signs in as, without redeeming it.

    The dashboard asks before redeeming a link this browser did not request,
    so a link someone else sent cannot sign a person into a foreign account
    unnoticed (login CSRF).
    """
    try:
        return await accounts.preview_link(db, request.app.state.settings, body.token)
    except accounts.LinkError as exc:
        raise _link_error(exc) from exc


@router.get("/callback")
async def magic_link_callback(token: str, request: Request):
    """Old link shape: never redeems on a GET; hands the token to the confirm page."""
    return RedirectResponse(accounts.link_url(request.app.state.settings, quote(token)), 302)


@router.get("/github", dependencies=[Depends(login_rate_limit)])
async def github_login(
    request: Request,
    next: str | None = None,
    accept_terms: bool = False,
    marketing: bool = False,
):
    """Start the GitHub round trip. From sign-up, ``accept_terms=1`` (the form's
    checkbox) and ``marketing`` travel in a signed cookie; a new account then
    gets consent rows with ``source='github'``. Without them, step 2 asks."""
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
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    query = urlencode({
        "client_id": settings.github_client_id,
        "redirect_uri": redirect_uri,
        "scope": "user:email",
        "state": state,
        "code_challenge": challenge.decode().rstrip("="),
        "code_challenge_method": "S256",
    })
    response = RedirectResponse(f"https://github.com/login/oauth/authorize?{query}")
    cookie = {
        "max_age": 600,
        "httponly": True,
        "samesite": "lax",
        "secure": settings.secure_cookies,
    }
    response.set_cookie(
        GITHUB_STATE_COOKIE,
        github_state_serializer(settings.secret_key).dumps({"state": state, "verifier": verifier}),
        **cookie,
    )
    response.set_cookie(NEXT_COOKIE, quote(accounts.safe_next(next), safe=""), **cookie)
    if accept_terms:
        meta = accounts.consent_meta(client_ip(request), request.headers.get("user-agent"))
        payload = {"consent_at": utcnow().isoformat(), "meta": meta, "marketing": marketing}
        signed = github_signup_serializer(settings.secret_key).dumps(payload)
        response.set_cookie(GITHUB_SIGNUP_COOKIE, signed, **cookie)
    else:
        response.delete_cookie(GITHUB_SIGNUP_COOKIE)
    return response


def _github_signup(request: Request, settings: Settings) -> dict | None:
    raw = request.cookies.get(GITHUB_SIGNUP_COOKIE)
    if not raw:
        return None
    try:
        data = github_signup_serializer(settings.secret_key).loads(raw, max_age=600)
    except BadSignature:  # expired or tampered: step 2 asks again
        return None
    return data if isinstance(data, dict) else None


def _github_verifier(request: Request, settings: Settings, state: str) -> str:
    """The PKCE verifier of the round trip this browser started; 400 otherwise."""
    refused = HTTPException(status_code=400, detail=GITHUB_STATE_REFUSED)
    raw = request.cookies.get(GITHUB_STATE_COOKIE)
    if not raw or not state:
        raise refused
    try:
        data = github_state_serializer(settings.secret_key).loads(raw, max_age=600)
    except BadSignature as exc:
        raise refused from exc
    expected = data.get("state") if isinstance(data, dict) else None
    verifier = data.get("verifier") if isinstance(data, dict) else None
    if not isinstance(expected, str) or not isinstance(verifier, str):
        raise refused
    if not hmac.compare_digest(expected.encode(), state.encode()):
        raise refused
    return verifier


@router.get("/github/callback", dependencies=[Depends(login_rate_limit)])
async def github_callback(
    code: str, request: Request, state: str = "", db: AsyncSession = Depends(get_db)
):
    settings = request.app.state.settings
    if not (settings.github_client_id and settings.github_client_secret):
        raise HTTPException(status_code=503, detail="GitHub OAuth is not configured.")
    verifier = _github_verifier(request, settings, state)
    async with httpx.AsyncClient(timeout=10) as client:
        token_resp = await client.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "code": code,
                "redirect_uri": f"{settings.base_url}/auth/github/callback",
                "code_verifier": verifier,
            },
        )
        token_resp.raise_for_status()
        access_token = token_resp.json().get("access_token")
        if not access_token:
            raise HTTPException(status_code=400, detail="GitHub code exchange failed")
        gh_headers = {"Authorization": f"Bearer {access_token}"}
        emails_resp = await client.get("https://api.github.com/user/emails", headers=gh_headers)
        emails_resp.raise_for_status()
        primary = next(
            (e["email"] for e in emails_resp.json() if e.get("primary") and e.get("verified")),
            None,
        )
        full_name = None
        try:
            profile_resp = await client.get("https://api.github.com/user", headers=gh_headers)
            if profile_resp.status_code == 200:
                full_name = profile_resp.json().get("name")
        except httpx.HTTPError:
            log.info("GitHub profile unavailable; names are asked in step 2")
    if not primary:
        raise HTTPException(status_code=400, detail="No verified primary email on GitHub account")
    try:
        email = su.normalize_email(primary)
    except su.SignupError as exc:
        raise HTTPException(status_code=400, detail="GitHub email is not usable") from exc
    first, last = su.split_name(full_name)
    gh = _github_signup(request, settings)
    signup_data = None
    if gh:
        signup_data = {
            "consent": True,
            "consent_at": gh.get("consent_at"),
            "consent_meta": gh.get("meta"),
            "marketing": bool(gh.get("marketing")),
        }
    user, _ = await accounts.login_or_create(
        db,
        settings,
        email,
        signup_data,
        consent_source="github",
        profile={"first_name": first, "last_name": last},
        locale=loc.from_accept_language(request.headers.get("accept-language")),
    )
    next_path = accounts.safe_next(unquote(request.cookies.get(NEXT_COOKIE, "")))
    if (
        accounts.needs_company_step(next_path)
        and not next_path.startswith(accounts.COMPANY_PATH)
        and not await accounts.has_org(db, user.id)
    ):
        next_path = accounts.company_path(next_path)
    response = await _finish_redirect(request, db, user, next_path)
    response.delete_cookie(NEXT_COOKIE)
    response.delete_cookie(GITHUB_SIGNUP_COOKIE)
    response.delete_cookie(GITHUB_STATE_COOKIE)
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
            "created_at": _iso(s.created_at),
            "last_seen_at": _iso(s.last_seen_at),
            "expires_at": _iso(s.expires_at),
            "user_agent": sessions.device_text(s.user_agent),
            "device": sessions.device(s.user_agent),
            "ip_prefix": s.ip_prefix,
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
    user = actor.user
    rows = (
        await db.execute(
            select(Org, Membership.role)
            .join(Membership, Membership.org_id == Org.id)
            .where(Membership.user_id == user.id)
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
    suppressed = await db.get(EmailSuppression, user.email) is not None
    pending = await email_change.pending_for(db, user.id)
    return MeOut(
        id=user.id,
        email=user.email,
        name=user.name,
        first_name=user.first_name,
        last_name=user.last_name,
        job_role=user.job_role,
        heard_about=user.heard_about,
        email_verified_at=_iso(user.email_verified_at),
        marketing_opt_in=bool(user.marketing_opt_in),
        marketing_opt_in_at=_iso(user.marketing_opt_in_at),
        notification_emails=not suppressed,
        is_admin=bool(user.is_admin),
        needs_company=not rows,
        consent_missing=not await accounts.has_consent(db, user.id),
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
                # Company details (sign-up step 2, Settings → Company).
                "region": o.region,
                "country": o.country,
                "vat_id": o.vat_id,
                "website": o.website,
                "company_size": o.company_size,
                "primary_goals": o.primary_goals or [],
                # Org-wide two-factor requirement (services/org_mfa.py).
                **org_mfa.org_status(o, user),
            }
            for o, r in rows
        ],
        mfa_enabled=user.totp_enabled_at is not None,
        mfa_restricted=any(org_mfa.is_restricted(o, user) for o, _ in rows),
        mfa_deadline=_earliest_deadline([o for o, _ in rows], user),
        csrf_token=csrf_token_for(request.app.state.settings.secret_key, _session_secret(request)),
        tour_completed_at=_iso(user.tour_completed_at),
        locale=loc.normalize(user.locale),
        timezone=user.timezone,
        pending_email=(
            {"email": pending.new_email, "expires_at": _iso(pending.expires_at)}
            if pending
            else None
        ),
    )


def _earliest_deadline(orgs: list[Org], user: User) -> str | None:
    """When the first org that requires two-factor locks this user out (none: null)."""
    if user.totp_enabled_at is not None:
        return None
    dues = [d for d in (org_mfa.deadline(o) for o in orgs) if d is not None]
    return _iso(min(dues)) if dues else None


@router.patch("/me", response_model=MeOut)
async def update_me(
    body: MeUpdate,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    """The signed-in user's language (app + emails); ``null`` = follow the browser."""
    user = _users_only(actor)
    if "locale" in body.model_fields_set:
        user.locale = body.locale
    await db.commit()
    return await me(request, actor, db)


@router.patch("/profile", response_model=MeOut)
async def update_profile(
    body: ProfileUpdate,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    """Settings → Profile: names, role, heard-about, newsletter, timezone, notifications."""
    user = _users_only(actor)
    try:
        if body.first_name is not None:
            user.first_name = su.clean_name("first_name", body.first_name)
        if body.last_name is not None:
            user.last_name = su.clean_name("last_name", body.last_name)
    except su.SignupError as exc:
        raise _field_error(exc) from exc
    user.name = su.display_name(user.first_name, user.last_name) or user.name
    if body.job_role is not None:
        user.job_role = body.job_role
    if body.heard_about is not None:
        user.heard_about = body.heard_about.strip() or None
    if body.marketing_opt_in is not None:
        accounts.set_marketing(user, body.marketing_opt_in)
    if body.timezone is not None:
        zone = body.timezone.strip()
        if zone and zone not in available_timezones():
            raise _field_error(su.SignupError("timezone", "timezone", "Unknown time zone"))
        user.timezone = zone or None
    if body.notification_emails is not None:
        await notify_prefs.set_all(db, user.email, body.notification_emails)
    await db.commit()
    return await me(request, actor, db)


@cache
def available_timezones() -> frozenset[str]:
    return frozenset(_zones())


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
