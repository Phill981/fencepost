"""Alert rules CRUD + fired events list."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db, get_site_checked
from fencepost_control.models import AlertEvent, AlertRule
from fencepost_control.schemas import (
    AlertEventOut,
    AlertRuleCreate,
    AlertRuleOut,
    AlertRuleUpdate,
)
from fencepost_control.services import alert_config as cfg
from fencepost_control.services.security import audit

router = APIRouter(tags=["alerts"])


async def _destinations(request: Request, db: AsyncSession, site, entries: list) -> list:
    try:
        return await cfg.check_rule_destinations(db, site, entries, request.app.state.settings)
    except cfg.AlertConfigError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@router.get("/sites/{site_id}/alert-rules", response_model=list[AlertRuleOut])
async def list_alert_rules(
    site_id: str, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    await get_site_checked(db, actor, site_id)
    return list((await db.scalars(select(AlertRule).where(AlertRule.site_id == site_id))).all())


@router.post("/sites/{site_id}/alert-rules", response_model=AlertRuleOut, status_code=201)
async def create_alert_rule(
    site_id: str,
    body: AlertRuleCreate,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    destinations = await _destinations(request, db, site, body.destinations)
    rule = AlertRule(
        site_id=site_id,
        kind=body.kind,
        threshold=body.threshold,
        destinations=destinations,
        enabled=body.enabled,
    )
    db.add(rule)
    await db.flush()
    audit(db, site.org_id, actor.label, "alert_rule.created", rule.id, {"kind": body.kind})
    await db.commit()
    return rule


@router.patch("/sites/{site_id}/alert-rules/{rule_id}", response_model=AlertRuleOut)
async def update_alert_rule(
    site_id: str,
    rule_id: str,
    body: AlertRuleUpdate,
    request: Request,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    rule = await db.get(AlertRule, rule_id)
    if rule is None or rule.site_id != site_id:
        raise HTTPException(status_code=404, detail="Rule not found")
    changes = body.model_dump(exclude_none=True)
    if body.destinations is not None:
        changes["destinations"] = await _destinations(request, db, site, body.destinations)
    for k, v in changes.items():
        setattr(rule, k, v)
    audit(db, site.org_id, actor.label, "alert_rule.updated", rule_id, changes)
    await db.commit()
    return rule


@router.delete("/sites/{site_id}/alert-rules/{rule_id}", status_code=204)
async def delete_alert_rule(
    site_id: str,
    rule_id: str,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    site = await get_site_checked(db, actor, site_id, min_role="admin")
    rule = await db.get(AlertRule, rule_id)
    if rule is None or rule.site_id != site_id:
        raise HTTPException(status_code=404, detail="Rule not found")
    audit(db, site.org_id, actor.label, "alert_rule.deleted", rule_id)
    await db.execute(delete(AlertEvent).where(AlertEvent.rule_id == rule_id))
    await db.delete(rule)
    await db.commit()


@router.get("/sites/{site_id}/alert-events", response_model=list[AlertEventOut])
async def list_alert_events(
    site_id: str,
    limit: int = 100,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
):
    await get_site_checked(db, actor, site_id)
    rows = (
        await db.scalars(
            select(AlertEvent)
            .where(AlertEvent.site_id == site_id)
            .order_by(AlertEvent.fired_at.desc())
            .limit(min(limit, 500))
        )
    ).all()
    return list(rows)
