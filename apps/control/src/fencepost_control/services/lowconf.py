"""Low-confidence traffic flow: scan the unsure band, email one-click actions.

Hourly scan: ClickHouse events with automation score in the unsure band
(20–60) on ENFORCED traffic over the last hour, grouped by family×route. Each
group with at least ``FENCEPOST_LOWCONF_MIN`` events (default 50/hour) gets an
alert with the signals and two one-click links (block / allow): by email to
the org owner and/or to the destinations the site's rule picks (Slack gets
Block/Allow buttons, webhooks the JSON event; services/alerts.py
deliver_system_alert). The links carry an itsdangerous-signed token (7-day expiry) and apply
the action through the same ``family_actions`` override mechanism as the
Blocked view, so the decision API picks it up on its next policy refresh.

Sending: everything goes through the Emailer abstraction. With
``FENCEPOST_RESEND_API_KEY`` or ``FENCEPOST_ALERT_FROM`` empty (both default
empty), that is the console-logging emailer — nothing is ever actually sent.

Every composed notification is recorded as an ``alert_events`` row (kind
``low_confidence``) attached to a per-site system rule, so the dashboard
Alerts screen shows it.
"""

import logging
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings, get_settings
from fencepost_control.db import utcnow
from fencepost_control.emails import RenderedEmail, fmt, render_email
from fencepost_control.models import AlertEvent, AlertRule, Membership, Site, User
from fencepost_control.services.alert_config import system_rule_state, system_targets
from fencepost_control.services.alerts import AlertNotice, Notifier, deliver_system_alert
from fencepost_control.services.clickhouse import ClickHouse, format_ch_datetime, weighted
from fencepost_control.services.emailer import EmailSender
from fencepost_control.services.regions import in_region

log = logging.getLogger("fencepost.lowconf")

#: The unsure band: half-open [UNSURE_MIN, UNSURE_MAX) automation score.
UNSURE_MIN = 20
UNSURE_MAX = 60

#: One-click action links stay valid this long.
TOKEN_MAX_AGE = 7 * 24 * 3600

_SALT = "fencepost.low-confidence"


# --------------------------------------------------------------------------
# Signed one-click action tokens
# --------------------------------------------------------------------------

def _serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt=_SALT)


def sign_action_token(secret_key: str, site_id: str, family: str, action: str) -> str:
    return _serializer(secret_key).dumps({"site": site_id, "family": family, "action": action})


def read_action_token(
    secret_key: str, token: str, max_age: int = TOKEN_MAX_AGE
) -> dict[str, Any] | None:
    """The token payload, or None when the token is tampered with or expired."""
    try:
        data = _serializer(secret_key).loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict):
        return None
    return data


# --------------------------------------------------------------------------
# Band query
# --------------------------------------------------------------------------

async def unsure_band_groups(
    ch: ClickHouse, site_id: str, now: datetime
) -> list[dict[str, Any]]:
    """family×route groups of unsure-band events on enforced traffic, last hour."""
    start = now - timedelta(hours=1)
    rows = await ch.rows(
        f"SELECT family, route, {weighted()} AS c, any(request_id) AS sample "
        "FROM events WHERE site_id = {site:String} "
        "AND ts >= {from:DateTime} AND ts < {to:DateTime} "
        f"AND score >= {UNSURE_MIN} AND score < {UNSURE_MAX} "
        "AND mode = 'enforce' AND family != '' AND family != 'unknown' "
        "GROUP BY family, route ORDER BY c DESC FORMAT JSON",
        {
            "site": site_id,
            "from": format_ch_datetime(start),
            "to": format_ch_datetime(now),
        },
    )
    return [
        {
            "family": str(r["family"]),
            "route": str(r["route"]),
            "count": int(r["c"]),
            "sample": str(r.get("sample") or ""),
        }
        for r in rows
    ]


def _overridable(family: str) -> bool:
    fam = family.strip().lower()
    return bool(fam) and fam != "unknown" and not fam.startswith("spoofed:")


# --------------------------------------------------------------------------
# Email composition
# --------------------------------------------------------------------------

def action_link(base_url: str, token: str) -> str:
    return f"{base_url.rstrip('/')}/actions/low-confidence?token={quote(token)}"


def compose_email(
    site: Site,
    group: dict[str, Any],
    window_end: datetime,
    block_url: str,
    allow_url: str,
    settings: Settings | None = None,
    locale: str = "en",
) -> RenderedEmail:
    """The owner email for one qualifying family×route group."""
    window_start = window_end - timedelta(hours=1)
    return render_email(
        "low_confidence",
        settings or get_settings(),
        locale,
        site_name=site.name,
        family=group["family"],
        route=group["route"],
        count=group["count"],
        sample=group["sample"],
        unsure_min=UNSURE_MIN,
        unsure_max=UNSURE_MAX,
        window_start=fmt.moment(window_start, locale),
        window_end=fmt.clock(window_end),
        block_url=block_url,
        allow_url=allow_url,
    )


# --------------------------------------------------------------------------
# Scan
# --------------------------------------------------------------------------

def group_summary(group: dict, locale: str = "en") -> str:
    if locale == "de":
        return (
            f"{fmt.number(group['count'], 'de')} Anfragen pro Stunde im unsicheren Bereich "
            f"von {group['family']} auf {group['route']} (durchgesetzt)"
        )
    return (
        f"{group['count']:,} unsure-band requests/hour from {group['family']} "
        f"on {group['route']} (enforced)"
    )


async def _owner_email(session: AsyncSession, org_id: str) -> str | None:
    return await session.scalar(
        select(User.email)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.org_id == org_id, Membership.role == "owner")
        .order_by(User.created_at, User.id)
        .limit(1)
    )


async def _lowconf_rule(session: AsyncSession, site_id: str) -> AlertRule:
    """The per-site system rule low_confidence events hang off (get-or-create).

    The scan fires the notifications, not evaluate_alerts (it only evaluates
    EVALUATED_ALERT_KINDS); ``enabled = False`` pauses the scan for the site.
    """
    rule = await session.scalar(
        select(AlertRule).where(AlertRule.site_id == site_id, AlertRule.kind == "low_confidence")
    )
    if rule is None:
        rule = AlertRule(
            site_id=site_id, kind="low_confidence", threshold=None, destinations=[], enabled=True
        )
        session.add(rule)
        await session.flush()
    return rule


async def scan_low_confidence(
    session: AsyncSession,
    ch: ClickHouse | None,
    emailer: EmailSender,
    settings: Settings,
    now: datetime | None = None,
    region: str | None = None,
    notifier: Notifier | None = None,
) -> list[AlertEvent]:
    """Scan every active site and notify owners of qualifying unsure-band groups.

    Returns the alert events recorded. No ClickHouse configured → nothing to
    scan. The caller commits.
    """
    if ch is None:
        return []
    now = (now or utcnow()).replace(microsecond=0)
    fired: list[AlertEvent] = []

    active = select(Site).where(Site.status == "active", *in_region(region))
    sites = (await session.scalars(active)).all()
    for site in sites:
        paused, override = await system_rule_state(session, site.id, "low_confidence")
        if paused:
            continue
        min_count = int(override) if override else settings.lowconf_min
        try:
            groups = await unsure_band_groups(ch, site.id, now)
        except Exception:
            log.warning("low-confidence scan failed for %s", site.id, exc_info=True)
            continue
        qualifying = [
            g for g in groups if g["count"] >= min_count and _overridable(g["family"])
        ]
        if not qualifying:
            continue
        rule = await _lowconf_rule(session, site.id)
        targets = await system_targets(session, site, rule)
        if not targets:
            log.warning("low-confidence: nowhere to deliver for site %s; skipping", site.id)
            continue
        for group in qualifying:
            block_url = action_link(
                settings.base_url,
                sign_action_token(settings.secret_key, site.id, group["family"], "block"),
            )
            allow_url = action_link(
                settings.base_url,
                sign_action_token(settings.secret_key, site.id, group["family"], "allow"),
            )

            async def email(
                locale: str, site=site, group=group, block_url=block_url, allow_url=allow_url
            ):
                return compose_email(site, group, now, block_url, allow_url, settings, locale)

            facts = {
                "family": group["family"],
                "route": group["route"],
                "count": group["count"],
                "threshold": min_count,
            }
            notice = AlertNotice(
                kind="low_confidence",
                site_id=site.id,
                site_name=site.name,
                message=group_summary(group, "en"),
                payload=facts,
                fired_at=now,
                summary=lambda locale, group=group: group_summary(group, locale),
                email=email,
                data={**facts, "sample_request_id": group["sample"]},
                link=f"{settings.dashboard_url.rstrip('/')}/blocked",
            )
            delivered = await deliver_system_alert(
                session, site, targets, notice,
                emailer=emailer, notifier=notifier, settings=settings,
            )
            event = AlertEvent(
                rule_id=rule.id,
                site_id=site.id,
                kind="low_confidence",
                message=(
                    f"{group['count']} unsure-band requests/hour from {group['family']} "
                    f"on {group['route']} (enforced); one-click block/allow sent"
                ),
                payload={
                    "family": group["family"],
                    "route": group["route"],
                    "count": group["count"],
                    "sample_request_id": group["sample"],
                    "threshold": min_count,
                    "delivered": delivered,
                },
            )
            session.add(event)
            fired.append(event)

    await session.flush()
    return fired
