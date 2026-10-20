"""Anomaly detection: per-route / per-family auto-baselines, hourly.

Each hourly run looks at the last COMPLETE hour ``[H, H+1h)`` of a site's
events and compares it with a robust baseline built from the 14 days before
``H``. Three dimensions are baselined independently:

- ``route``       hourly request count per route (as stored — the SDK already
                  normalizes routes, e.g. ``/docs/*``);
- ``family``      hourly request count per bot family (empty family = no family
                  recognised, skipped; ``unknown`` is kept);
- ``block_rate``  hourly share of a route's requests with verdict ``block``.

Baseline (per site × dimension × key):

- samples are the key's hourly values from its first hour in the 14-day window
  up to ``H`` (count series are zero-filled from that first hour on, so quiet
  hours count as 0; block-rate samples only exist for hours with traffic);
- preferred: the samples at the SAME hour-of-day as ``H`` (up to 14 of them);
  when fewer than 7 exist (new sites / new keys) it falls back to all hours;
- the statistic is the median and the MAD (median absolute deviation) — both
  robust to the spikes we are trying to find;
- keys with fewer than 50 requests in the 14 days are noise and get no baseline.

Units: every count here is REAL requests — ``sum(sample_rate)``, not event
rows (plain allows are sampled 1-in-10; services.clickhouse.weighted). All
thresholds (MIN_DELTA 30, the 50-request noise floor, the 200-request heavy
key, the 100/h drop floor) are meant in those units.

Flagging (all thresholds below):

- robust z = (x − median) / (1.4826·MAD + ε), ε = 1 for counts, 0.01 for rates;
- count spike: z ≥ Z (default 4) AND x − median ≥ max(MIN_DELTA (default 30),
  50% of median). Both must hold: 3 → 9 is a z of infinity but no alert;
- count drop: only for ROUTES with median ≥ 100/h (a drop can mean the SDK
  broke), z ≤ −Z AND median − x ≥ max(MIN_DELTA, 50% of median);
- block-rate spike: z ≥ Z AND the hour has ≥ MIN_DELTA requests AND the rate
  rose ≥ max(10 percentage points, 50% of the median rate). Drops are not
  reported for block rate;
- new heavy key: a family or route with no baseline (absent, or under the
  50-event noise floor) that served more than 200 requests in the hour. Only
  checked once the site has ≥ 24 h of history, so a fresh install does not
  flag every route it has.

Thresholds are module defaults with env overrides read at call time
(``FENCEPOST_ANOMALY_Z``, ``FENCEPOST_ANOMALY_MIN_DELTA``) — no Settings field.

Firing: one ``alert_events`` row (kind ``anomaly``) per anomaly on the
per-site system rule (disabling it pauses the scan for that site),
deduplicated per (site, dimension, key, direction) for 6 hours, and ONE owner
email per site per run bundling all of them, sent through the alert emailer
(console-only unless both FENCEPOST_RESEND_API_KEY and FENCEPOST_ALERT_FROM
are set). No ClickHouse → nothing to scan; a ClickHouse
error skips that site with a log line.
"""

import logging
import math
import os
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import Settings, get_settings
from fencepost_control.db import utcnow
from fencepost_control.emails import RenderedEmail, fmt, render_email
from fencepost_control.models import AlertEvent, AlertRule, BotFamily, Site
from fencepost_control.services.alert_config import system_rule_state, system_targets
from fencepost_control.services.alerts import (
    AlertNotice,
    Notifier,
    bundle_summary,
    deliver_system_alert,
)
from fencepost_control.services.clickhouse import (
    ClickHouse,
    format_ch_datetime,
    parse_ch_datetime,
    weighted,
    weighted_if,
)
from fencepost_control.services.dashboard_stats import Catalog, CatalogFamily, _lookup
from fencepost_control.services.emailer import EmailSender
from fencepost_control.services.regions import in_region

log = logging.getLogger("fencepost.anomaly")

ANOMALY_KIND = "anomaly"

BASELINE_DAYS = 14
#: Same-hour-of-day samples needed before the all-hours fallback is dropped.
MIN_HOD_SAMPLES = 7
#: Keys with fewer (real, sample-weighted) requests than this over the
#: baseline window are noise. The name predates weighting.
MIN_BASELINE_EVENTS = 50
#: Default robust-z threshold (env FENCEPOST_ANOMALY_Z).
DEFAULT_Z = 4.0
#: Default minimum absolute delta, requests/hour (env FENCEPOST_ANOMALY_MIN_DELTA).
DEFAULT_MIN_DELTA = 30.0
#: The delta must also be at least this fraction of the median.
MIN_DELTA_FRACTION = 0.5
#: Drops are only reported for routes at least this busy (median requests/hour).
DROP_MIN_MEDIAN = 100.0
#: A key with no baseline is flagged above this many requests in the hour.
NEW_KEY_MIN = 200
#: New-heavy-key detection needs this much site history.
NEW_KEY_MIN_HISTORY = timedelta(hours=24)
#: Block-rate spikes must rise at least this many points (0.10 = 10 pp).
BLOCK_RATE_MIN_DELTA = 0.10
#: MAD scale factor (normal consistency) and the ε guards against MAD = 0.
MAD_SCALE = 1.4826
EPS_COUNT = 1.0
EPS_RATE = 0.01
#: The same (site, dimension, key, direction) is not re-alerted within this.
DEDUPE_WINDOW = timedelta(hours=6)

DIMENSIONS = ("route", "family", "block_rate")


def z_threshold() -> float:
    return _env_float("FENCEPOST_ANOMALY_Z", DEFAULT_Z)


def min_delta() -> float:
    return _env_float("FENCEPOST_ANOMALY_MIN_DELTA", DEFAULT_MIN_DELTA)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        log.warning("%s=%r is not a number; using %s", name, raw, default)
        return default


# --------------------------------------------------------------------------
# Catalog (display names, purposes) — same aliasing as the dashboard API
# --------------------------------------------------------------------------

def build_catalog(families: list[Any]) -> Catalog:
    """Catalog keyed by slug plus ``operator:slug`` / ``operator:name`` aliases.

    ``families`` are BotFamily rows or dicts with the same fields.
    """
    catalog: Catalog = {}
    for fam in families:
        get = fam.get if isinstance(fam, dict) else lambda k, f=fam: getattr(f, k, None)
        slug = str(get("id"))
        name = (get("ua_tokens") or [slug])[0]
        entry = CatalogFamily(
            slug=slug, name=name, operator=get("operator") or "",
            purpose=get("purpose") or "", doc_url=get("doc_url"),
        )
        catalog[slug.lower()] = entry
        op = (entry.operator or "").strip().lower()
        if op:
            catalog.setdefault(f"{op}:{slug.lower()}", entry)
            catalog.setdefault(f"{op}:{name.lower()}", entry)
    return catalog


async def load_catalog(session: AsyncSession) -> Catalog:
    return build_catalog(list((await session.scalars(select(BotFamily))).all()))


def family_label(catalog: Catalog, family: str) -> str:
    """Human name for a family id ("openai:gptbot" → "GPTBot"); impostors stay raw."""
    fam = (family or "").strip()
    low = fam.lower()
    if not low or low == "unknown":
        return "unknown"
    if low.startswith("spoofed:"):
        return fam
    if low.startswith("raw:"):
        return fam[4:]
    entry = _lookup(catalog, fam)
    return entry.name if entry else fam


# --------------------------------------------------------------------------
# Baseline math (pure)
# --------------------------------------------------------------------------

def median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[mid])
    return (ordered[mid - 1] + ordered[mid]) / 2


def mad(values: list[float], center: float | None = None) -> float:
    """Median absolute deviation around ``center`` (default: the median)."""
    if not values:
        return 0.0
    center = median(values) if center is None else center
    return median([abs(v - center) for v in values])


def robust_z(x: float, med: float, mad_value: float, eps: float = EPS_COUNT) -> float:
    return (x - med) / (MAD_SCALE * mad_value + eps)


@dataclass(frozen=True)
class Baseline:
    median: float
    mad: float
    samples: int
    method: str  # "hour_of_day" | "all_hours"


def hourly_samples(
    series: dict[datetime, float], target_hour: datetime, zero_fill: bool = True
) -> list[tuple[datetime, float]]:
    """(hour, value) samples before ``target_hour``, zero-filled from the first seen hour."""
    hours = sorted(h for h in series if h < target_hour)
    if not hours:
        return []
    if not zero_fill:
        return [(h, float(series[h])) for h in hours]
    out: list[tuple[datetime, float]] = []
    h = hours[0]
    while h < target_hour:
        out.append((h, float(series.get(h, 0))))
        h += timedelta(hours=1)
    return out


def compute_baseline(
    series: dict[datetime, float], target_hour: datetime, zero_fill: bool = True
) -> Baseline | None:
    """Median/MAD of the same hour-of-day, or of all hours when < 7 such samples."""
    samples = hourly_samples(series, target_hour, zero_fill)
    if not samples:
        return None
    same = [v for h, v in samples if h.hour == target_hour.hour]
    if len(same) >= MIN_HOD_SAMPLES:
        values, method = same, "hour_of_day"
    else:
        values, method = [v for _, v in samples], "all_hours"
    med = median(values)
    return Baseline(median=med, mad=mad(values, med), samples=len(values), method=method)


# --------------------------------------------------------------------------
# Anomalies (pure)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Anomaly:
    dimension: str  # route / family / block_rate
    key: str
    observed: float
    expected: float  # baseline median (0 for new keys)
    z: float | None  # None for new heavy keys
    direction: str  # spike / drop / new
    summary: str
    baseline_method: str | None = None
    samples: int = 0
    context: str | None = None  # top route (family anomalies) / top family (routes)
    label: str | None = None  # display name of a family key
    requests: int | None = None  # block-rate anomalies: requests in the hour

    def summary_in(self, locale: str) -> str:
        """:attr:`summary` (stored English) in another language."""
        if locale != "de":
            return self.summary
        return summarize(
            self.dimension, self.key, self.direction, self.observed, self.expected,
            self.label, self.context, self.requests, locale=locale,
        )

    @property
    def dedupe_key(self) -> tuple[str, str, str]:
        return (self.dimension, self.key, self.direction)

    def link(self, dashboard_url: str) -> str:
        param = "family" if self.dimension == "family" else "route"
        return f"{dashboard_url.rstrip('/')}/traffic?{param}={quote(self.key, safe='')}"

    def payload(self) -> dict[str, Any]:
        return {
            "dimension": self.dimension,
            "key": self.key,
            "direction": self.direction,
            "observed": self.observed,
            "expected": self.expected,
            "z": None if self.z is None or math.isinf(self.z) else round(self.z, 2),
            "baseline_method": self.baseline_method,
            "samples": self.samples,
            "context": self.context,
            "label": self.label,
            "requests": self.requests,
            "summary": self.summary,
        }


def _n(value: float, locale: str = "en") -> str:
    return fmt.number(round(value), locale)


def _times(observed: float, expected: float, locale: str = "en") -> str:
    if expected <= 0:
        return "aus dem Nichts" if locale == "de" else "up from nothing"
    ratio = observed / expected
    n = str(int(ratio)) if ratio >= 10 else fmt.number(ratio, locale, 1)
    return f"{n}× normal"


def summarize(
    dimension: str,
    key: str,
    direction: str,
    observed: float,
    expected: float,
    label: str | None = None,
    context: str | None = None,
    requests: int | None = None,
    *,
    locale: str = "en",
) -> str:
    """The plain-language one-liner for an anomaly (English is the stored form)."""
    name = label or key
    if locale == "de":
        return _summarize_de(dimension, key, direction, observed, expected, name, context, requests)
    if dimension == "block_rate":
        return (
            f"Block rate on {key} {observed * 100:.0f}% vs a usual {expected * 100:.0f}%"
            + (f" ({requests:,} requests in the hour)" if requests is not None else "")
        )
    if direction == "new":
        noun = "family" if dimension == "family" else "route"
        text = (
            f"New heavy {noun} {name}: {_n(observed)} requests in the last hour "
            f"with no history in the previous {BASELINE_DAYS} days"
        )
        return text + (f" (mostly on {context})" if context and dimension == "family" else "")
    if direction == "drop":
        pct = 100 - (observed / expected * 100 if expected else 0)
        return (
            f"{name} traffic {_n(observed)}/h vs a usual {_n(expected)}/h "
            f"({pct:.0f}% below normal) — a sudden drop can mean the Fencepost SDK "
            "stopped reporting on this route"
        )
    text = (
        f"{name} traffic {_n(observed)}/h vs a usual {_n(expected)}/h "
        f"({_times(observed, expected)})"
    )
    if context:
        text += f" on {context}" if dimension == "family" else f", mostly {context}"
    return text


def _summarize_de(
    dimension: str,
    key: str,
    direction: str,
    observed: float,
    expected: float,
    name: str,
    context: str | None,
    requests: int | None,
) -> str:
    if dimension == "block_rate":
        return (
            f"Blockierrate auf {key} {fmt.percent(observed * 100, 'de', 0)} statt üblicherweise "
            f"{fmt.percent(expected * 100, 'de', 0)}"
            + (
                f" ({fmt.number(requests, 'de')} Anfragen in der Stunde)"
                if requests is not None
                else ""
            )
        )
    if direction == "new":
        noun = "Familie" if dimension == "family" else "Route"
        text = (
            f"Neue {noun} mit viel Traffic, {name}: {_n(observed, 'de')} Anfragen in der letzten "
            f"Stunde ohne Verlauf in den {BASELINE_DAYS} Tagen davor"
        )
        return text + (f" (meist auf {context})" if context and dimension == "family" else "")
    if direction == "drop":
        pct = 100 - (observed / expected * 100 if expected else 0)
        return (
            f"Traffic von {name} {_n(observed, 'de')}/h statt üblicherweise "
            f"{_n(expected, 'de')}/h ({fmt.percent(pct, 'de', 0)} unter normal) – ein plötzlicher "
            "Einbruch kann bedeuten, dass das Fencepost-SDK auf dieser Route nicht mehr meldet"
        )
    text = (
        f"Traffic von {name} {_n(observed, 'de')}/h statt üblicherweise {_n(expected, 'de')}/h "
        f"({_times(observed, expected, 'de')})"
    )
    if context:
        text += f" auf {context}" if dimension == "family" else f", meist {context}"
    return text


def evaluate_count(
    dimension: str,
    key: str,
    observed: float,
    baseline: Baseline,
    z_thr: float,
    delta_min: float,
    label: str | None = None,
    context: str | None = None,
) -> Anomaly | None:
    """Spike (any dimension) or drop (routes with median ≥ 100/h) — both conditions."""
    med = baseline.median
    delta = observed - med
    needed = max(delta_min, MIN_DELTA_FRACTION * med)
    z = robust_z(observed, med, baseline.mad, EPS_COUNT)
    direction: str | None = None
    if z >= z_thr and delta >= needed:
        direction = "spike"
    elif (
        dimension == "route"
        and med >= DROP_MIN_MEDIAN
        and z <= -z_thr
        and -delta >= needed
    ):
        direction = "drop"
    if direction is None:
        return None
    return Anomaly(
        dimension=dimension, key=key, observed=observed, expected=med, z=z,
        direction=direction,
        summary=summarize(dimension, key, direction, observed, med, label, context),
        baseline_method=baseline.method, samples=baseline.samples, context=context,
        label=label,
    )


def evaluate_block_rate(
    route: str, blocked: int, requests: int, baseline: Baseline, z_thr: float, delta_min: float
) -> Anomaly | None:
    if requests < delta_min or requests <= 0:
        return None
    rate = blocked / requests
    med = baseline.median
    needed = max(BLOCK_RATE_MIN_DELTA, MIN_DELTA_FRACTION * med)
    z = robust_z(rate, med, baseline.mad, EPS_RATE)
    if z < z_thr or rate - med < needed:
        return None
    return Anomaly(
        dimension="block_rate", key=route, observed=round(rate, 4), expected=round(med, 4),
        z=z, direction="spike",
        summary=summarize("block_rate", route, "spike", rate, med, requests=requests),
        baseline_method=baseline.method, samples=baseline.samples, requests=requests,
    )


@dataclass
class HourlyData:
    """ClickHouse pulls for one site, already parsed."""

    route_counts: dict[str, dict[datetime, float]]
    route_blocked: dict[str, dict[datetime, float]]
    family_counts: dict[str, dict[datetime, float]]
    #: (family, route) → (requests, blocked) in the observed hour.
    observed: dict[tuple[str, str], tuple[int, int]]


def find_anomalies(
    data: HourlyData,
    hour_start: datetime,
    catalog: Catalog | None = None,
    z_thr: float | None = None,
    delta_min: float | None = None,
) -> list[Anomaly]:
    """Every anomaly of the hour starting ``hour_start`` (pure; no I/O)."""
    catalog = catalog or {}
    z_thr = z_threshold() if z_thr is None else z_thr
    delta_min = min_delta() if delta_min is None else delta_min

    obs_route: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    obs_family: dict[str, int] = defaultdict(int)
    route_fams: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    fam_routes: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for (family, route), (count, blocked) in data.observed.items():
        obs_route[route][0] += count
        obs_route[route][1] += blocked
        if family:
            obs_family[family] += count
            route_fams[route][family] += count
            fam_routes[family][route] += count

    def top(counts: dict[str, int]) -> str | None:
        return max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0] if counts else None

    earliest = [h for s in data.route_counts.values() for h in s if h < hour_start]
    has_history = bool(earliest) and min(earliest) <= hour_start - NEW_KEY_MIN_HISTORY

    found: list[Anomaly] = []

    # Routes: counts (spike/drop), block rate, new heavy route.
    for route in sorted(set(data.route_counts) | set(obs_route)):
        series = data.route_counts.get(route, {})
        total = sum(v for h, v in series.items() if h < hour_start)
        observed, blocked = obs_route.get(route, [0, 0])
        if total < MIN_BASELINE_EVENTS:
            if has_history and observed > NEW_KEY_MIN:
                found.append(_new_key("route", route, observed, route, None))
            continue
        base = compute_baseline(series, hour_start)
        if base is not None:
            fam = top(route_fams.get(route, {}))
            hit = evaluate_count(
                "route", route, observed, base, z_thr, delta_min,
                context=family_label(catalog, fam) if fam else None,
            )
            if hit:
                found.append(hit)
        rate_series = {
            h: data.route_blocked.get(route, {}).get(h, 0) / c
            for h, c in series.items()
            if c > 0 and h < hour_start
        }
        rate_base = compute_baseline(rate_series, hour_start, zero_fill=False)
        if rate_base is not None:
            hit = evaluate_block_rate(route, blocked, observed, rate_base, z_thr, delta_min)
            if hit:
                found.append(hit)

    # Families: spikes and new heavy families (drops are not reported).
    for family in sorted(set(data.family_counts) | set(obs_family)):
        series = data.family_counts.get(family, {})
        total = sum(v for h, v in series.items() if h < hour_start)
        observed = obs_family.get(family, 0)
        label = family_label(catalog, family)
        context = top(fam_routes.get(family, {}))
        if total < MIN_BASELINE_EVENTS:
            if has_history and observed > NEW_KEY_MIN:
                found.append(_new_key("family", family, observed, label, context))
            continue
        base = compute_baseline(series, hour_start)
        if base is None:
            continue
        hit = evaluate_count(
            "family", family, observed, base, z_thr, delta_min, label=label, context=context
        )
        if hit:
            found.append(hit)
    return found


def _new_key(dimension: str, key: str, observed: float, label: str, context: str | None) -> Anomaly:
    return Anomaly(
        dimension=dimension, key=key, observed=observed, expected=0.0, z=None,
        direction="new",
        summary=summarize(dimension, key, "new", observed, 0.0, label, context),
        context=context,
        label=label,
    )


# --------------------------------------------------------------------------
# ClickHouse pulls
# --------------------------------------------------------------------------

_WHERE = "site_id = {site:String} AND ts >= {from:DateTime} AND ts < {to:DateTime}"
#: Real (sample-weighted) blocked requests.
_BLOCKED = weighted_if("verdict = 'block'")


def _params(site_id: str, start: datetime, end: datetime) -> dict[str, str]:
    return {"site": site_id, "from": format_ch_datetime(start), "to": format_ch_datetime(end)}


async def fetch_hourly_data(ch: ClickHouse, site_id: str, hour_start: datetime) -> HourlyData:
    base = _params(site_id, hour_start - timedelta(days=BASELINE_DAYS), hour_start)
    route_rows = await ch.rows(
        f"SELECT toStartOfHour(ts) AS hour, route, {weighted()} AS c, "
        f"{_BLOCKED} AS blocked FROM events WHERE {_WHERE} "
        "GROUP BY hour, route FORMAT JSON",
        base,
    )
    family_rows = await ch.rows(
        f"SELECT toStartOfHour(ts) AS hour, family, {weighted()} AS c "
        f"FROM events WHERE {_WHERE} AND family != '' "
        "GROUP BY hour, family FORMAT JSON",
        base,
    )
    observed_rows = await ch.rows(
        f"SELECT family, route, {weighted()} AS c, {_BLOCKED} AS blocked "
        f"FROM events WHERE {_WHERE} GROUP BY family, route FORMAT JSON",
        _params(site_id, hour_start, hour_start + timedelta(hours=1)),
    )
    data = HourlyData(
        route_counts=defaultdict(dict), route_blocked=defaultdict(dict),
        family_counts=defaultdict(dict), observed={},
    )
    for r in route_rows:
        hour = parse_ch_datetime(str(r["hour"]))
        route = str(r["route"])
        data.route_counts[route][hour] = float(r["c"])
        data.route_blocked[route][hour] = float(r.get("blocked") or 0)
    for r in family_rows:
        data.family_counts[str(r["family"])][parse_ch_datetime(str(r["hour"]))] = float(r["c"])
    for r in observed_rows:
        data.observed[(str(r.get("family") or ""), str(r["route"]))] = (
            int(r["c"]), int(r.get("blocked") or 0),
        )
    return data


# --------------------------------------------------------------------------
# Email + firing
# --------------------------------------------------------------------------

def _anomaly_detail(a: Anomaly, locale: str = "en") -> str:
    de = locale == "de"
    if a.direction == "new":
        if de:
            return (
                f"keine Basislinie: weniger als {MIN_BASELINE_EVENTS} Anfragen "
                f"in {BASELINE_DAYS} Tagen"
            )
        return f"no baseline: under {MIN_BASELINE_EVENTS} requests in {BASELINE_DAYS} days"
    z = "inf" if a.z is None or math.isinf(a.z) else fmt.number(a.z, locale, 1)
    if de:
        basis = "gleiche Tageszeit" if a.baseline_method == "hour_of_day" else "alle Stunden"
        return (
            f"Basislinie: {basis}, {a.samples} Werte über {BASELINE_DAYS} Tage; "
            f"robuster z-Wert {z}"
        )
    basis = "same hour of day" if a.baseline_method == "hour_of_day" else "all hours"
    return f"baseline: {basis}, {a.samples} samples over {BASELINE_DAYS} days; robust z {z}"


def compose_email(
    site: Site,
    anomalies: list[Anomaly],
    hour_start: datetime,
    dashboard_url: str,
    settings: Settings | None = None,
    locale: str = "en",
) -> RenderedEmail:
    """The owner email bundling every anomaly of one run."""
    hour_end = hour_start + timedelta(hours=1)
    items = [
        {
            "summary": a.summary_in(locale),
            "detail": _anomaly_detail(a, locale),
            "link": a.link(dashboard_url),
        }
        for a in anomalies
    ]
    return render_email(
        "anomaly",
        settings or get_settings(),
        locale,
        site_name=site.name,
        items=items,
        hour_start=fmt.moment(hour_start, locale),
        hour_end=fmt.clock(hour_end),
        z_threshold=f"{z_threshold():g}".replace(".", "," if locale == "de" else "."),
        min_delta=fmt.number(min_delta(), locale),
        dashboard_url=dashboard_url.rstrip("/"),
        preheader=items[0]["summary"] if items else "",
    )


async def _system_rule(session: AsyncSession, site_id: str, kind: str) -> AlertRule:
    """Get-or-create the per-site rule ``kind`` events hang off (disable = pause the scan)."""
    rule = await session.scalar(
        select(AlertRule).where(AlertRule.site_id == site_id, AlertRule.kind == kind)
    )
    if rule is None:
        rule = AlertRule(site_id=site_id, kind=kind, threshold=None, destinations=[], enabled=True)
        session.add(rule)
        await session.flush()
    return rule


async def _recent_keys(session: AsyncSession, site_id: str, since: datetime) -> set[tuple]:
    events = (
        await session.scalars(
            select(AlertEvent).where(
                AlertEvent.site_id == site_id,
                AlertEvent.kind == ANOMALY_KIND,
                AlertEvent.fired_at >= since,
            )
        )
    ).all()
    keys = set()
    for event in events:
        p = event.payload or {}
        keys.add((p.get("dimension"), p.get("key"), p.get("direction")))
    return keys


async def scan_anomalies(
    session: AsyncSession,
    ch: ClickHouse | None,
    emailer: EmailSender,
    settings: Settings,
    now: datetime | None = None,
    region: str | None = None,
    notifier: Notifier | None = None,
) -> list[AlertEvent]:
    """Detect, dedupe, deliver and record anomalies for every active site. Caller commits."""
    if ch is None:
        return []
    now = (now or utcnow()).replace(microsecond=0)
    hour_start = now.replace(minute=0, second=0) - timedelta(hours=1)
    catalog = await load_catalog(session)
    z_thr, delta_min = z_threshold(), min_delta()
    fired: list[AlertEvent] = []

    active = select(Site).where(Site.status == "active", *in_region(region))
    sites = (await session.scalars(active)).all()
    for site in sites:
        if (await system_rule_state(session, site.id, ANOMALY_KIND))[0]:
            continue
        try:
            data = await fetch_hourly_data(ch, site.id, hour_start)
            found = find_anomalies(data, hour_start, catalog, z_thr, delta_min)
        except Exception:
            log.warning("anomaly scan failed for %s", site.id, exc_info=True)
            continue
        recent = await _recent_keys(session, site.id, now - DEDUPE_WINDOW)
        fresh = [a for a in found if a.dedupe_key not in recent]
        if not fresh:
            continue
        rule = await _system_rule(session, site.id, ANOMALY_KIND)
        targets = await system_targets(session, site, rule)
        if not targets:
            log.warning("anomaly: nowhere to deliver for site %s; skipping", site.id)
            continue

        async def email(locale: str, fresh=fresh, site=site):
            return compose_email(site, fresh, hour_start, settings.dashboard_url, settings, locale)

        notice = AlertNotice(
            kind=ANOMALY_KIND,
            site_id=site.id,
            site_name=site.name,
            message=bundle_summary([a.summary for a in fresh]),
            payload={"findings": len(fresh)},
            fired_at=now,
            summary=lambda locale, fresh=fresh: bundle_summary(
                [a.summary_in(locale) for a in fresh]
            ),
            email=email,
            data={
                "hour": hour_start.isoformat() + "Z",
                "items": [{**a.payload(), "link": a.link(settings.dashboard_url)} for a in fresh],
            },
            link=fresh[0].link(settings.dashboard_url) if len(fresh) == 1 else None,
        )
        delivered = await deliver_system_alert(
            session, site, targets, notice, emailer=emailer, notifier=notifier, settings=settings
        )
        for a in fresh:
            event = AlertEvent(
                rule_id=rule.id,
                site_id=site.id,
                kind=ANOMALY_KIND,
                message=a.summary,
                payload={
                    **a.payload(),
                    "hour": hour_start.isoformat() + "Z",
                    "link": a.link(settings.dashboard_url),
                    "delivered": delivered,
                },
                fired_at=now,
            )
            session.add(event)
            fired.append(event)

    await session.flush()
    return fired
