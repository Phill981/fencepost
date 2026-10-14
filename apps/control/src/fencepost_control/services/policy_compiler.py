"""Policy compiler: validates a draft and produces the compiled JSON the Go decision API eats.

Compiled schema (consumed verbatim by the decision API):
{
  "site": "site_...", "version": N, "default_mode": "monitor",
  "default_actions": {"search_engine": "allow", ...},
  "family_actions": {"openai:gptbot": "allow"},   # per-family overrides, optional
  "routes": [{"pattern": "/blog/*", "mode": "enforce", "actions": {"ai_training": "block"}}],
  "allowlist": [{"kind": "ua", "value": "..."}]
}

``family_actions`` keys are decided family ids ("operator:botname" as the
decision API emits them). Decision-API precedence:
allowlist > family_actions > route-rule group action > default group action.
"""

import re
from collections.abc import Iterable, Mapping
from typing import Any

ACTIONS = {"allow", "limit", "cache", "tarpit", "block"}
MODES = {"monitor", "enforce"}
CATEGORIES = (
    "search_engine",
    "ai_training",
    "ai_search",
    "ai_agent",
    "unverified_automation",
    "unknown",
)
ALLOWLIST_KINDS = {"ip", "asn", "ua", "agent_key"}

BASELINE_DEFAULT_ACTIONS: dict[str, str] = {
    "search_engine": "allow",
    "ai_training": "block",
    "ai_search": "limit",
    "ai_agent": "allow",
    "unverified_automation": "limit",
    "unknown": "allow",
}


class PolicyValidationError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def _operator_slug(operator: str | None) -> str:
    return re.sub(r"[^a-z0-9-]", "", (operator or "").lower())


def family_alias_map(families: Iterable[Any]) -> dict[str, str]:
    """Accepted family spellings → canonical decided-family id.

    ``families`` are BotFamily rows (need .id, .operator, .ua_tokens). The
    canonical id is the decision API's "operator:botname" vocabulary, e.g.
    catalog row (id="gptbot", operator="OpenAI") → "openai:gptbot". Plain
    slugs and "operator:ua-token" spellings alias to the same canonical id.
    """
    aliases: dict[str, str] = {}
    for fam in families:
        slug = fam.id.strip().lower()
        op = _operator_slug(fam.operator)
        canonical = f"{op}:{slug}" if op and ":" not in slug else slug
        for spelling in (
            canonical,
            slug,
            *(f"{op}:{tok.strip().lower()}" for tok in (fam.ua_tokens or []) if op),
            *(tok.strip().lower() for tok in (fam.ua_tokens or [])),
        ):
            aliases.setdefault(spelling, canonical)
    return aliases


def compile_policy(
    site_id: str,
    version: int,
    draft: dict[str, Any],
    valid_families: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Validate ``draft`` and return the compiled policy document.

    ``valid_families`` (see :func:`family_alias_map`) maps accepted family
    spellings to canonical decided-family ids; when given, unknown ids in
    ``family_actions`` are rejected. When ``None``, family ids are only
    normalised (lowercased), not checked against a catalog.

    Raises PolicyValidationError listing every problem found.
    """
    errors: list[str] = []

    mode = draft.get("default_mode", "monitor")
    if mode not in MODES:
        errors.append(f"default_mode must be one of {sorted(MODES)}, got {mode!r}")

    default_actions = dict(BASELINE_DEFAULT_ACTIONS)
    for cat, action in (draft.get("default_actions") or {}).items():
        if cat not in CATEGORIES:
            errors.append(f"unknown category in default_actions: {cat!r}")
        elif action not in ACTIONS:
            errors.append(
                f"invalid action for {cat}: {action!r} (must be one of {sorted(ACTIONS)})"
            )
        else:
            default_actions[cat] = action

    routes: list[dict[str, Any]] = []
    for i, route in enumerate(draft.get("routes") or []):
        pattern = route.get("pattern")
        if not isinstance(pattern, str) or not pattern.startswith("/"):
            errors.append(f"routes[{i}].pattern must be a path starting with '/', got {pattern!r}")
            continue
        rmode = route.get("mode") or mode
        if rmode not in MODES:
            errors.append(f"routes[{i}].mode must be one of {sorted(MODES)}, got {rmode!r}")
        actions: dict[str, str] = {}
        for cat, action in (route.get("actions") or {}).items():
            if cat not in CATEGORIES:
                errors.append(f"routes[{i}].actions has unknown category: {cat!r}")
            elif action not in ACTIONS:
                errors.append(f"routes[{i}].actions[{cat}] invalid action: {action!r}")
            else:
                actions[cat] = action
        routes.append({"pattern": pattern, "mode": rmode, "actions": actions})

    family_actions: dict[str, str] = {}
    for fam, action in (draft.get("family_actions") or {}).items():
        key = str(fam).strip().lower()
        if not key:
            errors.append("family_actions has an empty family id")
            continue
        if valid_families is not None:
            canonical = valid_families.get(key)
            if canonical is None:
                valid_ids = sorted(set(valid_families.values()))
                errors.append(
                    f"unknown family in family_actions: {fam!r} "
                    f"(valid ids: {', '.join(valid_ids)})"
                )
                continue
            key = canonical
        if action not in ACTIONS:
            errors.append(
                f"invalid action for family {fam}: {action!r} (must be one of {sorted(ACTIONS)})"
            )
            continue
        family_actions[key] = action

    allowlist: list[dict[str, str]] = []
    for i, entry in enumerate(draft.get("allowlist") or []):
        kind = entry.get("kind")
        value = entry.get("value")
        if kind not in ALLOWLIST_KINDS:
            errors.append(f"allowlist[{i}].kind must be one of {sorted(ALLOWLIST_KINDS)}")
            continue
        if not isinstance(value, str) or not value:
            errors.append(f"allowlist[{i}].value must be a non-empty string")
            continue
        allowlist.append({"kind": kind, "value": value})

    if errors:
        raise PolicyValidationError(errors)

    return {
        "site": site_id,
        "version": version,
        "default_mode": mode,
        "default_actions": default_actions,
        "family_actions": family_actions,
        "routes": routes,
        "allowlist": allowlist,
    }


def blocked_categories(compiled: dict[str, Any]) -> set[str]:
    """Categories the policy blocks anywhere (defaults or any route)."""
    blocked = {cat for cat, act in compiled.get("default_actions", {}).items() if act == "block"}
    for route in compiled.get("routes", []):
        blocked |= {cat for cat, act in route.get("actions", {}).items() if act == "block"}
    return blocked


def render_robots_txt(compiled: dict[str, Any] | None, families: list[Any]) -> str:
    """Render robots.txt Disallow lines for bot families the active policy blocks.

    ``families`` are BotFamily rows (need .purpose and .ua_tokens).
    """
    lines = ["# Generated by Fencepost — https://fencepost.dev", ""]
    blocked = blocked_categories(compiled) if compiled else set()
    tokens: list[str] = []
    for fam in families:
        if fam.purpose in blocked:
            tokens.extend(fam.ua_tokens or [])
    for token in sorted(set(tokens)):
        lines.append(f"User-agent: {token}")
        lines.append("Disallow: /")
        lines.append("")
    if not tokens:
        lines.append("# No bot families are blocked by the active policy.")
        lines.append("")
    return "\n".join(lines)
