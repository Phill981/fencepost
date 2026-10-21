"""Blocked view: which families the policy blocks/limits, and one-click overrides.

Dashboard-compat style (mounted under /api/v1, open-dashboard aware):

- ``GET /blocked?range=`` → ``{"families": [...], "allowlist": [...]}`` —
  ClickHouse block/limit counts per family joined with the current compiled
  policy to explain WHY (family override, route rule or site default fires).
  Demo fallback when ClickHouse is absent or errors — never 500s.
- ``POST /blocked/action {family, action}`` → sets/removes
  ``family_actions[family]`` via the policy compiler (new version + audit log),
  so the decision API picks it up on its next policy refresh.
"""

import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.dashboard import (
    DashActor,
    DashCtx,
    _catalog,
    _clickhouse,
    _policy_doc,
    dash_ctx,
    dash_role,
)
from fencepost_control.api.deps import get_db
from fencepost_control.services.clickhouse import (
    parse_ch_datetime,
    weighted,
    weighted_if,
    window_for,
)
from fencepost_control.services.dashboard_stats import (
    Catalog,
    _display_name,
    _lookup,
    _window_params,
)
from fencepost_control.services.overrides import (
    OVERRIDE_ACTIONS,
    UnknownFamilyError,
    apply_family_action,
)

log = logging.getLogger("fencepost.blocked")

router = APIRouter(tags=["blocked"])

RangeKey = Literal["1h", "24h", "7d", "30d"]


# --------------------------------------------------------------------------
# Why a family is blocked/limited: policy explanation
# --------------------------------------------------------------------------

def _group_for_family(catalog: Catalog, family: str, verified: bool) -> str:
    fam = _lookup(catalog, family)
    if fam is not None and verified:
        return {
            "search_engine": "search_engine",
            "ai_training": "ai_training",
            "ai_search": "ai_search",
            "ai_agent": "ai_agent",
        }.get(fam.purpose, "ai_training")
    return "unverified_automation"


def explain_family(policy_doc: dict, group: str, family_id: str) -> tuple[str, str]:
    """(source, action) the policy applies to a family.

    Precedence mirrors the decision API: family_actions > first route rule
    with an action for the family's group > site default. ``spoofed:*``
    families never match an override.
    """
    key = (family_id or "").strip().lower()
    if not key.startswith("spoofed:"):
        for fam, action in (policy_doc.get("family_actions") or {}).items():
            if fam.strip().lower() == key:
                return "family_override", action
    for route in policy_doc.get("routes") or []:
        action = (route.get("actions") or {}).get(group)
        if action:
            return f"route:{route.get('pattern', '/')}", action
    default = (policy_doc.get("default_actions") or {}).get(group, "allow")
    return "default", default


def _family_entry(
    catalog: Catalog,
    policy_doc: dict,
    family_id: str,
    verified: bool,
    blocked: int,
    limited: int,
    last_seen: str,
) -> dict[str, Any]:
    fam = _lookup(catalog, family_id)
    group = _group_for_family(catalog, family_id, verified)
    source, action = explain_family(policy_doc, group, family_id)
    return {
        "id": family_id,
        "operator": fam.operator if fam else "Unknown",
        "name": _display_name(catalog, family_id),
        "group": group,
        "source": source,
        "action": action,
        "blockedCount": blocked,
        "limitedCount": limited,
        "lastSeen": last_seen,
    }


def _allowlist_out(policy_doc: dict) -> list[dict[str, str]]:
    return [
        {"kind": str(e.get("kind", "")), "value": str(e.get("value", ""))}
        for e in policy_doc.get("allowlist") or []
    ]


# --------------------------------------------------------------------------
# Counts: ClickHouse, with a deterministic demo fallback
# --------------------------------------------------------------------------

_BLOCKED = weighted_if("verdict = 'block'")
_LIMITED = weighted_if("verdict = 'limit'")


async def _counts_from_clickhouse(ch, site_id: str, range_key: str) -> list[dict]:
    win = window_for(range_key)
    rows = await ch.rows(
        # Real (sample-weighted) requests. Blocks/limits are never sampled
        # (weight 1), but the verified share also sees sampled allows.
        f"SELECT family, {_BLOCKED} AS blocked, "
        f"{_LIMITED} AS limited, max(ts) AS last_seen, "
        f"{weighted_if('verified != 0')} / {weighted()} AS verified_share "
        "FROM events WHERE site_id = {site:String} AND ts >= {from:DateTime} "
        "AND ts < {to:DateTime} AND family != '' AND family != 'unknown' "
        "GROUP BY family HAVING blocked > 0 OR limited > 0 "
        "ORDER BY blocked + limited DESC LIMIT 50 FORMAT JSON",
        _window_params(site_id, win),
    )
    out = []
    for row in rows:
        last_seen = parse_ch_datetime(str(row["last_seen"]))
        out.append(
            {
                "family": str(row["family"]),
                "verified": float(row.get("verified_share") or 0) >= 0.5,
                "blocked": int(row["blocked"]),
                "limited": int(row["limited"]),
                "lastSeen": last_seen.replace(microsecond=0).isoformat() + "Z",
            }
        )
    return out


#: (family id, verified, blocked/day, limited/day, minutes-ago last seen)
_DEMO_COUNTS = (
    ("openai:gptbot", True, 38_400, 0, 3),
    ("anthropic:claudebot", True, 21_700, 0, 7),
    ("bytedance:bytespider", False, 9_800, 2_100, 12),
    ("commoncrawl:ccbot", False, 4_300, 0, 41),
    ("perplexity:perplexitybot", True, 0, 6_900, 5),
    ("openai:oai-searchbot", True, 0, 3_200, 18),
    ("raw:scrapy", False, 0, 2_800, 2),
    ("spoofed:openai:gptbot", False, 1_900, 0, 26),
)

_RANGE_DAYS = {"1h": 1 / 24, "24h": 1.0, "7d": 7.0, "30d": 30.0}


def _demo_counts(range_key: str) -> list[dict]:
    """Deterministic demo counts (shape of :func:`_counts_from_clickhouse`)."""
    from datetime import timedelta

    from fencepost_control.db import utcnow

    days = _RANGE_DAYS[range_key]
    now = utcnow().replace(microsecond=0)
    out = []
    for family, verified, blocked_pd, limited_pd, mins_ago in _DEMO_COUNTS:
        blocked = round(blocked_pd * days)
        limited = round(limited_pd * days)
        if blocked == 0 and limited == 0:
            continue
        out.append(
            {
                "family": family,
                "verified": verified,
                "blocked": blocked,
                "limited": limited,
                "lastSeen": (now - timedelta(minutes=mins_ago)).isoformat() + "Z",
            }
        )
    return out


# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------

@router.get("/blocked")
async def blocked_view(
    request: Request,
    range_: RangeKey = Query("24h", alias="range"),
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
):
    catalog = await _catalog(db)
    policy_doc = await _policy_doc(db, ctx)

    counts: list[dict] | None = None
    demo = False
    ch = _clickhouse(request)
    if ch is not None:
        try:
            counts = await _counts_from_clickhouse(ch, ctx.site_id, range_)
        except Exception:
            log.warning("blocked view: ClickHouse query failed; serving demo", exc_info=True)
    if counts is None:
        counts = _demo_counts(range_)
        demo = True

    families = [
        _family_entry(
            catalog,
            policy_doc,
            row["family"],
            bool(row["verified"]),
            row["blocked"],
            row["limited"],
            row["lastSeen"],
        )
        for row in counts
    ]
    body: dict[str, Any] = {
        "range": range_,
        "families": families,
        "allowlist": _allowlist_out(policy_doc),
    }
    if demo:
        body["demo"] = True
    return body


class BlockedActionIn(BaseModel):
    family: str
    action: Literal["allow", "block", "limit", "clear"]


@router.post("/blocked/action")
async def blocked_action(
    body: BlockedActionIn,
    ctx: DashCtx = Depends(dash_ctx),
    db: AsyncSession = Depends(get_db),
    _actor: DashActor = Depends(dash_role("admin", "change the policy")),
):
    if ctx.site is None:
        raise HTTPException(status_code=404, detail="No site to set an override for")
    assert body.action in OVERRIDE_ACTIONS
    try:
        result = await apply_family_action(
            db, ctx.site, body.family, body.action, ctx.actor_label, via="dashboard-blocked"
        )
    except UnknownFamilyError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "errors": [f"unknown family: {exc.family!r}"],
                "valid_ids": exc.valid_ids,
            },
        ) from exc
    return {
        "ok": True,
        "family": result["family"],
        "action": result["action"],
        "version": result["version"],
        "familyActions": result["compiled"].get("family_actions", {}),
    }
