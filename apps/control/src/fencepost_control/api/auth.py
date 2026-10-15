"""Auth: email magic link, GitHub OAuth, sessions."""

import logging
from datetime import timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, SignatureExpired
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db
from fencepost_control.db import utcnow
from fencepost_control.emails.messages import magic_link_email
from fencepost_control.models import Membership, Org, User
from fencepost_control.schemas import MagicLinkRequest, MeOut
from fencepost_control.services.security import magic_link_serializer, sign_session

log = logging.getLogger("fencepost.auth")

router = APIRouter(prefix="/auth", tags=["auth"])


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


@router.post("/magic-link")
async def request_magic_link(
    body: MagicLinkRequest, request: Request, db: AsyncSession = Depends(get_db)
):
    settings = request.app.state.settings
    email = body.email.strip().lower()
    token = magic_link_serializer(settings.secret_key).dumps({"email": email})
    link = f"{settings.base_url}/auth/callback?token={token}"
    # Same response either way; only the email differs (sign-up vs sign-in).
    new_user = await db.scalar(select(User.id).where(User.email == email)) is None
    mail = magic_link_email(settings, email, link, new_user=new_user)
    await request.app.state.emailer.send(body.email, mail.subject, mail.text, html=mail.html)
    return {"sent": True}


@router.get("/callback")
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
    response = RedirectResponse(settings.dashboard_url, status_code=302)
    _set_session_cookie(request, response, user.id)
    return response


@router.get("/github")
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
    user = await _login_user(db, primary)
    response = RedirectResponse(settings.dashboard_url, status_code=302)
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
    return MeOut(
        id=actor.user.id,
        email=actor.user.email,
        orgs=[{"id": o.id, "name": o.name, "plan": o.plan, "role": r} for o, r in rows],
    )
