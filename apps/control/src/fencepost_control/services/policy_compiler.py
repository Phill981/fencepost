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

Pay-per-crawl (beta): any of the three action maps may say ``"charge"``. The
price lives next to it, never inside the action string (so every existing
consumer of ``actions`` keeps reading plain strings):

  "routes": [{..., "actions": {"ai_training": "charge"}, "prices": {"ai_training": 0.01}}],
  "charge": {"default_price_usd": 0.002, "prices": {"ai_search": 0.003}, "fallback": "block"}

Price resolution (decide, internal/policy/charge.go): route prices[group] >
charge.prices[group] > charge.default_price_usd. Prices are USD per request,
0 < price <= 1. Only AI groups are chargeable; search engines can never be
charged, and unverified automation / unknown traffic has nobody to bill.
``fallback`` is what a request on a charge rule gets when its identity cannot
be verified (default block).
"""

import re
from collections.abc import Iterable, Mapping
from typing import Any

ACTIONS = {"allow", "limit", "cache", "tarpit", "block"}
CHARGE = "charge"
#: Every action a policy may name: the five verdicts plus pay-per-crawl.
POLICY_ACTIONS = ACTIONS | {CHARGE}
#: Groups a price can apply to. Search engines are never charged.
CHARGEABLE_CATEGORIES = ("ai_training", "ai_search", "ai_agent")
MAX_PRICE_USD = 1.0
DEFAULT_CHARGE_FALLBACK = "block"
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


def family_purpose_map(families: Iterable[Any]) -> dict[str, str]:
    """Canonical decided-family id → catalog purpose (a policy category)."""
    aliases = family_alias_map(families)
    by_slug = {fam.id.strip().lower(): (fam.purpose or "") for fam in families}
    out: dict[str, str] = {}
    for spelling, canonical in aliases.items():
        purpose = by_slug.get(spelling)
        if purpose is not None:
            out.setdefault(canonical, purpose)
    return out


def _price(value: Any, where: str, errors: list[str]) -> float | None:
    """A valid USD-per-request price, or None (with an error recorded)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{where} must be a number (USD per request), got {value!r}")
        return None
    price = float(value)
    if not (0 < price <= MAX_PRICE_USD):
        errors.append(f"{where} must be > 0 and <= {MAX_PRICE_USD:g} USD, got {value!r}")
        return None
    return price


def _check_action(
    action: Any, cat: str | None, where: str, invalid: str, errors: list[str]
) -> bool:
    """Validate one action for a category (None = category unknown here).

    ``invalid`` prefixes the unknown-action message; ``where`` names the slot.
    """
    if action not in POLICY_ACTIONS:
        errors.append(f"{invalid}: {action!r} (must be one of {sorted(POLICY_ACTIONS)})")
        return False
    if action == CHARGE and cat is not None and cat not in CHARGEABLE_CATEGORIES:
        if cat == "search_engine":
            errors.append(
                f"{where}: search engines can never be charged (pay-per-crawl is for AI crawlers)"
            )
        else:
            errors.append(
                f"{where}: {cat} cannot be charged — only verified crawlers can be billed "
                f"(chargeable: {', '.join(CHARGEABLE_CATEGORIES)})"
            )
        return False
    return True


def _compile_charge(raw: Any, errors: list[str]) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        errors.append("charge must be an object")
        return None
    out: dict[str, Any] = {}
    if raw.get("default_price_usd") is not None:
        price = _price(raw["default_price_usd"], "charge.default_price_usd", errors)
        if price is not None:
            out["default_price_usd"] = price
    prices: dict[str, float] = {}
    for cat, value in (raw.get("prices") or {}).items():
        if cat not in CHARGEABLE_CATEGORIES:
            errors.append(
                f"charge.prices has a non-chargeable category: {cat!r} "
                f"(chargeable: {', '.join(CHARGEABLE_CATEGORIES)})"
            )
            continue
        price = _price(value, f"charge.prices[{cat}]", errors)
        if price is not None:
            prices[cat] = price
    if prices:
        out["prices"] = prices
    fallback = raw.get("fallback") or DEFAULT_CHARGE_FALLBACK
    if fallback not in ACTIONS:
        errors.append(f"charge.fallback must be one of {sorted(ACTIONS)}, got {fallback!r}")
    out["fallback"] = fallback
    return out


def compile_policy(
    site_id: str,
    version: int,
    draft: dict[str, Any],
    valid_families: Mapping[str, str] | None = None,
    family_purposes: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Validate ``draft`` and return the compiled policy document.

    ``valid_families`` (see :func:`family_alias_map`) maps accepted family
    spellings to canonical decided-family ids; when given, unknown ids in
    ``family_actions`` are rejected. When ``None``, family ids are only
    normalised (lowercased), not checked against a catalog.
    ``family_purposes`` (see :func:`family_purpose_map`) lets a per-family
    ``charge`` be checked against the family's group (search engines never).

    Raises PolicyValidationError listing every problem found.
    """
    errors: list[str] = []

    mode = draft.get("default_mode", "monitor")
    if mode not in MODES:
        errors.append(f"default_mode must be one of {sorted(MODES)}, got {mode!r}")

    charge = _compile_charge(draft.get("charge"), errors)
    site_prices: dict[str, float] = (charge or {}).get("prices", {})
    has_default_price = "default_price_usd" in (charge or {})

    def priced(cat: str | None, route_prices: Mapping[str, float] | None = None) -> bool:
        if has_default_price:
            return True
        if cat is None:
            return False
        return cat in (route_prices or {}) or cat in site_prices

    default_actions = dict(BASELINE_DEFAULT_ACTIONS)
    for cat, action in (draft.get("default_actions") or {}).items():
        if cat not in CATEGORIES:
            errors.append(f"unknown category in default_actions: {cat!r}")
        elif _check_action(
            action, cat, f"default_actions[{cat}]", f"invalid action for {cat}", errors
        ):
            if action == CHARGE and not priced(cat):
                errors.append(
                    f"default_actions[{cat}] is charge but no price is set "
                    "(set charge.default_price_usd or charge.prices)"
                )
                continue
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
        route_prices: dict[str, float] = {}
        for cat, value in (route.get("prices") or {}).items():
            if cat not in CHARGEABLE_CATEGORIES:
                errors.append(f"routes[{i}].prices has a non-chargeable category: {cat!r}")
                continue
            price = _price(value, f"routes[{i}].prices[{cat}]", errors)
            if price is not None:
                route_prices[cat] = price
        actions: dict[str, str] = {}
        for cat, action in (route.get("actions") or {}).items():
            if cat not in CATEGORIES:
                errors.append(f"routes[{i}].actions has unknown category: {cat!r}")
            elif _check_action(
                action,
                cat,
                f"routes[{i}].actions[{cat}]",
                f"routes[{i}].actions[{cat}] invalid action",
                errors,
            ):
                if action == CHARGE and not priced(cat, route_prices):
                    errors.append(f"routes[{i}].actions[{cat}] is charge but no price is set")
                    continue
                actions[cat] = action
        compiled_route: dict[str, Any] = {"pattern": pattern, "mode": rmode, "actions": actions}
        if route_prices:
            compiled_route["prices"] = route_prices
        routes.append(compiled_route)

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
        purpose = (family_purposes or {}).get(key)
        if purpose not in CATEGORIES:
            purpose = None
        if not _check_action(
            action, purpose, f"family_actions[{fam}]", f"invalid action for family {fam}", errors
        ):
            continue
        if action == CHARGE and not priced(purpose):
            errors.append(
                f"family_actions[{fam}] is charge but no price applies to it "
                "(set charge.default_price_usd)"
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

    compiled: dict[str, Any] = {
        "site": site_id,
        "version": version,
        "default_mode": mode,
        "default_actions": default_actions,
        "family_actions": family_actions,
        "routes": routes,
        "allowlist": allowlist,
    }
    if charge is not None:
        compiled["charge"] = charge
    return compiled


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
