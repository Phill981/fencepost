"""Auth: email magic link, GitHub OAuth, sessions."""

import logging
from urllib.parse import quote, unquote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db
from fencepost_control.emails.messages import magic_link_email
from fencepost_control.models import Membership, Org, Site, User
from fencepost_control.schemas import MagicLinkRequest, MeOut, SignupRequest, VerifyRequest
from fencepost_control.services import accounts
from fencepost_control.services.security import sign_session

log = logging.getLogger("fencepost.auth")

router = APIRouter(prefix="/auth", tags=["auth"])

NEXT_COOKIE = "fp_next"  # where to land after the GitHub round trip


def _set_session_cookie(request: Request, response: Response, user_id: str) -> None:
    settings = request.app.state.settings
    cookie = sign_session(settings.secret_key, {"user_id": user_id})
    response.set_cookie(
        settings.session_cookie,
        cookie,
        max_age=settings.session_max_age,
        httponly=True,
        samesite="lax",
        secure=settings.environment == "production",
    )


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


@router.post("/magic-link")
async def request_magic_link(
    body: MagicLinkRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    settings = request.app.state.settings
    email = body.email.strip().lower()
    token = accounts.issue_link_token(settings, email, body.next)
    link = accounts.link_url(settings, token)
    # Opening a sign-in link for an unknown address creates the account, so
    # those get the sign-up wording; the response is the same either way.
    new_user = await db.scalar(select(User.id).where(User.email == email)) is None
    mail = magic_link_email(settings, email, link, new_user=new_user)
    await request.app.state.emailer.send(body.email, mail.subject, mail.text, html=mail.html)
    return _link_response(settings, token)


@router.post("/signup")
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
    exists = await db.scalar(select(User.id).where(User.email == email))
    if exists:
        token = accounts.issue_link_token(settings, email, body.next)
        mail = magic_link_email(
            settings, email, accounts.link_url(settings, token), already_registered=True
        )
    else:
        token = accounts.issue_link_token(
            settings, email, body.next, signup={"name": name, "org": org_name}
        )
        mail = magic_link_email(
            settings, email, accounts.link_url(settings, token), new_user=True, org_name=org_name
        )
    await request.app.state.emailer.send(email, mail.subject, mail.text, html=mail.html)
    return _link_response(settings, token)


def _link_error(exc: accounts.LinkError) -> HTTPException:
    return HTTPException(status_code=400, detail={"code": exc.code, "message": exc.message})


@router.post("/verify")
async def verify_link(
    body: VerifyRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    """Redeem a sign-in link from the dashboard's landing page; sets the session cookie."""
    settings = request.app.state.settings
    try:
        user, next_path, created = await accounts.redeem_link(db, settings, body.token)
    except accounts.LinkError as exc:
        raise _link_error(exc) from exc
    response = JSONResponse({"ok": True, "next": next_path, "created": created})
    _set_session_cookie(request, response, user.id)
    return response


@router.get("/callback")
async def magic_link_callback(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Direct redemption (API clients, scripts); the dashboard uses POST /auth/verify."""
    settings = request.app.state.settings
    try:
        user, next_path, _ = await accounts.redeem_link(db, settings, token)
    except accounts.LinkError as exc:
        raise _link_error(exc) from exc
    response = RedirectResponse(_dashboard_redirect(settings, next_path), status_code=302)
    _set_session_cookie(request, response, user.id)
    return response


@router.get("/github")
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
        secure=settings.environment == "production",
    )
    return response


@router.get("/github/callback")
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
    response = RedirectResponse(_dashboard_redirect(settings, next_path), status_code=302)
    response.delete_cookie(NEXT_COOKIE)
    _set_session_cookie(request, response, user.id)
    return response


@router.post("/logout")
async def logout(request: Request):
    settings = request.app.state.settings
    response = Response(status_code=204)
    response.delete_cookie(settings.session_cookie)
    return response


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
            {"id": o.id, "name": o.name, "plan": o.plan, "role": r, "sites": counts.get(o.id, 0)}
            for o, r in rows
        ],
    )
