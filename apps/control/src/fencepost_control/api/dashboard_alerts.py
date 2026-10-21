"""Dashboard-compat Alerts API: rule kinds, rules, destinations, test sends, events.

Part of the flat /api/v1 the dashboard calls (site from ``dash_ctx``, shapes
mirrored by apps/dashboard/src/lib/api/alerts.ts); like api/dashboard_org.py
it sits beside the session API (api/alerts.py) rather than replacing it, and
shares its rules (services/alert_config.py). Reads are open to every member,
writes and test sends need admin+ (open lab mode acts as owner).

Rules of the system kinds (low_confidence, weekly_digest, anomaly,
content_theft) are listed even before a row exists, with the id
``sys_<kind>``; a PATCH on that id creates the row. They can be paused and,
where the scan honours one, given a threshold — never deleted (the scan
recreates its rule). Their destinations may include ``"owner"`` (email the
org owner, the default) next to destination ids; at least one is required.

Webhook destinations get a signing secret, returned once on create and on
rotate (services/webhooks.py); their delivery log is
``GET /alerts/destinations/{id}/deliveries`` (attempts plus the queue state of
each event: pending, retrying, failed, delivered; services/webhook_queue.py).

A test send goes through the real delivery path: email through the alert
emailer (console-only unless FENCEPOST_RESEND_API_KEY and FENCEPOST_ALERT_FROM
are both set), Slack through the notifier — a real POST to the webhook URL
the user entered —, webhooks through the SSRF-guarded webhook sender (one
attempt, logged).
"""

import logging
from datetime import datetime, timedelta
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import DashCtx, dash_ctx
from fencepost_control.api.dashboard_org import DashActor, _require, dash_actor
from fencepost_control.api.deps import get_db, require_feature
from fencepost_control.db import utcnow
from fencepost_control.models import (
    EVALUATED_ALERT_KINDS,
    AlertDestination,
    AlertEvent,
    AlertRule,
    Site,
    WebhookDelivery,
    WebhookOutbox,
)
from fencepost_control.services import alert_config as cfg
from fencepost_control.services import demo_dashboard as demo
from fencepost_control.services import webhook_queue, webhooks
from fencepost_control.services.alerts import SlackUrlRefused, deliver_one
from fencepost_control.services.security import audit
from fencepost_control.services.webhooks import WebhookDeliveryError

log = logging.getLogger("fencepost.alerts")


def _failure_reason(exc: Exception) -> str:
    """A reason fit for the customer; exception texts (URLs, provider bodies) go to the log."""
    log.warning("test send failed: %r", exc)
    if isinstance(exc, WebhookDeliveryError):
        return str(exc)[:200] or "the destination did not accept it"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.HTTPError):
        return "connection failed"
    if isinstance(exc, SlackUrlRefused):
        return "not a Slack incoming-webhook URL"
    return "internal error"


router = APIRouter(tags=["dashboard-alerts"])

SYSTEM_PREFIX = "sys_"


def _iso(dt) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def _need_site(ctx: DashCtx) -> Site:
    if ctx.site is None:
        raise HTTPException(status_code=404, detail="No site for this account")
    return ctx.site


def _rule_out(rule: AlertRule, settings) -> dict[str, Any]:
    return {
        "id": rule.id,
        "kind": cfg.KIND_OUT.get(rule.kind, rule.kind),
        "label": cfg.LABELS.get(rule.kind, rule.kind),
        "threshold": cfg.describe(rule.kind, rule.threshold, settings),
        "thresholdParams": cfg.describe_params(rule.kind, rule.threshold, settings),
        "thresholdValue": rule.threshold,
        "enabled": rule.enabled,
        "system": rule.kind in cfg.SYSTEM_ALERT_KINDS,
        "destinations": _rule_refs(rule),
        "apiDestinations": len(cfg.inline_destinations(rule)),
        "createdAt": _iso(rule.created_at),
    }


def _virtual_rule_out(kind: str, settings) -> dict[str, Any]:
    return {
        "id": f"{SYSTEM_PREFIX}{kind}",
        "kind": cfg.KIND_OUT.get(kind, kind),
        "label": cfg.LABELS[kind],
        "threshold": cfg.describe(kind, None, settings),
        "thresholdParams": cfg.describe_params(kind, None, settings),
        "thresholdValue": None,
        "enabled": True,
        "system": True,
        "destinations": [cfg.OWNER],
        "apiDestinations": 0,
        "createdAt": None,
    }


def _rule_refs(rule: AlertRule) -> list[str]:
    refs = cfg.destination_refs(rule)
    if rule.kind in cfg.SYSTEM_ALERT_KINDS and cfg.includes_owner(rule):
        return [cfg.OWNER, *refs]
    return refs


def _config_error(exc: cfg.AlertConfigError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


async def _site_rules(db: AsyncSession, site_id: str) -> list[AlertRule]:
    return list(
        (
            await db.scalars(
                select(AlertRule)
                .where(AlertRule.site_id == site_id)
                .order_by(AlertRule.created_at, AlertRule.id)
            )
        ).all()
    )


async def _check_refs(
    db: AsyncSession, site_id: str, ids: list[str], system: bool = False
) -> list[dict[str, Any]]:
    """Rule entries for the picked ids; ``"owner"`` is one of them for system kinds."""
    ids = list(dict.fromkeys(ids))
    owner: list[dict[str, Any]] = []
    if system and cfg.OWNER in ids:
        owner = [{"owner": True}]
        ids = [i for i in ids if i != cfg.OWNER]
    if not ids:
        return owner
    known = set(
        (
            await db.scalars(
                select(AlertDestination.id).where(
                    AlertDestination.site_id == site_id, AlertDestination.id.in_(ids)
                )
            )
        ).all()
    )
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown destination: {unknown[0]}")
    return owner + [{"destination_id": i} for i in ids]


def _system_refs_required(kind: str, refs: list[dict[str, Any]]) -> None:
    if not refs:
        raise HTTPException(
            status_code=422,
            detail=f"{cfg.LABELS[kind]} needs at least one destination; pause it to stop it.",
        )


# --------------------------------------------------------------------------
# Kinds + rules
# --------------------------------------------------------------------------

@router.get("/alerts/kinds")
async def alert_kinds(request: Request):
    return cfg.kind_specs(request.app.state.settings)


@router.get("/alerts/rules")
async def alerts_rules(
    request: Request, ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)
):
    if ctx.site is None:
        return demo.alert_rules()
    settings = request.app.state.settings
    rules = await _site_rules(db, ctx.site.id)
    out = [_rule_out(r, settings) for r in rules]
    present = {r.kind for r in rules}
    out += [_virtual_rule_out(k, settings) for k in cfg.SYSTEM_ALERT_KINDS if k not in present]
    return out


class RuleIn(BaseModel):
    kind: str
    threshold: float | None = None
    destinations: list[str] = Field(default_factory=list)
    enabled: bool = True


@router.post("/alerts/rules", status_code=201)
async def create_rule(
    body: RuleIn,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    site = _need_site(ctx)
    _require(actor, "admin", "change alert rules")
    require_feature(ctx.org, "alerts")
    settings = request.app.state.settings
    kind = cfg.kind_in(body.kind)
    if kind is None:
        raise HTTPException(status_code=422, detail=f"Unknown alert kind '{body.kind}'")
    if kind in cfg.SYSTEM_ALERT_KINDS:
        exists = await db.scalar(
            select(AlertRule.id).where(AlertRule.site_id == site.id, AlertRule.kind == kind)
        )
        if exists:
            raise HTTPException(
                status_code=409, detail=f"{cfg.LABELS[kind]} exists once per site; edit it."
            )
    system = kind in cfg.SYSTEM_ALERT_KINDS
    try:
        threshold = cfg.check_threshold(kind, body.threshold, settings)
    except cfg.AlertConfigError as exc:
        raise _config_error(exc) from exc
    refs = await _check_refs(db, site.id, body.destinations, system=system)
    if system and not refs:
        refs = [{"owner": True}]
    rule = AlertRule(
        site_id=site.id,
        kind=kind,
        threshold=threshold,
        destinations=refs,
        enabled=body.enabled,
    )
    db.add(rule)
    await db.flush()
    audit(db, site.org_id, actor.label, "alert_rule.created", rule.id,
          {"kind": kind, "threshold": threshold, "via": "dashboard"})
    await db.commit()
    return _rule_out(rule, settings)


class RulePatch(BaseModel):
    threshold: float | None = None
    destinations: list[str] | None = None
    enabled: bool | None = None


async def _rule_for_write(db: AsyncSession, site: Site, rule_id: str) -> AlertRule:
    if rule_id.startswith(SYSTEM_PREFIX):
        kind = rule_id[len(SYSTEM_PREFIX):]
        if kind not in cfg.SYSTEM_ALERT_KINDS:
            raise HTTPException(status_code=404, detail="Rule not found")
        rule = await db.scalar(
            select(AlertRule)
            .where(AlertRule.site_id == site.id, AlertRule.kind == kind)
            .order_by(AlertRule.created_at, AlertRule.id)
            .limit(1)
        )
        if rule is None:
            rule = AlertRule(site_id=site.id, kind=kind, threshold=None, destinations=[],
                             enabled=True)
            db.add(rule)
            await db.flush()
        return rule
    rule = await db.get(AlertRule, rule_id)
    if rule is None or rule.site_id != site.id:
        raise HTTPException(status_code=404, detail="Rule not found")
    return rule


@router.patch("/alerts/rules/{rule_id}")
async def update_rule(
    rule_id: str,
    body: RulePatch,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    site = _need_site(ctx)
    _require(actor, "admin", "change alert rules")
    settings = request.app.state.settings
    rule = await _rule_for_write(db, site, rule_id)
    changes: dict[str, Any] = {}
    if "threshold" in body.model_fields_set:  # explicit null = back to the default
        try:
            rule.threshold = cfg.check_threshold(rule.kind, body.threshold, settings)
        except cfg.AlertConfigError as exc:
            raise _config_error(exc) from exc
        changes["threshold"] = rule.threshold
    if body.destinations is not None:
        system = rule.kind not in EVALUATED_ALERT_KINDS
        refs = await _check_refs(db, site.id, body.destinations, system=system)
        if system:
            _system_refs_required(rule.kind, refs)
            if any(r.get("destination_id") for r in refs):
                require_feature(ctx.org, "alerts")
        rule.destinations = refs + cfg.inline_destinations(rule)
        changes["destinations"] = [r.get("destination_id") or cfg.OWNER for r in refs]
    if body.enabled is not None:
        rule.enabled = body.enabled
        changes["enabled"] = body.enabled
    if changes:
        audit(db, site.org_id, actor.label, "alert_rule.updated", rule.id,
              {**changes, "kind": rule.kind, "via": "dashboard"})
    await db.commit()
    return _rule_out(rule, settings)


@router.delete("/alerts/rules/{rule_id}", status_code=204)
async def delete_rule(
    rule_id: str,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    site = _need_site(ctx)
    _require(actor, "admin", "change alert rules")
    if rule_id.startswith(SYSTEM_PREFIX):
        raise HTTPException(status_code=409, detail="System alerts can be paused, not deleted.")
    rule = await db.get(AlertRule, rule_id)
    if rule is None or rule.site_id != site.id:
        raise HTTPException(status_code=404, detail="Rule not found")
    if rule.kind in cfg.SYSTEM_ALERT_KINDS:
        raise HTTPException(status_code=409, detail="System alerts can be paused, not deleted.")
    await db.execute(delete(AlertEvent).where(AlertEvent.rule_id == rule.id))
    audit(db, site.org_id, actor.label, "alert_rule.deleted", rule.id,
          {"kind": rule.kind, "via": "dashboard"})
    await db.delete(rule)
    await db.commit()
    return Response(status_code=204)


# --------------------------------------------------------------------------
# Destinations
# --------------------------------------------------------------------------

def _dest_out(dest: AlertDestination, rules: list[AlertRule]) -> dict[str, Any]:
    return {
        "id": dest.id,
        "kind": dest.kind,
        "target": cfg.mask_target(dest.kind, dest.target),
        "label": dest.label,
        "enabled": dest.enabled,
        "createdAt": _iso(dest.created_at),
        "rules": sum(1 for r in rules if dest.id in cfg.destination_refs(r)),
        "secretRotatedAt": _iso(dest.secret_rotated_at) if dest.kind == "webhook" else None,
    }


async def _site_dest(db: AsyncSession, site: Site, dest_id: str) -> AlertDestination:
    dest = await db.get(AlertDestination, dest_id)
    if dest is None or dest.site_id != site.id:
        raise HTTPException(status_code=404, detail="Destination not found")
    return dest


@router.get("/alerts/destinations")
async def alerts_destinations(ctx: DashCtx = Depends(dash_ctx), db: AsyncSession = Depends(get_db)):
    if ctx.site is None:
        return demo.alert_destinations()
    rules = await _site_rules(db, ctx.site.id)
    return [_dest_out(d, rules) for d in await cfg.site_destinations(db, ctx.site.id)]


class DestinationIn(BaseModel):
    kind: str
    target: str = Field(max_length=500)
    label: str | None = Field(default=None, max_length=80)


def _clean_label(label: str | None) -> str | None:
    label = " ".join((label or "").split())
    return label or None


@router.post("/alerts/destinations", status_code=201)
async def create_destination(
    body: DestinationIn,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    site = _need_site(ctx)
    _require(actor, "admin", "add alert destinations")
    require_feature(ctx.org, "alerts")
    settings = request.app.state.settings
    try:
        target = cfg.check_target(body.kind, body.target, settings)
        if body.kind == "webhook":
            sender = request.app.state.notifier.webhooks
            try:
                await webhooks.check_resolves(target, sender.resolver, sender.allow_private)
            except webhooks.WebhookUrlError as exc:
                raise cfg.webhook_url_error(exc) from exc
    except cfg.AlertConfigError as exc:
        raise _config_error(exc) from exc
    existing = await cfg.site_destinations(db, site.id)
    if any(d.kind == body.kind and d.target == target for d in existing):
        raise HTTPException(status_code=409, detail="That destination already exists.")
    if len(existing) >= 20:
        raise HTTPException(status_code=409, detail="A site can have at most 20 destinations.")
    dest = AlertDestination(
        site_id=site.id, kind=body.kind, target=target, label=_clean_label(body.label)
    )
    secret = webhooks.set_secret(dest, settings.secret_key) if body.kind == "webhook" else None
    db.add(dest)
    await db.flush()
    audit(db, site.org_id, actor.label, "alert_destination.created", dest.id,
          {"kind": dest.kind, "target": cfg.mask_target(dest.kind, target), "via": "dashboard"})
    await db.commit()
    out = _dest_out(dest, [])
    if secret:
        out["secret"] = secret  # shown once; only the encrypted form is stored
    return out


@router.post("/alerts/destinations/{dest_id}/rotate-secret")
async def rotate_destination_secret(
    dest_id: str,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    """A new signing secret (shown once); the old one keeps signing for 24 h."""
    site = _need_site(ctx)
    _require(actor, "admin", "change alert destinations")
    dest = await _site_dest(db, site, dest_id)
    if dest.kind != "webhook":
        raise HTTPException(
            status_code=422, detail="Only webhook destinations have a signing secret."
        )
    secret = webhooks.set_secret(dest, request.app.state.settings.secret_key)
    audit(db, site.org_id, actor.label, "alert_destination.secret_rotated", dest.id,
          {"via": "dashboard"})
    await db.commit()
    return {
        **_dest_out(dest, await _site_rules(db, site.id)),
        "secret": secret,
        "previousValidUntil": _iso(dest.previous_secret_until),
    }


def _delivery_state(
    d: WebhookDelivery, latest: dict[str, int], rows: dict[str, WebhookOutbox]
) -> tuple[str, WebhookOutbox | None]:
    """delivered | retried (a later attempt followed) | retrying | failed."""
    if d.ok:
        return "delivered", None
    if d.attempt < latest.get(d.event_id, d.attempt):
        return "retried", None
    row = rows.get(d.event_id)
    if row is not None and row.status in webhook_queue.OPEN:
        return "retrying", row
    return "failed", None


@router.get("/alerts/destinations/{dest_id}/deliveries")
async def destination_deliveries(
    dest_id: str,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    """The webhook's delivery log, newest first: every attempt with its event's
    queue state, plus queued events without an attempt yet (``attempt`` 0)."""
    site = _need_site(ctx)
    dest = await _site_dest(db, site, dest_id)
    attempts = await webhooks.recent_deliveries(db, dest.id)
    rows = {r.event_id: r for r in await webhook_queue.recent_rows(db, dest.id)}
    latest: dict[str, int] = {}
    for d in attempts:
        latest[d.event_id] = max(latest.get(d.event_id, 0), d.attempt)
    out: list[dict[str, Any]] = []
    for d in attempts:
        state, row = _delivery_state(d, latest, rows)
        out.append({
            "id": d.id,
            "at": _iso(d.at),
            "eventId": d.event_id,
            "eventType": d.event_type,
            "kind": cfg.KIND_OUT.get(d.alert_kind, d.alert_kind),
            "attempt": d.attempt,
            "ok": d.ok,
            "statusCode": d.status_code,
            "error": d.error,
            "durationMs": d.duration_ms,
            "state": state,
            "nextAttemptAt": _iso(row.next_attempt_at) if row else None,
        })
    for r in rows.values():
        if r.event_id in latest or r.status == webhook_queue.DONE:
            continue
        waiting = r.status in webhook_queue.OPEN
        out.append({
            "id": r.id,
            "at": _iso(r.created_at),
            "eventId": r.event_id,
            "eventType": r.event_type,
            "kind": cfg.KIND_OUT.get(r.alert_kind, r.alert_kind),
            "attempt": 0,
            "ok": False,
            "statusCode": None,
            "error": r.last_error,
            "durationMs": 0,
            "state": "pending" if waiting else "failed",
            "nextAttemptAt": _iso(r.next_attempt_at) if waiting else None,
        })
    out.sort(key=lambda e: (e["at"] or "", e["attempt"]), reverse=True)
    return out[: webhooks.LOG_KEEP]


class DestinationPatch(BaseModel):
    enabled: bool | None = None
    label: str | None = Field(default=None, max_length=80)


@router.patch("/alerts/destinations/{dest_id}")
async def update_destination(
    dest_id: str,
    body: DestinationPatch,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    site = _need_site(ctx)
    _require(actor, "admin", "change alert destinations")
    dest = await _site_dest(db, site, dest_id)
    changes: dict[str, Any] = {}
    if body.enabled is not None:
        dest.enabled = body.enabled
        changes["enabled"] = body.enabled
    if "label" in body.model_fields_set:
        dest.label = _clean_label(body.label)
        changes["label"] = dest.label
    if changes:
        audit(db, site.org_id, actor.label, "alert_destination.updated", dest.id,
              {**changes, "via": "dashboard"})
    await db.commit()
    return _dest_out(dest, await _site_rules(db, site.id))


@router.delete("/alerts/destinations/{dest_id}", status_code=204)
async def delete_destination(
    dest_id: str,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    site = _need_site(ctx)
    _require(actor, "admin", "remove alert destinations")
    dest = await _site_dest(db, site, dest_id)
    for rule in await _site_rules(db, site.id):
        if dest.id in cfg.destination_refs(rule):
            rule.destinations = [
                d for d in rule.destinations
                if not (isinstance(d, dict) and d.get("destination_id") == dest.id)
            ]
    audit(db, site.org_id, actor.label, "alert_destination.deleted", dest.id,
          {"kind": dest.kind, "target": cfg.mask_target(dest.kind, dest.target),
           "via": "dashboard"})
    await db.execute(delete(WebhookDelivery).where(WebhookDelivery.destination_id == dest.id))
    await db.execute(delete(WebhookOutbox).where(WebhookOutbox.destination_id == dest.id))
    await db.delete(dest)
    await db.commit()
    return Response(status_code=204)


@router.post("/alerts/destinations/{dest_id}/test")
async def test_destination(
    dest_id: str,
    request: Request,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    actor: DashActor = Depends(dash_actor),
):
    site = _need_site(ctx)
    _require(actor, "admin", "send test alerts")
    dest = await _site_dest(db, site, dest_id)
    state = request.app.state
    message = (
        f"Test alert from Fencepost for {site.name}: this destination is set up correctly. "
        "No action needed."
    )
    try:
        await deliver_one(
            (await cfg.with_locales(db, site.id, [cfg.as_inline(dest)]))[0],
            kind="test",
            site_id=site.id,
            site_name=site.name,
            message=message,
            emailer=state.alert_emailer,
            notifier=state.notifier,
            settings=state.settings,
            fired_at=utcnow(),
            db=db,
        )
    except Exception as exc:  # report the failure; a test send never 500s
        if isinstance(exc, WebhookDeliveryError):
            await db.commit()  # keep the attempt in the delivery log
        raise HTTPException(
            status_code=502, detail=f"Delivery failed: {_failure_reason(exc)}"
        ) from exc
    console = dest.kind == "email" and not (
        state.settings.resend_api_key and state.settings.alert_from
    )
    audit(db, site.org_id, actor.label, "alert_destination.tested", dest.id,
          {"kind": dest.kind, "via": "dashboard"})
    await db.commit()
    if dest.kind == "email":
        note = (
            "Written to the control plane's console log; email sending is off on this "
            "deployment." if console else f"Sent to {dest.target}."
        )
    elif dest.kind == "webhook":
        note = "Your endpoint accepted the signed test event."
    else:
        note = "Posted to the Slack webhook you entered."
    return {
        "ok": True,
        "kind": dest.kind,
        "console": console,
        "target": dest.target if dest.kind == "email" else None,
        "note": note,
    }


# --------------------------------------------------------------------------
# Events
# --------------------------------------------------------------------------

@router.get("/alerts/events")
async def alerts_events(
    kind: str | None = None,
    rule: str | None = None,
    days: int | None = Query(None, ge=1, le=365),
    undelivered: bool = False,
    before: str | None = Query(None, description="ISO timestamp: rows older than this"),
    limit: int = Query(50, ge=1, le=200),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    """Newest first. Page with ``before`` = the last row's ``ts``."""
    if ctx.site is None:
        return demo.alert_events()
    q = select(AlertEvent).where(AlertEvent.site_id == ctx.site.id)
    if kind:
        stored = cfg.kind_in(kind)
        if stored is None:
            raise HTTPException(status_code=422, detail=f"Unknown alert kind '{kind}'")
        q = q.where(AlertEvent.kind == stored)
    if rule:
        q = q.where(AlertEvent.rule_id == rule)
    if days:
        q = q.where(AlertEvent.fired_at >= utcnow() - timedelta(days=days))
    if before:
        try:
            cut = datetime.fromisoformat(before.removesuffix("Z"))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="before must be an ISO timestamp") from exc
        q = q.where(AlertEvent.fired_at < cut.replace(tzinfo=None))
    q = q.order_by(AlertEvent.fired_at.desc(), AlertEvent.id.desc())
    if undelivered:
        rows = [
            e for e in (await db.scalars(q.limit(2000))).all()
            if not (e.payload or {}).get("delivered")
        ][:limit]
    else:
        rows = list((await db.scalars(q.limit(limit))).all())
    return [
        {
            "id": e.id,
            "ts": _iso(e.fired_at),
            "kind": cfg.KIND_OUT.get(e.kind, e.kind),
            "ruleId": e.rule_id,
            "message": e.message,
            # The numbers behind the message, for the dashboard's translation of it.
            "params": {k: v for k, v in (e.payload or {}).items() if k != "delivered"},
            "delivered": list((e.payload or {}).get("delivered", [])),
        }
        for e in rows
    ]
