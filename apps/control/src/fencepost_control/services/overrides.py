"""Per-family policy overrides: the one mechanism behind one-click block/unblock.

Setting or clearing ``family_actions[<family>]`` always goes through the policy
compiler: a new compiled policy version is written (plus route_rules + audit
log), so the Go decision API picks the change up on its next 60 s policy
refresh via ``GET /internal/v1/policies/{site}`` — exactly like a dashboard
policy edit.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.models import BotFamily, Policy, RouteRule, Site
from fencepost_control.services.policy_compiler import (
    PolicyValidationError,
    compile_policy,
    family_alias_map,
)
from fencepost_control.services.security import audit

#: Actions settable through the one-click endpoints ("clear" removes the override).
OVERRIDE_ACTIONS = ("allow", "block", "limit", "clear")


class UnknownFamilyError(ValueError):
    def __init__(self, family: str, valid_ids: list[str]):
        self.family = family
        self.valid_ids = valid_ids
        super().__init__(f"unknown family: {family!r} (valid ids: {', '.join(valid_ids)})")


async def latest_compiled_policy(db: AsyncSession, site_id: str) -> Policy | None:
    return await db.scalar(
        select(Policy)
        .where(Policy.site_id == site_id, Policy.is_draft.is_(False))
        .order_by(Policy.version.desc())
        .limit(1)
    )


def _draft_from(compiled: dict[str, Any] | None, default_mode: str) -> dict[str, Any]:
    """A compiled policy doc is itself a valid draft; absent one, a bare baseline."""
    if compiled:
        return {
            "default_mode": compiled.get("default_mode", default_mode),
            "default_actions": dict(compiled.get("default_actions") or {}),
            "family_actions": dict(compiled.get("family_actions") or {}),
            "routes": [dict(r) for r in compiled.get("routes") or []],
            "allowlist": [dict(e) for e in compiled.get("allowlist") or []],
            # Pay-per-crawl pricing must survive an override, or every
            # "charge" action would fail to compile as unpriced.
            **({"charge": dict(compiled["charge"])} if compiled.get("charge") else {}),
        }
    return {"default_mode": default_mode}


async def apply_family_action(
    db: AsyncSession,
    site: Site,
    family: str,
    action: str,
    actor: str,
    via: str,
) -> dict[str, Any]:
    """Set (or with ``action="clear"`` remove) a per-family override.

    Returns ``{"family", "action", "version", "compiled"}``. Raises
    :class:`UnknownFamilyError` for families not in the bot catalog and
    ``ValueError`` for bad actions. Commits on success.
    """
    if action not in OVERRIDE_ACTIONS:
        raise ValueError(f"action must be one of {list(OVERRIDE_ACTIONS)}, got {action!r}")

    catalog_rows = (await db.scalars(select(BotFamily))).all()
    aliases = family_alias_map(catalog_rows)
    canonical = aliases.get((family or "").strip().lower())
    if canonical is None:
        raise UnknownFamilyError(family, sorted(set(aliases.values())))

    current = await latest_compiled_policy(db, site.id)
    version = (current.version if current else 0) + 1
    draft = _draft_from(current.compiled_json if current else None, site.default_mode)

    overrides = dict(draft.get("family_actions") or {})
    if action == "clear":
        overrides.pop(canonical, None)
    else:
        overrides[canonical] = action
    draft["family_actions"] = overrides

    # The draft came from a compiled doc (or is empty), so this only fails if
    # the stored policy was already invalid — surface that loudly.
    compiled = compile_policy(site.id, version, draft, valid_families=aliases)

    policy = Policy(site_id=site.id, version=version, compiled_json=compiled, created_by=actor)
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
        actor,
        "policy.family_override",
        site.id,
        {"family": canonical, "action": action, "version": version, "via": via},
    )
    await db.commit()
    return {"family": canonical, "action": action, "version": version, "compiled": compiled}


__all__ = [
    "OVERRIDE_ACTIONS",
    "PolicyValidationError",
    "UnknownFamilyError",
    "apply_family_action",
    "latest_compiled_policy",
]
