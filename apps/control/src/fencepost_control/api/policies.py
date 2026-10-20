"""Policies: current compiled policy, draft upsert, compile, robots.txt + llms.txt generators."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db, get_site_checked, require_feature
from fencepost_control.models import BotFamily, Org, Policy, RouteRule
from fencepost_control.schemas import PolicyDraft, PolicyOut
from fencepost_control.services.llms_txt import LlmsConfig, load_config, render_llms_txt
from fencepost_control.services.plans import policy_features
from fencepost_control.services.policy_compiler import (
    PolicyValidationError,
    compile_policy,
    family_alias_map,
    family_purpose_map,
    render_robots_txt,
)
from fencepost_control.services.security import audit

router = APIRouter(tags=["policies"])


async def latest_compiled(db: AsyncSession, site_id: str) -> Policy | None:
    return await db.scalar(
        select(Policy)
        .where(Policy.site_id == site_id, Policy.is_draft.is_(False))
        .order_by(Policy.version.desc())
        .limit(1)
    )


async def get_draft(db: AsyncSession, site_id: str) -> Policy | None:
    return await db.scalar(
        select(Policy).where(Policy.site_id == site_id, Policy.is_draft.is_(True))
    )


@router.get("/sites/{site_id}/policy", response_model=PolicyOut)
async def get_current_policy(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await get_site_checked(db, actor, site_id)
    policy = await latest_compiled(db, site_id)
    if policy is None:
        raise HTTPException(status_code=404, detail="No compiled policy yet")
    return policy


@router.get("/sites/{site_id}/policy/draft", response_model=PolicyOut)
async def get_policy_draft(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await get_site_checked(db, actor, site_id)
    draft = await get_draft(db, site_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="No draft")
    return draft


@router.put("/sites/{site_id}/policy/draft", response_model=PolicyOut)
async def put_policy_draft(
    site_id: str,
    body: PolicyDraft,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await get_site_checked(db, actor, site_id, min_role="admin")
    draft = await get_draft(db, site_id)
    actor_id = actor.user.id if actor.user else actor.label
    if draft is None:
        draft = Policy(site_id=site_id, is_draft=True, created_by=actor_id)
        db.add(draft)
    draft.compiled_json = body.model_dump()  # draft rows hold the raw draft source
    draft.created_by = actor_id
    await db.commit()
    return draft


@router.post("/sites/{site_id}/policy/compile", response_model=PolicyOut)
async def compile_site_policy(
    site_id: str,
    body: PolicyDraft | None = None,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")

    if body is not None:
        draft_doc = body.model_dump(exclude_none=True)
    else:
        draft = await get_draft(db, site_id)
        if draft is None or draft.compiled_json is None:
            raise HTTPException(status_code=400, detail="No draft to compile; PUT a draft first")
        draft_doc = draft.compiled_json

    current = await latest_compiled(db, site_id)
    version = (current.version if current else 0) + 1

    org = await db.get(Org, site.org_id)
    for feature in sorted(policy_features(draft_doc)):
        require_feature(org, feature)
    catalog_rows = (await db.scalars(select(BotFamily))).all()
    try:
        compiled = compile_policy(
            site_id,
            version,
            draft_doc,
            valid_families=family_alias_map(catalog_rows),
            family_purposes=family_purpose_map(catalog_rows),
        )
    except PolicyValidationError as exc:
        raise HTTPException(status_code=422, detail={"errors": exc.errors}) from exc

    actor_id = actor.user.id if actor.user else actor.label
    policy = Policy(
        site_id=site_id, version=version, compiled_json=compiled, created_by=actor_id
    )
    db.add(policy)
    await db.flush()
    for i, route in enumerate(compiled["routes"]):
        db.add(
            RouteRule(
                policy_id=policy.id,
                pattern=route["pattern"],
                order=i,
                actions_json=route["actions"],
                mode=route["mode"],
            )
        )
    audit(
        db,
        site.org_id,
        actor.label,
        "policy.compiled",
        site_id,
        {"version": version, "routes": len(compiled["routes"])},
    )
    await db.commit()
    return policy


@router.get("/sites/{site_id}/robots.txt", response_class=PlainTextResponse)
async def robots_txt(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await get_site_checked(db, actor, site_id)
    policy = await latest_compiled(db, site_id)
    families = (await db.scalars(select(BotFamily))).all()
    return render_robots_txt(policy.compiled_json if policy else None, list(families))


@router.get("/sites/{site_id}/llms.txt", response_class=PlainTextResponse)
async def llms_txt(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    site = await get_site_checked(db, actor, site_id)
    policy = await latest_compiled(db, site_id)
    families = (await db.scalars(select(BotFamily))).all()
    body = render_llms_txt(
        site.name,
        list(site.domains or []),
        load_config(site.llms_json),
        policy.compiled_json if policy else None,
        list(families),
    )
    return PlainTextResponse(body, media_type="text/markdown; charset=utf-8")


@router.get("/sites/{site_id}/llms", response_model=LlmsConfig)
async def get_llms_config(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    site = await get_site_checked(db, actor, site_id)
    return load_config(site.llms_json)


@router.put("/sites/{site_id}/llms", response_model=LlmsConfig)
async def put_llms_config(
    site_id: str,
    body: LlmsConfig,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    site.llms_json = body.model_dump(exclude_none=True)
    audit(
        db,
        site.org_id,
        actor.label,
        "site.llms_updated",
        site_id,
        {"sections": len(body.sections), "links": sum(len(s.links) for s in body.sections)},
    )
    await db.commit()
    return body
