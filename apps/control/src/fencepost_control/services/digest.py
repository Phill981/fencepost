"""Weekly "Your week in bots" digest: one email (text + HTML) per site per week.

Composition pulls from ClickHouse with the same client and parameterized-query
patterns as :mod:`dashboard_stats`: last-7-days totals vs the 7 days before
(requests, automated share, blocked/limited), the top families with a trend
direction, families seen for the first time this week, and exactly one
recommendation chosen by priority:

1. the site is still in monitor mode with more than a week of events behind it
   → suggest enforcing (links /policies);
2. a family racked up more than ``FENCEPOST_LOWCONF_MIN`` unsure-band events
   this week → point at it (links /blocked);
3. the unverified-automation share of requests rose more than 20% relative to
   the previous week → mention it (links /traffic);
4. otherwise a quiet "nothing needs your attention" line.

Sending: everything goes through the Emailer abstraction. With
``FENCEPOST_RESEND_API_KEY`` or ``FENCEPOST_ALERT_FROM`` empty (both default
empty), that is the console-logging emailer — nothing is ever actually sent.

Each composed digest is recorded as an ``alert_events`` row (kind
``weekly_digest``) carrying the ISO week key; :func:`send_weekly_digests`
checks those rows first, so re-runs within the same calendar week never
double-send. No ClickHouse configured → the digest is skipped with a log line
(numbers are never fabricated into an email).
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings
from fencepost_control.db import utcnow
from fencepost_control.emails import RenderedEmail, fmt, render_email
from fencepost_control.models import AlertEvent, AlertRule, Site
from fencepost_control.services.alert_config import system_rule_state, system_targets
from fencepost_control.services.alerts import AlertNotice, Notifier, deliver_system_alert
from fencepost_control.services.classification import (
    HUMAN_SCORE_MAX,
    classify_event,
    is_automated,
)
from fencepost_control.services.clickhouse import (
    ClickHouse,
    format_ch_datetime,
    parse_ch_datetime,
    weighted,
)
from fencepost_control.services.emailer import EmailSender
from fencepost_control.services.lowconf import UNSURE_MAX, UNSURE_MIN
from fencepost_control.services.regions import in_region

log = logging.getLogger("fencepost.digest")

DIGEST_KIND = "weekly_digest"
WINDOW_DAYS = 7
TOP_FAMILIES = 5

#: Recommendation 3 fires when the unverified-automation share of requests
#: rose by more than this, relative to the previous week (0.2 = +20%).
UNVERIFIED_RISE_MIN = 0.20

_WHERE = "site_id = {site:String} AND ts >= {from:DateTime} AND ts < {to:DateTime}"
_REAL_FAMILY = "family != '' AND family != 'unknown'"


def week_key(now: datetime) -> str:
    """The ISO calendar week a digest run belongs to, e.g. ``2026-W42``."""
    iso = now.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _window_params(site_id: str, start: datetime, end: datetime) -> dict[str, str]:
    return {
        "site": site_id,
        "from": format_ch_datetime(start),
        "to": format_ch_datetime(end),
    }


# --------------------------------------------------------------------------
# ClickHouse pulls
# --------------------------------------------------------------------------

@dataclass
class WeekStats:
    requests: int = 0
    automated: int = 0
    unverified: int = 0
    blocked: int = 0
    limited: int = 0
    families: dict[str, int] = field(default_factory=dict)

    @property
    def automated_pct(self) -> float:
        return 0.0 if self.requests == 0 else round(self.automated / self.requests * 100, 1)

    @property
    def unverified_share(self) -> float:
        return 0.0 if self.requests == 0 else self.unverified / self.requests


async def _week_stats(ch: ClickHouse, site_id: str, start: datetime, end: datetime) -> WeekStats:
    """One week's totals, classified in Python (classify_event, never SQL)."""
    rows = await ch.rows(
        f"SELECT family, verified, score < {HUMAN_SCORE_MAX} AS low_score, verdict, "
        f"{weighted()} AS c FROM events WHERE {_WHERE} "
        "GROUP BY family, verified, low_score, verdict FORMAT JSON",
        _window_params(site_id, start, end),
    )
    stats = WeekStats()
    for row in rows:
        family = str(row.get("family") or "")
        verified = bool(row.get("verified"))
        score = 0 if row.get("low_score") else HUMAN_SCORE_MAX
        cls = classify_event(family, verified, score, None)
        count = int(row["c"])
        stats.requests += count
        if is_automated(cls):
            stats.automated += count
        if cls == "unverified_automation":
            stats.unverified += count
        verdict = str(row.get("verdict") or "")
        if verdict == "block":
            stats.blocked += count
        elif verdict in ("limit", "cache", "tarpit"):  # all read as "limited"
            stats.limited += count
        fam = family.strip().lower()
        if fam and fam != "unknown":
            stats.families[family] = stats.families.get(family, 0) + count
    return stats


async def _family_first_seen(ch: ClickHouse, site_id: str) -> dict[str, datetime]:
    """All-time min(ts) per family — a family is "new" when that falls in the window."""
    rows = await ch.rows(
        "SELECT family, min(ts) AS first_seen FROM events "
        f"WHERE site_id = {{site:String}} AND {_REAL_FAMILY} "
        "GROUP BY family FORMAT JSON",
        {"site": site_id},
    )
    return {str(r["family"]): parse_ch_datetime(str(r["first_seen"])) for r in rows}


async def _site_first_event(ch: ClickHouse, site_id: str) -> datetime | None:
    rows = await ch.rows(
        # count() only answers "any event at all?" — a row count is right here.
        "SELECT min(ts) AS first_seen, count() AS c "
        "FROM events WHERE site_id = {site:String} FORMAT JSON",
        {"site": site_id},
    )
    if not rows or int(rows[0].get("c") or 0) == 0:
        return None
    return parse_ch_datetime(str(rows[0]["first_seen"]))


async def _unsure_counts(
    ch: ClickHouse, site_id: str, start: datetime, end: datetime
) -> list[tuple[str, int]]:
    """(family, count) of unsure-band events this week, biggest first."""
    rows = await ch.rows(
        f"SELECT family, {weighted()} AS c FROM events "
        f"WHERE {_WHERE} AND score >= {UNSURE_MIN} AND score < {UNSURE_MAX} "
        f"AND {_REAL_FAMILY} GROUP BY family ORDER BY c DESC FORMAT JSON",
        _window_params(site_id, start, end),
    )
    return [(str(r["family"]), int(r["c"])) for r in rows]


# --------------------------------------------------------------------------
# Recommendation (exactly one, by priority)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Recommendation:
    kind: str  # enforce / unsure_family / unverified_rise / quiet
    text: str  # English, as stored in the alert history
    link: str | None
    params: dict[str, Any] = field(default_factory=dict)

    def text_in(self, locale: str) -> str:
        if locale != "de":
            return self.text
        p = self.params
        if self.kind == "enforce":
            return (
                f"Sie haben {p['days']} Tage Überwachungsdaten – erwägen Sie, "
                "Inhaltsrouten durchzusetzen."
            )
        if self.kind == "unsure_family":
            return (
                f"{p['family']} hat diese Woche {fmt.number(p['count'], 'de')} Anfragen im "
                f"unsicheren Bereich (Score {UNSURE_MIN}–{UNSURE_MAX}) gesendet – eine "
                "Entscheidung lohnt sich."
            )
        if self.kind == "unverified_rise":
            return (
                "Nicht verifizierte Automatisierung stieg im Wochenvergleich von "
                f"{fmt.percent(p['previous'], 'de')} auf {fmt.percent(p['current'], 'de')} "
                "der Anfragen."
            )
        return "Diese Woche braucht nichts Ihre Aufmerksamkeit."


def _dash_link(settings: Settings, path: str) -> str:
    return settings.dashboard_url.rstrip("/") + path


def choose_recommendation(
    site: Site,
    settings: Settings,
    now: datetime,
    site_first: datetime | None,
    unsure: list[tuple[str, int]],
    cur: WeekStats,
    prev: WeekStats,
) -> Recommendation:
    # (a) Monitor mode with more than a week of data behind it.
    if site.default_mode == "monitor" and site_first is not None:
        days = (now - site_first).days
        if days > WINDOW_DAYS:
            return Recommendation(
                "enforce",
                f"You have {days} days of monitor data — consider enforcing content routes.",
                _dash_link(settings, "/policies"),
                {"days": days},
            )
    # (b) A family with a pile of unsure-band events waiting for a decision.
    if unsure and unsure[0][1] > settings.lowconf_min:
        family, count = unsure[0]
        return Recommendation(
            "unsure_family",
            f"{family} sent {count:,} unsure-band requests "
            f"(score {UNSURE_MIN}-{UNSURE_MAX}) this week — worth a decision.",
            _dash_link(settings, "/blocked"),
            {"family": family, "count": count},
        )
    # (c) Unverified automation share up >20% relative to the previous week.
    cur_share, prev_share = cur.unverified_share, prev.unverified_share
    if prev_share > 0 and (cur_share - prev_share) / prev_share > UNVERIFIED_RISE_MIN:
        return Recommendation(
            "unverified_rise",
            f"Unverified automation rose from {prev_share * 100:.1f}% to "
            f"{cur_share * 100:.1f}% of requests week over week.",
            _dash_link(settings, "/traffic"),
            {"previous": round(prev_share * 100, 1), "current": round(cur_share * 100, 1)},
        )
    return Recommendation("quiet", "Nothing needs your attention this week.", None)


# --------------------------------------------------------------------------
# Composition
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Digest:
    subject: str
    body: str
    payload: dict[str, Any]
    html: str = ""


_TREND_DE = {"new": "neu", "up": "steigend", "down": "fallend", "flat": "gleich"}


def _trend(current: int, before: int, locale: str = "en") -> str:
    if before == 0:
        trend = "new"
    elif current > before:
        trend = "up"
    elif current < before:
        trend = "down"
    else:
        trend = "flat"
    return _TREND_DE[trend] if locale == "de" else trend


def _requests_delta(cur: int, prev: int, locale: str = "en") -> str:
    de = locale == "de"
    if prev == 0:
        if de:
            return "k. A. zur Vorwoche (keine früheren Daten)"
        return "n/a vs previous week (no earlier data)"
    pct = round((cur - prev) / prev * 100, 1)
    if de:
        return f"{fmt.signed(pct, 'de')}{fmt.NBSP}% zur Vorwoche"
    return f"{pct:+.1f}% vs previous week"


def digest_summary(payload: dict[str, Any], locale: str = "en") -> str:
    """The digest in one line (Slack, webhooks)."""
    if locale == "de":
        return (
            f"Letzte Woche: {fmt.number(payload['requests'], 'de')} Anfragen, "
            f"{fmt.percent(payload['automated_pct'], 'de')} automatisiert, "
            f"{fmt.number(payload['blocked'], 'de')} blockiert."
        )
    return (
        f"Last week: {payload['requests']:,} requests, {payload['automated_pct']}% automated, "
        f"{payload['blocked']:,} blocked."
    )


async def compose_digest(
    ch: ClickHouse,
    site: Site,
    settings: Settings,
    now: datetime | None = None,
    window_days: int = WINDOW_DAYS,
    locale: str = "en",
) -> Digest:
    """The digest email for one site: last `window_days` vs the period before."""
    now = (now or utcnow()).replace(microsecond=0)
    start = now - timedelta(days=window_days)
    prev_start = start - timedelta(days=window_days)

    cur = await _week_stats(ch, site.id, start, now)
    prev = await _week_stats(ch, site.id, prev_start, start)
    first_seen = await _family_first_seen(ch, site.id)
    site_first = await _site_first_event(ch, site.id)
    unsure = await _unsure_counts(ch, site.id, start, now)
    reco = choose_recommendation(site, settings, now, site_first, unsure, cur, prev)
    return build_digest(site, settings, start, now, cur, prev, first_seen, reco, locale)


def build_digest(
    site: Site,
    settings: Settings,
    start: datetime,
    now: datetime,
    cur: WeekStats,
    prev: WeekStats,
    first_seen: dict[str, datetime],
    reco: Recommendation,
    locale: str = "en",
) -> Digest:
    """Render the digest from already-pulled numbers (pure; the preview CLI uses it)."""
    top = sorted(cur.families.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_FAMILIES]
    new_families = sorted(
        ((fam, ts) for fam, ts in first_seen.items() if start <= ts < now),
        key=lambda item: item[1],
    )
    mail = render_email(
        DIGEST_KIND,
        settings,
        locale,
        site_name=site.name,
        week_from=fmt.day(start, locale),
        week_to=fmt.day(now, locale),
        requests=cur.requests,
        requests_delta=_requests_delta(cur.requests, prev.requests, locale),
        automated_pct=cur.automated_pct,
        prev_automated_pct=prev.automated_pct,
        pts_delta=round(cur.automated_pct - prev.automated_pct, 1),
        blocked=cur.blocked,
        limited=cur.limited,
        top_families=[
            {"family": f, "requests": c, "trend": _trend(c, prev.families.get(f, 0), locale)}
            for f, c in top
        ],
        new_families=[{"family": f, "date": fmt.day(ts, locale)} for f, ts in new_families],
        recommendation={"text": reco.text_in(locale), "link": reco.link},
    )

    payload: dict[str, Any] = {
        "window": {"from": start.isoformat() + "Z", "to": now.isoformat() + "Z"},
        "requests": cur.requests,
        "previous_requests": prev.requests,
        "automated_pct": cur.automated_pct,
        "previous_automated_pct": prev.automated_pct,
        "blocked": cur.blocked,
        "limited": cur.limited,
        "top_families": [{"family": f, "requests": c} for f, c in top],
        "new_families": [f for f, _ in new_families],
        "recommendation": {
            "kind": reco.kind,
            "text": reco.text,
            "link": reco.link,
            "params": reco.params,
        },
    }
    return Digest(subject=mail.subject, body=mail.text, payload=payload, html=mail.html)


# --------------------------------------------------------------------------
# Delivery + per-week idempotency
# --------------------------------------------------------------------------

async def _digest_rule(session: AsyncSession, site_id: str) -> AlertRule:
    """The per-site system rule weekly_digest events hang off (get-or-create).

    The weekly job fires the digest, not evaluate_alerts (it only evaluates
    EVALUATED_ALERT_KINDS); ``enabled = False`` pauses the digest for the site.
    """
    rule = await session.scalar(
        select(AlertRule).where(AlertRule.site_id == site_id, AlertRule.kind == DIGEST_KIND)
    )
    if rule is None:
        rule = AlertRule(
            site_id=site_id, kind=DIGEST_KIND, threshold=None, destinations=[], enabled=True
        )
        session.add(rule)
        await session.flush()
    return rule


async def _already_sent(session: AsyncSession, site_id: str, week: str) -> bool:
    events = (
        await session.scalars(
            select(AlertEvent).where(
                AlertEvent.site_id == site_id, AlertEvent.kind == DIGEST_KIND
            )
        )
    ).all()
    return any((event.payload or {}).get("week") == week for event in events)


async def send_weekly_digests(
    session: AsyncSession,
    ch: ClickHouse,
    emailer: EmailSender,
    settings: Settings,
    now: datetime | None = None,
    region: str | None = None,
    notifier: Notifier | None = None,
) -> list[AlertEvent]:
    """Compose + deliver the digest for every active site not yet covered this week.

    Returns the alert events recorded (one per site per ISO calendar week — the
    idempotency marker later runs check). The caller commits.
    """
    now = (now or utcnow()).replace(microsecond=0)
    week = week_key(now)
    fired: list[AlertEvent] = []

    active = select(Site).where(Site.status == "active", *in_region(region))
    sites = (await session.scalars(active)).all()
    for site in sites:
        if (await system_rule_state(session, site.id, DIGEST_KIND))[0]:
            continue
        if await _already_sent(session, site.id, week):
            continue
        existing = await session.scalar(
            select(AlertRule).where(AlertRule.site_id == site.id, AlertRule.kind == DIGEST_KIND)
        )
        targets = await system_targets(session, site, existing)
        locale = targets[0]["locale"] if targets else "en"
        try:
            digest = await compose_digest(ch, site, settings, now, locale=locale)
        except Exception:  # ClickHouse down/erroring → skip; never fabricate numbers
            log.warning(
                "weekly digest for %s skipped: ClickHouse pull failed", site.id, exc_info=True
            )
            continue
        if digest.payload["requests"] == 0 and digest.payload["previous_requests"] == 0:
            log.info("weekly digest for %s skipped: no events in either week", site.id)
            continue
        if not targets:
            log.warning("weekly digest: nowhere to deliver for site %s; skipping", site.id)
            continue
        rule = await _digest_rule(session, site.id)
        rendered: dict[str, Digest] = {locale: digest}

        async def email(lang: str, site=site, rendered=rendered) -> RenderedEmail:
            if lang not in rendered:
                rendered[lang] = await compose_digest(ch, site, settings, now, locale=lang)
            d = rendered[lang]
            return RenderedEmail(DIGEST_KIND, d.subject, d.body, d.html, lang)

        notice = AlertNotice(
            kind=DIGEST_KIND,
            site_id=site.id,
            site_name=site.name,
            message=digest_summary(digest.payload, "en"),
            payload={
                "requests": digest.payload["requests"],
                "automated_pct": digest.payload["automated_pct"],
                "blocked": digest.payload["blocked"],
            },
            fired_at=now,
            summary=lambda lang, payload=digest.payload: digest_summary(payload, lang),
            email=email,
            data={**digest.payload, "week": week},
            link=settings.dashboard_url.rstrip("/") + "/",
        )
        delivered = await deliver_system_alert(
            session, site, targets, notice, emailer=emailer, notifier=notifier, settings=settings
        )
        event = AlertEvent(
            rule_id=rule.id,
            site_id=site.id,
            kind=DIGEST_KIND,
            message=(
                f"Weekly digest for {site.name} ({week}): "
                f"{digest.payload['requests']} requests, "
                f"{digest.payload['automated_pct']}% automated; delivered"
            ),
            payload={**digest.payload, "week": week, "delivered": delivered},
        )
        session.add(event)
        fired.append(event)

    await session.flush()
    return fired
