"""Policy reasoning helpers: mirror the decision API's precedence locally.

Precedence (see apps/control/.../policy_compiler.py):
allowlist > family_actions (per-family override) > first route rule with an
action for the family's group > site default for the group.
``spoofed:*`` families (bots that fail verification) never match an override.
"""

import difflib
from dataclasses import dataclass, field
from typing import Any

GROUPS = (
    "search_engine",
    "ai_training",
    "ai_search",
    "ai_agent",
    "unverified_automation",
    "unknown",
)

_PURPOSE_TO_GROUP = {
    "search_engine": "search_engine",
    "search": "search_engine",
    "ai_training": "ai_training",
    "training": "ai_training",
    "ai_search": "ai_search",
    "ai_agent": "ai_agent",
    "agent": "ai_agent",
}

ACTION_VERBS = {
    "allow": "Allow",
    "limit": "Rate-limit",
    "block": "Block",
    "tarpit": "Tarpit",
    "cache": "Serve cached pages to",
}


def group_for_purpose(purpose: str | None) -> str:
    return _PURPOSE_TO_GROUP.get((purpose or "").strip().lower(), "ai_training")


def match_route(pattern: str, route: str) -> bool:
    if pattern.endswith("*"):
        return route.startswith(pattern[:-1])
    return route == pattern


def _norm(value: str | None) -> str:
    return (value or "").strip().lower()


@dataclass
class Family:
    """One bot family, merged from whatever sources had it."""

    id: str  # canonical "operator:bot" id when known
    name: str
    operator: str = "Unknown"
    group: str | None = None
    purpose: str | None = None
    aliases: set[str] = field(default_factory=set)
    catalog: dict[str, Any] | None = None
    observed: dict[str, Any] | None = None  # row from GET /families
    blocked: dict[str, Any] | None = None  # row from GET /blocked


def _slug(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum() or ch == "-")


def canonical_id(catalog_row: dict[str, Any]) -> str:
    slug = _norm(catalog_row.get("id"))
    op = _slug(catalog_row.get("operator") or "")
    return f"{op}:{slug}" if op and ":" not in slug else slug


class FamilyIndex:
    """Resolves the many spellings of a family (catalog slug, canonical id,
    display name, dashboard ``fam_*`` id, UA token) to one :class:`Family`."""

    def __init__(self) -> None:
        self._by_alias: dict[str, Family] = {}
        self.families: list[Family] = []

    def _register(self, fam: Family, *aliases: str | None) -> None:
        for alias in aliases:
            key = _norm(alias)
            if key:
                fam.aliases.add(key)
                self._by_alias.setdefault(key, fam)

    def lookup(self, spelling: str) -> Family | None:
        key = _norm(spelling)
        fam = self._by_alias.get(key)
        if fam is None and ":" in key and not key.startswith("spoofed:"):
            fam = self._by_alias.get(key.split(":", 1)[1])
        return fam

    def add_catalog(self, rows: list[dict[str, Any]]) -> None:
        for row in rows:
            cid = canonical_id(row)
            tokens = [str(t) for t in row.get("ua_tokens") or []]
            fam = self.lookup(cid) or Family(
                id=cid,
                name=tokens[0] if tokens else str(row.get("id")),
                operator=str(row.get("operator") or "Unknown"),
            )
            if fam not in self.families:
                self.families.append(fam)
            fam.id = cid
            fam.catalog = row
            fam.purpose = row.get("purpose")
            fam.group = fam.group or group_for_purpose(row.get("purpose"))
            op = _slug(row.get("operator") or "")
            self._register(fam, cid, row.get("id"), *tokens, *(f"{op}:{t}" for t in tokens if op))

    def add_observed(self, rows: list[dict[str, Any]]) -> None:
        for row in rows:
            name = str(row.get("name") or "")
            fam = self.lookup(name) or self.lookup(str(row.get("id") or ""))
            if fam is None:
                fam = Family(id=name.lower() or str(row.get("id")), name=name)
                self.families.append(fam)
            fam.observed = row
            fam.name = fam.name or name
            if fam.operator == "Unknown" and row.get("operator"):
                fam.operator = str(row["operator"])
            if row.get("group"):
                fam.group = str(row["group"])
            self._register(fam, name, row.get("id"))

    def add_blocked(self, rows: list[dict[str, Any]]) -> None:
        for row in rows:
            fid = str(row.get("id") or "")
            fam = self._by_alias.get(_norm(fid))
            if fam is None and not fid.startswith("spoofed:"):
                fam = self.lookup(fid) or self.lookup(str(row.get("name") or ""))
            if fam is None:
                name = str(row.get("name") or fid)
                fam = Family(
                    id=fid,
                    name=f"{name} (spoofed)" if fid.startswith("spoofed:") else name,
                    operator=str(row.get("operator") or "Unknown"),
                    group=row.get("group"),
                )
                self.families.append(fam)
            if fid.startswith("spoofed:") and fam.id != fid:
                continue  # never merge spoofed traffic into the genuine family
            fam.blocked = row
            if not fam.id or ":" not in fam.id:
                fam.id = fid
            fam.group = fam.group or row.get("group")
            self._register(fam, fid, fam.name if fid.startswith("spoofed:") else row.get("name"))

    def suggestions(self, spelling: str, n: int = 5) -> list[str]:
        ids = sorted({f.id for f in self.families} | set(self._by_alias))
        return difflib.get_close_matches(_norm(spelling), ids, n=n, cutoff=0.4)


@dataclass
class Decision:
    action: str
    source: str  # "family_override" | "route:/blog/*" | "default"
    text: str


def override_for(policy: dict[str, Any], family_id: str) -> str | None:
    key = _norm(family_id)
    if key.startswith("spoofed:"):
        return None
    overrides = {_norm(f): str(a) for f, a in (policy.get("family_actions") or {}).items()}
    if key in overrides:
        return overrides[key]
    if ":" not in key:  # bare slug/name (catalog unavailable): match "operator:<key>"
        for fam, action in overrides.items():
            if fam.split(":", 1)[-1] == key:
                return action
    return None


def route_rules_for(policy: dict[str, Any], group: str) -> list[dict[str, Any]]:
    out = []
    for route in policy.get("routes") or []:
        action = (route.get("actions") or {}).get(group)
        if action:
            out.append(
                {
                    "pattern": route.get("pattern", "/"),
                    "action": action,
                    "mode": route.get("mode") or policy.get("default_mode", "monitor"),
                }
            )
    return out


def default_for(policy: dict[str, Any], group: str) -> str:
    return str((policy.get("default_actions") or {}).get(group, "allow"))


def decide(
    policy: dict[str, Any], group: str, family_id: str, *, ignore_override: bool = False
) -> list[Decision]:
    """The decision chain for a family, most specific first.

    With an override, one entry (it applies on every route). Otherwise one
    entry per route rule that covers the group, then the site default for
    every other route.
    """
    if not ignore_override:
        action = override_for(policy, family_id)
        if action:
            return [Decision(action, "family_override", f"per-family override → {action} (all routes)")]
    chain = [
        Decision(
            r["action"],
            f"route:{r['pattern']}",
            f"route rule {r['pattern']} → {r['action']} for {group} ({r['mode']})",
        )
        for r in route_rules_for(policy, group)
    ]
    default = default_for(policy, group)
    where = "on all other routes" if chain else "on all routes"
    mode = policy.get("default_mode", "monitor")
    chain.append(Decision(default, "default", f"site default for {group} → {default} {where} ({mode})"))
    return chain


def summarize_policy(policy: dict[str, Any]) -> list[str]:
    lines = [
        f"Site {policy.get('site', '?')}, policy version {policy.get('version', '?')}"
        + (" (baseline — never saved)" if policy.get("version") == 0 else ""),
        f"Default mode: {policy.get('default_mode', 'monitor')}"
        + (
            " — actions are logged but NOT enforced unless a route rule says enforce"
            if policy.get("default_mode", "monitor") == "monitor"
            else " — actions are enforced"
        ),
    ]
    defaults = policy.get("default_actions") or {}
    if defaults:
        lines.append("Site defaults: " + ", ".join(f"{g} → {a}" for g, a in defaults.items()))
    overrides = policy.get("family_actions") or {}
    if overrides:
        lines.append(
            "Per-family overrides (beat every route and default): "
            + ", ".join(f"{f} → {a}" for f, a in sorted(overrides.items()))
        )
    else:
        lines.append("Per-family overrides: none")
    routes = policy.get("routes") or []
    if routes:
        for r in routes:
            acts = ", ".join(f"{g} → {a}" for g, a in (r.get("actions") or {}).items()) or "no actions"
            lines.append(f"Route {r.get('pattern')} ({r.get('mode')}): {acts}")
    else:
        lines.append("Route rules: none")
    allow = policy.get("allowlist") or []
    if allow:
        lines.append(
            "Allowlist (always allowed, highest precedence): "
            + ", ".join(f"{e.get('kind')}={e.get('value')}" for e in allow[:20])
            + (f" (+{len(allow) - 20} more)" if len(allow) > 20 else "")
        )
    return lines
