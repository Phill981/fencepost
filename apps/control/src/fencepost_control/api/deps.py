"""Shared dependencies: DB session, actor auth (session cookie or mgmt token), org/role checks."""

from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.models import Membership, MgmtToken, Org, Site, User, UserSession
from fencepost_control.services import org_mfa, sessions
from fencepost_control.services.plans import plan_allows, plan_required_detail
from fencepost_control.services.ratelimit import enforce
from fencepost_control.services.security import sha256_hex

ROLE_RANK = {"member": 0, "admin": 1, "owner": 2}


def require_feature(org, feature: str) -> None:
    """402 with the plan-gate detail (services/plans.py) unless the org's plan has ``feature``.

    ``org`` may be None (lab mode without an org): nothing to gate.
    """
    if org is not None and not plan_allows(org.plan, feature):
        raise HTTPException(status_code=402, detail=plan_required_detail(org.plan, feature))


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessionmaker() as session:
        yield session


@dataclass
class Actor:
    """Authenticated caller: a dashboard user (session cookie) or an org-scoped mgmt token."""

    user: User | None = None
    mgmt_org_id: str | None = None  # set when authenticated via Bearer mgmt token
    session: UserSession | None = None  # the server-side session of a cookie caller

    @property
    def label(self) -> str:
        if self.user:
            return self.user.email
        return f"mgmt-token:{self.mgmt_org_id}"


async def _api_rate_limit(request: Request, key: str) -> None:
    settings: Settings = request.app.state.settings
    await enforce(request, "api", key, settings.rate_limit_api_per_minute, 60)


async def get_actor(request: Request, db: AsyncSession = Depends(get_db)) -> Actor:
    # 1) Bearer mgmt token
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        secret = auth[7:].strip()
        token = await db.scalar(select(MgmtToken).where(MgmtToken.hash == sha256_hex(secret)))
        if token is None:
            raise HTTPException(status_code=401, detail="Invalid management token")
        now = utcnow()
        if token.expires_at is not None and token.expires_at <= now:
            raise HTTPException(status_code=401, detail="Management token expired")
        await _api_rate_limit(request, f"mgt:{token.id}")
        token.last_used_at = now
        await db.commit()
        return Actor(mgmt_org_id=token.org_id)

    # 2) Session cookie (signature checked by SessionCsrfMiddleware), then the
    # server-side session: revoked or expired sessions are refused here.
    session_data = getattr(request.state, "session", None)
    if session_data and session_data.get("sid"):
        found = await sessions.resolve(db, session_data["sid"])
        if found is not None:
            sess, user = found
            await _api_rate_limit(request, f"ses:{sess.id}")
            return Actor(user=user, session=sess)

    raise HTTPException(status_code=401, detail="Not authenticated")


HUMANS_ONLY = "Only a signed-in person can manage tokens, members and invites."


def humans_only(user: User | None, open_lab: bool = False) -> None:
    """Refuse management tokens: they never mint tokens or change who is in the org."""
    if user is None and not open_lab:
        raise HTTPException(status_code=403, detail=HUMANS_ONLY)


async def org_role(db: AsyncSession, actor: Actor, org_id: str) -> str:
    """Return the actor's role in the org, or raise 403/404."""
    org = await db.get(Org, org_id)
    if org is not None and org.suspended_at is not None:
        raise HTTPException(status_code=403, detail="This organisation is suspended")
    if actor.mgmt_org_id is not None:
        if actor.mgmt_org_id != org_id:
            raise HTTPException(status_code=403, detail="Token is scoped to another org")
        return "admin"  # mgmt tokens act with admin rights in their org
    membership = await db.get(Membership, (actor.user.id, org_id))
    if membership is None:
        raise HTTPException(status_code=403, detail="Not a member of this org")
    org_mfa.check(org, actor.user)
    return membership.role


async def require_org(
    db: AsyncSession, actor: Actor, org_id: str, min_role: str = "member"
) -> str:
    role = await org_role(db, actor, org_id)
    if ROLE_RANK[role] < ROLE_RANK[min_role]:
        raise HTTPException(status_code=403, detail=f"Requires {min_role} role")
    return role


async def get_site_checked(
    db: AsyncSession, actor: Actor, site_id: str, min_role: str = "member"
) -> Site:
    site = await db.get(Site, site_id)
    if site is None:
        raise HTTPException(status_code=404, detail="Site not found")
    await require_org(db, actor, site.org_id, min_role)
    return site
