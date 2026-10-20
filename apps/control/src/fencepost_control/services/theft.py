"""Content-theft radar: fresh pages scraped within minutes, and most-scraped pages.

What we can honestly say from the events table:

- "Fresh content" = a route whose FIRST event in the events table (any
  visitor) is within the last 48 hours. That is "the first time Fencepost saw
  the site serve it", which approximates — but is not — "published". Caveats:
  a page that existed before the site installed Fencepost looks fresh on its
  first visit after install; the events table keeps 30 days, so an old page
  untouched for 30 days looks fresh again; events may be sampled, so the
  first sampled event can lag the true first request; and routes are stored
  normalized, so a templated route (``/blog/*``) is only fresh once.
- "Scraped fast" = AUTOMATED clients fetched it within 15 minutes of that
  first event, by EITHER ≥ 3 distinct automated families OR ≥ 2 distinct
  ip_prefixes (/24 or /48) of unverified automation. Automated = not human
  and not a verified search engine (classification.classify_event with the
  bot-catalog purpose). Unverified automation = classes
  ``unverified_automation`` and ``unknown`` (no family, high automation
  score). The family label for no-family automation is ``unknown``, so several
  unidentified clients count as ONE family — the prefix branch catches them.

Alerting: kind ``content_theft``, one alert_events row per route on the
per-site system rule (disabling it pauses the scan for that site),
deduplicated per (site, route) FOREVER (a route is only fresh once), one
owner email per site per run through the alert emailer (console-only unless
both FENCEPOST_RESEND_API_KEY and FENCEPOST_ALERT_FROM
are set). No ClickHouse → skipped; a ClickHouse error skips the site.

:func:`most_scraped` is the 7-day "most-scraped pages" ranking (pure data, no
endpoint here).
"""

import logging
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings, get_settings
from fencepost_control.db import utcnow
from fencepost_control.emails import RenderedEmail, fmt, render_email
from fencepost_control.models import AlertEvent, Site
from fencepost_control.services.alert_config import system_rule_state, system_targets
from fencepost_control.services.alerts import (
    AlertNotice,
    Notifier,
    bundle_summary,
    deliver_system_alert,
)
from fencepost_control.services.anomaly import (
    _system_rule,
    build_catalog,
    family_label,
    load_catalog,
)
from fencepost_control.services.classification import HUMAN_SCORE_MAX, classify_event
from fencepost_control.services.clickhouse import (
    ClickHouse,
    format_ch_datetime,
    parse_ch_datetime,
    weighted,
)
from fencepost_control.services.dashboard_stats import Catalog, _purpose
from fencepost_control.services.emailer import EmailSender
from fencepost_control.services.regions import in_region

log = logging.getLogger("fencepost.theft")

THEFT_KIND = "content_theft"
#: A route is "fresh" when its first event is at most this old.
FRESH_WINDOW = timedelta(hours=48)
#: "Fast" = within this long of the route's first event.
FAST_WINDOW = timedelta(minutes=15)
#: Branch 1: this many distinct automated families.
MIN_FAMILIES = 3
#: Branch 2: this many distinct ip_prefixes of unverified automation.
MIN_PREFIXES = 2

#: Classes that are not "automation" for the radar.
_NOT_AUTOMATED = ("human", "verified_search")
#: Classes counted for the ip_prefix branch.
_UNVERIFIED = ("unverified_automation", "unknown")


def _client_class(row: dict, catalog: Catalog) -> str:
    family = str(row.get("family") or "")
    score = 0 if row.get("low_score") else HUMAN_SCORE_MAX
    return classify_event(family, bool(row.get("verified")), score, _purpose(catalog, family))


def _family_key(row: dict) -> str:
    fam = str(row.get("family") or "").strip()
    return fam if fam else "unknown"


@lru_cache(maxsize=1)
def _seed_catalog() -> Catalog:
    """Fallback catalog from packages/bots/bots.json when the caller passes none."""
    from fencepost_control.seed import bot_catalog

    return build_catalog(list(bot_catalog()))


# --------------------------------------------------------------------------
# Fast-scrape detection
# --------------------------------------------------------------------------

@dataclass
class TheftFinding:
    route: str
    first_seen: datetime
    families: dict[str, datetime] = field(default_factory=dict)  # family → first hit
    prefixes: dict[str, datetime] = field(default_factory=dict)  # unverified prefix → first hit
    automated_requests: int = 0
    last_client_at: datetime | None = None
    reason: str = ""  # families / prefixes

    @property
    def minutes(self) -> int:
        """Minutes from first appearance until the last counted client/network arrived (≥ 1)."""
        if self.last_client_at is None:
            return 0
        secs = (self.last_client_at - self.first_seen).total_seconds()
        return max(1, math.ceil(secs / 60))

    def summary(self, catalog: Catalog, locale: str = "en") -> str:
        names = [family_label(catalog, f) for f, _ in sorted(
            self.families.items(), key=lambda kv: (kv[1], kv[0])
        )]
        clients = len(self.families)
        if locale == "de":
            within = f"innerhalb von {self.minutes} Minute{'n' if self.minutes != 1 else ''}"
            if self.reason == "prefixes" and clients < MIN_FAMILIES:
                who = f"nicht verifizierter Automatisierung aus {len(self.prefixes)} Netzen"
            else:
                who = f"{clients} automatisierten Client{'s' if clients != 1 else ''}"
            return (
                f"{self.route} wurde {within} nach dem ersten Auftauchen von {who} abgerufen "
                f"({', '.join(names)})."
            )
        within = f"within {self.minutes} minute{'s' if self.minutes != 1 else ''}"
        if self.reason == "prefixes" and clients < MIN_FAMILIES:
            who = f"unverified automation from {len(self.prefixes)} networks"
        else:
            who = f"{clients} automated client{'s' if clients != 1 else ''}"
        return (
            f"{self.route} was fetched by {who} {within} of first appearing "
            f"({', '.join(names)})."
        )

    def payload(self, catalog: Catalog) -> dict[str, Any]:
        return {
            "route": self.route,
            "first_seen": self.first_seen.isoformat() + "Z",
            "families": sorted(self.families),
            "family_names": [family_label(catalog, f) for f in sorted(self.families)],
            "unverified_prefixes": len(self.prefixes),
            "automated_requests": self.automated_requests,
            "minutes": self.minutes,
            "reason": self.reason,
        }


def find_fast_scrapes(rows: list[dict], catalog: Catalog | None = None) -> list[TheftFinding]:
    """Fresh routes that were fast-scraped (pure; rows from :func:`fresh_route_hits`).

    Each row is one (route, first_seen, family, verified, low_score, ip_prefix)
    group of events inside [first_seen, first_seen + 15 min] with its count and
    earliest timestamp (``first_hit``).
    """
    catalog = catalog if catalog is not None else _seed_catalog()
    by_route: dict[str, TheftFinding] = {}
    for row in rows:
        route = str(row["route"])
        first_seen = parse_ch_datetime(str(row["first_seen"]))
        hit = parse_ch_datetime(str(row.get("first_hit") or row["first_seen"]))
        finding = by_route.setdefault(route, TheftFinding(route=route, first_seen=first_seen))
        if hit - first_seen > FAST_WINDOW:  # defensive: the SQL already bounds this
            continue
        cls = _client_class(row, catalog)
        if cls in _NOT_AUTOMATED:
            continue
        fam = _family_key(row)
        if fam not in finding.families or hit < finding.families[fam]:
            finding.families[fam] = hit
        finding.automated_requests += int(row.get("c") or 0)
        prefix = str(row.get("ip_prefix") or "")
        if cls in _UNVERIFIED and prefix and (
            prefix not in finding.prefixes or hit < finding.prefixes[prefix]
        ):
            finding.prefixes[prefix] = hit

    out: list[TheftFinding] = []
    for finding in by_route.values():
        if len(finding.families) >= MIN_FAMILIES:
            finding.reason = "families"
            finding.last_client_at = max(finding.families.values())
        elif len(finding.prefixes) >= MIN_PREFIXES:
            finding.reason = "prefixes"
            finding.last_client_at = max(finding.prefixes.values())
        else:
            continue
        out.append(finding)
    return sorted(out, key=lambda f: (f.first_seen, f.route))


async def fresh_route_hits(ch: ClickHouse, site_id: str, now: datetime) -> list[dict]:
    """Event groups inside the first 15 minutes of every route first seen in the last 48 h."""
    fast_s = int(FAST_WINDOW.total_seconds())
    return await ch.rows(
        "SELECT e.route AS route, f.first_seen AS first_seen, e.family AS family, "
        f"e.verified AS verified, e.score < {HUMAN_SCORE_MAX} AS low_score, "
        # c (-> "automated requests") is sample-weighted (the weight column is
        # unambiguous: only `e` has it). The fast-scrape rule itself counts
        # distinct families / ip_prefixes, which stay unweighted.
        f"e.ip_prefix AS ip_prefix, {weighted()} AS c, min(e.ts) AS first_hit "
        "FROM events AS e INNER JOIN ("
        "SELECT route, min(ts) AS first_seen FROM events "
        "WHERE site_id = {site:String} GROUP BY route "
        "HAVING first_seen >= {from:DateTime} AND first_seen < {to:DateTime}"
        ") AS f ON e.route = f.route "
        "WHERE e.site_id = {site:String} AND e.ts >= f.first_seen "
        f"AND e.ts <= f.first_seen + INTERVAL {fast_s} SECOND "
        "GROUP BY route, first_seen, family, verified, low_score, ip_prefix FORMAT JSON",
        {
            "site": site_id,
            "from": format_ch_datetime(now - FRESH_WINDOW),
            "to": format_ch_datetime(now),
        },
    )


# --------------------------------------------------------------------------
# Most-scraped pages
# --------------------------------------------------------------------------

async def most_scraped(
    ch: ClickHouse,
    site_id: str,
    days: int = 7,
    limit: int = 20,
    *,
    catalog: Catalog | None = None,
    now: datetime | None = None,
) -> list[dict]:
    """Routes ranked by automated requests over the last ``days`` days.

    Request counts are sample-weighted (real requests, not event rows);
    ``families`` is a distinct count and is not.

    Rows: ``{route, automatedRequests, families, topFamily, automatedShare}``
    — ``families`` is the number of distinct automated families, ``topFamily``
    the family id with the most automated requests, ``automatedShare`` the
    automated fraction (0–1, 4 decimals) of ALL the route's requests. Routes
    with no automated traffic are left out. Sorted by automatedRequests desc,
    then route. ``catalog`` (as the dashboard API builds it) decides which
    verified families are search engines; omitted → the bundled bots.json.
    """
    catalog = catalog if catalog is not None else _seed_catalog()
    now = (now or utcnow()).replace(microsecond=0)
    rows = await ch.rows(
        f"SELECT route, family, verified, score < {HUMAN_SCORE_MAX} AS low_score, "
        f"{weighted()} AS c FROM events "
        "WHERE site_id = {site:String} AND ts >= {from:DateTime} AND ts < {to:DateTime} "
        "GROUP BY route, family, verified, low_score FORMAT JSON",
        {
            "site": site_id,
            "from": format_ch_datetime(now - timedelta(days=days)),
            "to": format_ch_datetime(now),
        },
    )
    totals: dict[str, int] = defaultdict(int)
    automated: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in rows:
        route = str(row["route"])
        count = int(row["c"])
        totals[route] += count
        if _client_class(row, catalog) not in _NOT_AUTOMATED:
            automated[route][_family_key(row)] += count

    out = []
    for route, fams in automated.items():
        auto = sum(fams.values())
        if auto <= 0:
            continue
        top = max(fams.items(), key=lambda kv: (kv[1], kv[0]))[0]
        out.append(
            {
                "route": route,
                "automatedRequests": auto,
                "families": len(fams),
                "topFamily": top,
                "automatedShare": round(auto / totals[route], 4) if totals[route] else 0.0,
            }
        )
    out.sort(key=lambda r: (-r["automatedRequests"], r["route"]))
    return out[: max(0, limit)]


# --------------------------------------------------------------------------
# Email + firing
# --------------------------------------------------------------------------

def compose_email(
    site: Site,
    findings: list[TheftFinding],
    catalog: Catalog,
    dashboard_url: str,
    settings: Settings | None = None,
    locale: str = "en",
) -> RenderedEmail:
    base = dashboard_url.rstrip("/")
    items = [
        {
            "route": f.route,
            "summary": f.summary(catalog, locale),
            "first_seen": f"{fmt.moment(f.first_seen, locale)} UTC",
            "automated_requests": f.automated_requests,
            "link": f"{base}/traffic?route={quote(f.route, safe='')}",
        }
        for f in findings
    ]
    return render_email(
        "content_theft",
        settings or get_settings(),
        locale,
        site_name=site.name,
        items=items,
        fast_minutes=int(FAST_WINDOW.total_seconds() // 60),
        min_families=MIN_FAMILIES,
        min_prefixes=MIN_PREFIXES,
        policies_url=f"{base}/policies",
        dashboard_url=base,
        preheader=items[0]["summary"] if items else "",
    )


async def _alerted_routes(session: AsyncSession, site_id: str) -> set[str]:
    events = (
        await session.scalars(
            select(AlertEvent).where(AlertEvent.site_id == site_id, AlertEvent.kind == THEFT_KIND)
        )
    ).all()
    return {str((e.payload or {}).get("route")) for e in events}


async def scan_content_theft(
    session: AsyncSession,
    ch: ClickHouse | None,
    emailer: EmailSender,
    settings: Settings,
    now: datetime | None = None,
    region: str | None = None,
    notifier: Notifier | None = None,
) -> list[AlertEvent]:
    """Find fast-scraped fresh routes on every active site and deliver alerts. Caller commits."""
    if ch is None:
        return []
    now = (now or utcnow()).replace(microsecond=0)
    catalog = await load_catalog(session)
    fired: list[AlertEvent] = []

    active = select(Site).where(Site.status == "active", *in_region(region))
    sites = (await session.scalars(active)).all()
    for site in sites:
        if (await system_rule_state(session, site.id, THEFT_KIND))[0]:
            continue
        try:
            findings = find_fast_scrapes(await fresh_route_hits(ch, site.id, now), catalog)
        except Exception:
            log.warning("content-theft scan failed for %s", site.id, exc_info=True)
            continue
        if not findings:
            continue
        seen = await _alerted_routes(session, site.id)
        findings = [f for f in findings if f.route not in seen]
        if not findings:
            continue
        rule = await _system_rule(session, site.id, THEFT_KIND)
        targets = await system_targets(session, site, rule)
        if not targets:
            log.warning("content-theft: nowhere to deliver for site %s; skipping", site.id)
            continue

        async def email(locale: str, findings=findings, site=site):
            return compose_email(
                site, findings, catalog, settings.dashboard_url, settings, locale
            )

        base = settings.dashboard_url.rstrip("/")
        notice = AlertNotice(
            kind=THEFT_KIND,
            site_id=site.id,
            site_name=site.name,
            message=bundle_summary([f.summary(catalog) for f in findings]),
            payload={"findings": len(findings)},
            fired_at=now,
            summary=lambda locale, findings=findings: bundle_summary(
                [f.summary(catalog, locale) for f in findings]
            ),
            email=email,
            data={"items": [f.payload(catalog) for f in findings]},
            link=(
                f"{base}/traffic?route={quote(findings[0].route, safe='')}"
                if len(findings) == 1
                else f"{base}/traffic"
            ),
        )
        delivered = await deliver_system_alert(
            session, site, targets, notice, emailer=emailer, notifier=notifier, settings=settings
        )
        for f in findings:
            event = AlertEvent(
                rule_id=rule.id,
                site_id=site.id,
                kind=THEFT_KIND,
                message=f.summary(catalog),
                payload={**f.payload(catalog), "delivered": delivered},
                fired_at=now,
            )
            session.add(event)
            fired.append(event)

    await session.flush()
    return fired
