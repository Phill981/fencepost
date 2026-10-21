"""Alert rule kinds, their parameters, and alert destinations.

Two families of kinds share the ``alert_rules`` table:

- *evaluated* kinds (new_family, spike, block_rate): any number of rules per
  site; :func:`services.alerts.evaluate_alerts` checks each enabled rule and
  delivers to the rule's destinations;
- *system* kinds (low_confidence, weekly_digest, anomaly, content_theft): one
  rule per site, fired by their own scheduled scans. They go to the org owner
  by email (an ``{"owner": true}`` entry) and/or to destinations the rule
  picks; a rule without any entry (every rule written before destinations
  existed for them) means the owner only. A missing rule means "on with
  defaults"; ``enabled = False`` pauses the scan for that site
  (:func:`system_rule_state`).

Destinations are rows of ``alert_destinations`` (email, Slack incoming
webhook or a generic signed webhook, services/webhooks.py); a rule points at
them with ``{"destination_id": ...}`` entries.
Inline ``{"type": "email", "to": ...}`` / ``{"type": "slack", "url": ...}``
entries written through the management API keep working unchanged.
"""

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings
from fencepost_control.models import (
    ALERT_KINDS,
    EVALUATED_ALERT_KINDS,
    AlertDestination,
    AlertRule,
    Membership,
    Site,
    User,
)
from fencepost_control.services import locale as loc
from fencepost_control.services import webhooks

SYSTEM_ALERT_KINDS = tuple(k for k in ALERT_KINDS if k not in EVALUATED_ALERT_KINDS)

#: The pseudo destination id of "email the organization owner" (system kinds).
OWNER = "owner"

#: Dashboard spelling of kinds that differ from the stored one.
KIND_OUT = {"block_rate": "block_rate_change"}
KIND_IN = {v: k for k, v in KIND_OUT.items()}

LABELS = {
    "new_family": "New family seen",
    "spike": "Traffic spike",
    "block_rate": "Block-rate change",
    "low_confidence": "Low-confidence traffic",
    "weekly_digest": "Weekly digest",
    "anomaly": "Traffic anomaly",
    "content_theft": "Fresh content scraped fast",
}


@dataclass(frozen=True)
class ThresholdSpec:
    label: str
    unit: str
    default: float
    min: float
    max: float
    step: float
    integer: bool = False


def kind_in(kind: str) -> str | None:
    """Stored kind for a dashboard or stored spelling; None when unknown."""
    kind = KIND_IN.get(kind, kind)
    return kind if kind in ALERT_KINDS else None


def threshold_spec(kind: str, settings: Settings) -> ThresholdSpec | None:
    if kind == "spike":
        return ThresholdSpec("Multiplier", "×", 3.0, 1.1, 100.0, 0.1)
    if kind == "block_rate":
        return ThresholdSpec("Multiplier", "×", 2.0, 1.1, 100.0, 0.1)
    if kind == "low_confidence":
        return ThresholdSpec(
            "Requests per hour", "req/h", float(settings.lowconf_min), 1, 100_000, 1, True
        )
    return None


def describe(kind: str, threshold: float | None, settings: Settings) -> str:
    """Plain-language "fires when" for one rule."""
    # Imported here: the scan modules import this one (system_rule_state).
    from fencepost_control.services import anomaly, theft

    spec = threshold_spec(kind, settings)
    value = threshold if threshold is not None else (spec.default if spec else None)
    if kind == "new_family":
        return "a bot family was added to or updated in the catalog in the last 24 h"
    if kind == "spike":
        return f"last full hour's decisions > {value:g}× the trailing 24 h hourly average"
    if kind == "block_rate":
        return (
            f"last hour's block rate > {value:g}× the trailing 24 h rate (and above 5%)"
        )
    if kind == "low_confidence":
        return (
            f"≥ {value:g} unsure-band (score 20–60) requests/hour from one family on one "
            "enforced route"
        )
    if kind == "weekly_digest":
        day = settings.digest_weekday.strip().capitalize()
        return f"every {day}: last week's numbers" if day else "disabled on this deployment"
    if kind == "anomaly":
        return (
            f"a route or family deviates from its 14-day baseline (robust z ≥ "
            f"{anomaly.z_threshold():g} and ≥ {anomaly.min_delta():g} requests/hour)"
        )
    if kind == "content_theft":
        return (
            f"a page first seen in the last {int(theft.FRESH_WINDOW.total_seconds() // 3600)} h "
            f"is fetched within {int(theft.FAST_WINDOW.total_seconds() // 60)} min by "
            f"≥ {theft.MIN_FAMILIES} automated families or ≥ {theft.MIN_PREFIXES} "
            "unverified networks"
        )
    return kind


def describe_params(kind: str, threshold: float | None, settings: Settings) -> dict[str, Any]:
    """The numbers in :func:`describe`, for the dashboard's own wording of it."""
    from fencepost_control.services import anomaly, theft

    spec = threshold_spec(kind, settings)
    value = threshold if threshold is not None else (spec.default if spec else None)
    if kind in ("spike", "block_rate", "low_confidence"):
        return {"value": value}
    if kind == "weekly_digest":
        return {"day": settings.digest_weekday.strip().lower()}
    if kind == "anomaly":
        return {"z": anomaly.z_threshold(), "delta": anomaly.min_delta()}
    if kind == "content_theft":
        return {
            "hours": int(theft.FRESH_WINDOW.total_seconds() // 3600),
            "minutes": int(theft.FAST_WINDOW.total_seconds() // 60),
            "families": theft.MIN_FAMILIES,
            "prefixes": theft.MIN_PREFIXES,
        }
    return {}


def schedule(kind: str) -> str:
    if kind in EVALUATED_ALERT_KINDS:
        return "checked by the daily job"
    if kind == "weekly_digest":
        return "weekly"
    return "checked hourly (needs ClickHouse)"


def kind_specs(settings: Settings) -> list[dict[str, Any]]:
    out = []
    for kind in ALERT_KINDS:
        spec = threshold_spec(kind, settings)
        out.append(
            {
                "kind": KIND_OUT.get(kind, kind),
                "label": LABELS[kind],
                "system": kind in SYSTEM_ALERT_KINDS,
                "description": describe(kind, None, settings),
                "params": describe_params(kind, None, settings),
                "schedule": schedule(kind),
                "delivery": (
                    "the destinations you pick"
                    if kind in EVALUATED_ALERT_KINDS
                    else "the organization owner by email and/or the destinations you pick"
                ),
                "threshold": None
                if spec is None
                else {
                    "label": spec.label,
                    "unit": spec.unit,
                    "default": spec.default,
                    "min": spec.min,
                    "max": spec.max,
                    "step": spec.step,
                    "integer": spec.integer,
                },
            }
        )
    return out


class AlertConfigError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status


def check_threshold(kind: str, value: float | None, settings: Settings) -> float | None:
    """The value to store (None = default); raises AlertConfigError when out of range."""
    if value is None:
        return None
    spec = threshold_spec(kind, settings)
    if spec is None:
        raise AlertConfigError(422, f"{LABELS[kind]} has no adjustable threshold.")
    if not (spec.min <= value <= spec.max):
        raise AlertConfigError(
            422, f"{spec.label} must be between {spec.min:g} and {spec.max:g}."
        )
    if spec.integer and value != int(value):
        raise AlertConfigError(422, f"{spec.label} must be a whole number.")
    return float(value)


async def system_rule_state(
    session: AsyncSession, site_id: str, kind: str
) -> tuple[bool, float | None]:
    """(paused, threshold override) of a site's system rule; no rule = on, defaults."""
    rule = await session.scalar(
        select(AlertRule)
        .where(AlertRule.site_id == site_id, AlertRule.kind == kind)
        .order_by(AlertRule.created_at, AlertRule.id)
        .limit(1)
    )
    if rule is None:
        return False, None
    return (not rule.enabled), rule.threshold


# --------------------------------------------------------------------------
# Destinations
# --------------------------------------------------------------------------

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+\Z")


def check_target(kind: str, target: str, settings: Settings) -> str:
    """Normalized target for a new destination; raises AlertConfigError when invalid."""
    target = (target or "").strip()
    if kind == "email":
        if len(target) > 320 or not _EMAIL.match(target):
            raise AlertConfigError(422, "Enter a valid email address.")
        return target.lower()
    if kind == "slack":
        parts = urlsplit(target)
        hosts = settings.slack_response_host_list
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or host not in hosts:
            raise AlertConfigError(
                422,
                "Slack destinations must be an incoming-webhook URL on "
                f"{' or '.join(hosts) or 'an allowed host'} (https://hooks.slack.com/services/…).",
            )
        if not parts.path.startswith("/services/") or len(parts.path) <= len("/services/"):
            raise AlertConfigError(
                422, "That is not an incoming-webhook URL (it should contain /services/…)."
            )
        if len(target) > 500:
            raise AlertConfigError(422, "That URL is too long.")
        return target
    if kind == "webhook":
        try:
            return webhooks.check_url(target, settings.webhook_allow_private)
        except webhooks.WebhookUrlError as exc:
            raise webhook_url_error(exc) from exc
    raise AlertConfigError(
        422, f"Unknown destination kind '{kind}' (use email, slack or webhook)."
    )


def webhook_url_error(exc: "webhooks.WebhookUrlError") -> AlertConfigError:
    if exc.reason == "long":
        return AlertConfigError(422, "That URL is too long.")
    if exc.reason == "scheme":
        return AlertConfigError(422, "Webhook URLs must start with https://.")
    if exc.reason == "credentials":
        return AlertConfigError(
            422, "Webhook URLs must not contain a user name or password; Fencepost signs "
            "every request instead."
        )
    if exc.reason == "private":
        return AlertConfigError(
            422, f"{exc.host} is not a public address; webhooks only go to the public internet."
        )
    if exc.reason == "unresolvable":
        return AlertConfigError(422, f"{exc.host} does not resolve to any address.")
    return AlertConfigError(422, "That is not a valid webhook URL.")


#: Keys an inline destination may carry besides its target.
_INLINE_EXTRA = {"locale": str, "interactive": bool}


async def check_rule_destinations(
    session: AsyncSession, site: Site, entries: list[dict[str, Any]], settings: Settings
) -> list[dict[str, Any]]:
    """Validated destination entries for a rule written through the management API.

    ``{"destination_id"}`` must be a destination of this site, ``{"owner": true}``
    is the org owner, inline Slack URLs follow the destination rules
    (hooks.slack.com only) and inline email goes only to members of the org.
    Anything else (inline webhooks, unknown keys) is refused.
    """
    if len(entries) > 20:
        raise AlertConfigError(422, "A rule can have at most 20 destinations.")
    out: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise AlertConfigError(422, "Each destination must be an object.")
        if entry.get("owner") is True and set(entry) == {"owner"}:
            out.append({"owner": True})
            continue
        if "destination_id" in entry:
            dest = await session.get(AlertDestination, str(entry["destination_id"]))
            if dest is None or dest.site_id != site.id:
                raise AlertConfigError(404, "Destination not found")
            out.append({"destination_id": dest.id})
            continue
        kind = entry.get("type")
        target_key = {"slack": "url", "email": "to"}.get(str(kind))
        if target_key is None:
            raise AlertConfigError(
                422, "Inline destinations are email or slack; add webhooks as a destination."
            )
        extra = set(entry) - {"type", target_key} - set(_INLINE_EXTRA)
        if extra or any(
            k in entry and not isinstance(entry[k], t) for k, t in _INLINE_EXTRA.items()
        ):
            raise AlertConfigError(422, "Each destination must be an object.")
        target = check_target(str(kind), str(entry.get(target_key) or ""), settings)
        if kind == "email":
            member = await session.scalar(
                select(User.id)
                .join(Membership, Membership.user_id == User.id)
                .where(Membership.org_id == site.org_id, func.lower(User.email) == target)
            )
            if member is None:
                raise AlertConfigError(
                    422, "Alert emails go only to members of the organisation."
                )
        clean = {"type": kind, target_key: target}
        clean.update({k: entry[k] for k in _INLINE_EXTRA if k in entry})
        out.append(clean)
    return out


def mask_target(kind: str, target: str) -> str:
    """What the dashboard shows: Slack webhook URLs are secrets, keep only a hint."""
    if kind == "webhook":
        return webhooks.mask_url(target)
    if kind != "slack":
        return target
    parts = urlsplit(target)
    tail = parts.path.rstrip("/")[-4:]
    return f"{parts.hostname}/services/…{tail}"


async def site_destinations(session: AsyncSession, site_id: str) -> list[AlertDestination]:
    return list(
        (
            await session.scalars(
                select(AlertDestination)
                .where(AlertDestination.site_id == site_id)
                .order_by(AlertDestination.created_at, AlertDestination.id)
            )
        ).all()
    )


def destination_refs(rule: AlertRule) -> list[str]:
    return [
        str(d["destination_id"])
        for d in rule.destinations or []
        if isinstance(d, dict) and d.get("destination_id")
    ]


def inline_destinations(rule: AlertRule) -> list[dict[str, Any]]:
    return [
        d
        for d in rule.destinations or []
        if isinstance(d, dict) and not d.get("destination_id") and not d.get("owner")
    ]


def includes_owner(rule: AlertRule | None) -> bool:
    """System rules: whether the org owner is emailed (no entries at all = yes)."""
    if rule is None:
        return True
    entries = [d for d in rule.destinations or [] if isinstance(d, dict)]
    return not entries or any(d.get("owner") for d in entries)


def as_inline(dest: AlertDestination) -> dict[str, Any]:
    if dest.kind == "slack":
        return {"type": "slack", "url": dest.target, "destination_id": dest.id}
    if dest.kind == "webhook":
        return {"type": "webhook", "url": dest.target, "destination_id": dest.id}
    return {"type": "email", "to": dest.target, "destination_id": dest.id}


async def expand_destinations(session: AsyncSession, rule: AlertRule) -> list[dict[str, Any]]:
    """The rule's deliverable destinations: enabled referenced rows + inline entries."""
    refs = destination_refs(rule)
    rows: dict[str, AlertDestination] = {}
    if refs:
        found = await session.scalars(
            select(AlertDestination).where(
                AlertDestination.id.in_(refs), AlertDestination.site_id == rule.site_id
            )
        )
        rows = {d.id: d for d in found.all()}
    out = [as_inline(rows[r]) for r in refs if r in rows and rows[r].enabled]
    inline = inline_destinations(rule)
    if any(d.get("type") == "email" for d in inline):
        # Inline email written before the API checked it: org members only.
        members = set(
            (
                await session.scalars(
                    select(func.lower(User.email))
                    .join(Membership, Membership.user_id == User.id)
                    .join(Site, Site.org_id == Membership.org_id)
                    .where(Site.id == rule.site_id)
                )
            ).all()
        )
        inline = [
            d for d in inline
            if d.get("type") != "email" or str(d.get("to", "")).lower() in members
        ]
    return await with_locales(session, rule.site_id, out + inline)


async def owner_of_site(session: AsyncSession, site_id: str) -> tuple[str | None, str | None]:
    """(email, stored locale) of the site's org owner (the first one)."""
    row = (
        await session.execute(
            select(User.email, User.locale)
            .join(Membership, Membership.user_id == User.id)
            .join(Site, Site.org_id == Membership.org_id)
            .where(Site.id == site_id, Membership.role == "owner")
            .order_by(User.created_at, User.id)
            .limit(1)
        )
    ).first()
    return (row[0], row[1]) if row else (None, None)


async def with_locales(
    session: AsyncSession, site_id: str, dests: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Every destination gets a language: an email address its account's, else the
    org owner's; Slack and webhooks the org owner's (like the emails)."""
    if not dests:
        return dests
    _, owner_locale = await owner_of_site(session, site_id)
    out = []
    for d in dests:
        if d.get("type") == "email" and d.get("to"):
            d = {**d, "locale": await loc.for_email(session, str(d["to"]), owner_locale)}
        else:
            d = {**d, "locale": loc.pick(owner_locale)}
        out.append(d)
    return out


async def system_targets(
    session: AsyncSession, site: Site, rule: AlertRule | None
) -> list[dict[str, Any]]:
    """Where a system alert of ``rule`` goes: the owner (email) and/or enabled destinations."""
    out: list[dict[str, Any]] = []
    if includes_owner(rule):
        owner, _ = await owner_of_site(session, site.id)
        if owner:
            out = await with_locales(session, site.id, [{"type": "email", "to": owner}])
    picked = await expand_destinations(session, rule) if rule is not None else []
    emailed = {d.get("to") for d in out}
    return out + [d for d in picked if d.get("type") != "email" or d.get("to") not in emailed]


def delivered_label(dest: dict[str, Any]) -> str:
    if dest.get("type") == "email":
        return f"email:{dest.get('to')}"
    if dest.get("type") == "slack":
        return "slack:" + mask_target("slack", str(dest.get("url", "")))
    if dest.get("type") == "webhook":
        return "webhook:" + mask_target("webhook", str(dest.get("url", "")))
    return str(dest.get("type"))
