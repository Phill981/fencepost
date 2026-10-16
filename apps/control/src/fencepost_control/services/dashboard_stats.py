"""ClickHouse aggregations shaped exactly like the dashboard client expects.

Every function takes a :class:`ClickHouse` client plus the resolved site id and
returns plain dicts/lists matching apps/dashboard/src/lib/types.ts (camelCase
where the contract says so). SQL is parameterized ({name:Type} + param_ query
params); the only interpolated values are server-derived integers.

Volumes are sample-weighted: every request count is ``sum(sample_rate)`` via
services.clickhouse.weighted / weighted_if (plain allows are sampled 1-in-10),
never ``count()``. Distinct counts (``uniqExact``) stay unweighted on purpose.

Classification is NOT done in SQL: events are grouped by
(family, verified, score < HUMAN_SCORE_MAX) and classified in Python via
services.classification.classify_event, the single source of truth. Only the
paged Traffic listing filters rows by class in SQL, through
classification.class_predicate_sql (tested to agree with classify_event).
"""

import base64
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fencepost_control.db import utcnow
from fencepost_control.services.classification import (
    FAMILY_GROUPS,
    FAMILY_NORM_SQL,
    HUMAN_SCORE_MAX,
    PURPOSE_TO_DASHBOARD,
    VERDICT_CLASSES,
    catalog_key_sql,
    catalog_params,
    class_predicate_sql,
    classify_event,
    group_for_event,
    is_automated,
)
from fencepost_control.services.clickhouse import (
    RANGE_BUCKETS,
    WEIGHT,
    ClickHouse,
    Window,
    epoch_utc,
    format_ch_datetime,
    parse_ch_datetime,
    weighted,
    weighted_if,
    window_for,
)

#: Real request count of a group (sample-weighted); see services.clickhouse.
_C = f"{weighted()} AS c"
_ALLOWED = weighted_if("verdict = 'allow'")
_BLOCKED = weighted_if("verdict = 'block'")

ACTIONS = ("allow", "limit", "cache", "tarpit", "block")

#: Well-known origin networks for ASN labelling (numeric ASN → org, type).
ASN_DIRECTORY: dict[int, tuple[str, str]] = {
    14618: ("Amazon.com", "datacenter"),
    16509: ("Amazon", "datacenter"),
    15169: ("Google", "datacenter"),
    396982: ("Google Cloud", "datacenter"),
    8075: ("Microsoft", "datacenter"),
    24940: ("Hetzner Online", "datacenter"),
    4134: ("Chinanet", "datacenter"),
    13335: ("Cloudflare", "datacenter"),
    9009: ("M247 Europe", "datacenter"),
    7922: ("Comcast", "residential"),
    3320: ("Deutsche Telekom", "residential"),
}

COUNTRY_NAMES = {
    "US": "United States", "DE": "Germany", "CN": "China", "SG": "Singapore",
    "NL": "Netherlands", "FR": "France", "GB": "United Kingdom", "IN": "India",
    "BR": "Brazil", "IE": "Ireland", "JP": "Japan", "CA": "Canada", "AU": "Australia",
    "RU": "Russia", "KR": "South Korea", "IT": "Italy", "ES": "Spain", "SE": "Sweden",
    "PL": "Poland", "FI": "Finland", "CH": "Switzerland", "AT": "Austria", "BE": "Belgium",
    "MX": "Mexico", "ID": "Indonesia", "VN": "Vietnam", "TR": "Turkey", "ZA": "South Africa",
    "HK": "Hong Kong", "TW": "Taiwan", "UA": "Ukraine", "RO": "Romania", "CZ": "Czechia",
}


@dataclass(frozen=True)
class CatalogFamily:
    slug: str
    name: str
    operator: str
    purpose: str  # search_engine / ai_training / ai_search / ai_agent
    doc_url: str | None


Catalog = dict[str, CatalogFamily]


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat() + "Z"


def _lookup(catalog: Catalog, family: str) -> CatalogFamily | None:
    """Resolve a family id to its catalog entry.

    Event rows use "operator:name" ids (the decision API's table vocabulary)
    while the Postgres catalog keys plain slugs, so fall back to the segment
    after the first colon ("google:googlebot" → "googlebot").
    """
    key = (family or "").strip().lower()
    fam = catalog.get(key)
    if fam is None and ":" in key:
        fam = catalog.get(key.split(":", 1)[1]) or catalog.get(key.rsplit(":", 1)[-1])
    return fam


def _purpose(catalog: Catalog, family: str) -> str | None:
    fam = _lookup(catalog, family)
    return fam.purpose if fam else None


def _display_name(catalog: Catalog, family: str) -> str:
    fam = _lookup(catalog, family)
    return fam.name if fam else family


def _window_params(site_id: str, win: Window) -> dict[str, str]:
    return {
        "site": site_id,
        "from": format_ch_datetime(win.start),
        "to": format_ch_datetime(win.end),
    }


_WHERE = "site_id = {site:String} AND ts >= {from:DateTime} AND ts < {to:DateTime}"


async def _grouped(ch: ClickHouse, site_id: str, win: Window) -> list[dict]:
    """One grouped slice per (bucket, family, verified, low_score, verdict)."""
    sql = (
        f"SELECT toStartOfInterval(ts, INTERVAL {win.step_s} SECOND) AS bucket, "
        f"family, verified, score < {HUMAN_SCORE_MAX} AS low_score, verdict, {_C} "
        f"FROM events WHERE {_WHERE} "
        "GROUP BY bucket, family, verified, low_score, verdict FORMAT JSON"
    )
    return await ch.rows(sql, _window_params(site_id, win))


def _classify_row(row: dict, catalog: Catalog) -> str:
    family = row.get("family", "")
    verified = bool(row.get("verified"))
    score = 0 if row.get("low_score") else HUMAN_SCORE_MAX
    return classify_event(family, verified, score, _purpose(catalog, family))


def _group_row(row: dict, catalog: Catalog) -> str:
    family = row.get("family", "")
    verified = bool(row.get("verified"))
    score = 0 if row.get("low_score") else HUMAN_SCORE_MAX
    return group_for_event(family, verified, score, _purpose(catalog, family))


def _bucket_index(row: dict, win: Window) -> int | None:
    bucket = parse_ch_datetime(str(row["bucket"]))
    idx = (epoch_utc(bucket) - epoch_utc(win.start)) // win.step_s
    return idx if 0 <= idx < win.count else None


def _usage_points(rows: list[dict], win: Window, catalog: Catalog) -> tuple[list[dict], int]:
    """Zero-filled UsagePoint list over the window, plus the blocked-event total."""
    points = [
        {"ts": _iso(start), "counts": dict.fromkeys(VERDICT_CLASSES, 0)}
        for start in win.bucket_starts()
    ]
    blocked = 0
    for row in rows:
        idx = _bucket_index(row, win)
        if idx is None:
            continue
        cls = _classify_row(row, catalog)
        count = int(row["c"])
        points[idx]["counts"][cls] += count
        if row.get("verdict") == "block":
            blocked += count
    return points, blocked


def _snapshot(points: list[dict], blocked: int) -> dict:
    requests = sum(sum(p["counts"].values()) for p in points)
    automated = sum(
        c for p in points for v, c in p["counts"].items() if is_automated(v)
    )
    verified = sum(
        p["counts"]["verified_search"] + p["counts"]["verified_ai_crawler"] for p in points
    )
    return {
        "requests": requests,
        "automatedPct": 0 if requests == 0 else round(automated / requests * 100, 1),
        "blocked": blocked,
        "verifiedPct": 0 if automated == 0 else round(verified / automated * 100, 1),
    }


def _pct_change(cur: float, prev: float) -> float:
    if prev == 0:
        return 0.0
    return round((cur - prev) / prev * 100, 1)


# --------------------------------------------------------------------------
# Series / overview
# --------------------------------------------------------------------------

async def classification_series(
    ch: ClickHouse, site_id: str, range_key: str, catalog: Catalog
) -> dict:
    now = utcnow()
    cur_win = window_for(range_key, now=now, periods_back=0)
    prev_win = window_for(range_key, now=now, periods_back=1)
    current, _ = _usage_points(await _grouped(ch, site_id, cur_win), cur_win, catalog)
    previous, _ = _usage_points(await _grouped(ch, site_id, prev_win), prev_win, catalog)
    return {"current": current, "previous": previous}


async def verdict_series(
    ch: ClickHouse, site_id: str, range_key: str, catalog: Catalog
) -> list[dict]:
    win = window_for(range_key)
    points, _ = _usage_points(await _grouped(ch, site_id, win), win, catalog)
    return points


async def overview_stats(ch: ClickHouse, site_id: str, range_key: str, catalog: Catalog) -> dict:
    now = utcnow()
    cur_win = window_for(range_key, now=now, periods_back=0)
    prev_win = window_for(range_key, now=now, periods_back=1)
    cur_points, cur_blocked = _usage_points(await _grouped(ch, site_id, cur_win), cur_win, catalog)
    prev_points, prev_blocked = _usage_points(
        await _grouped(ch, site_id, prev_win), prev_win, catalog
    )
    cur = _snapshot(cur_points, cur_blocked)
    prev = _snapshot(prev_points, prev_blocked)
    return {
        **cur,
        "previous": prev,
        "deltas": {k: _pct_change(cur[k], prev[k]) for k in cur},
    }


# --------------------------------------------------------------------------
# HTTP mix / routes / scores
# --------------------------------------------------------------------------

async def http_mix(ch: ClickHouse, site_id: str, range_key: str) -> dict:
    win = window_for(range_key)
    params = _window_params(site_id, win)
    methods = await ch.rows(
        f"SELECT method, {_C} FROM events WHERE {_WHERE} "
        "GROUP BY method ORDER BY c DESC FORMAT JSON",
        params,
    )
    statuses = await ch.rows(
        f"SELECT concat(toString(intDiv(status, 100)), 'xx') AS klass, {_C} "
        f"FROM events WHERE {_WHERE} AND status >= 200 AND status < 600 "
        "GROUP BY klass ORDER BY klass FORMAT JSON",
        params,
    )
    modes = await ch.rows(
        f"SELECT mode, {_C} FROM events WHERE {_WHERE} GROUP BY mode FORMAT JSON",
        params,
    )
    mode_counts = {str(r["mode"]): int(r["c"]) for r in modes}
    return {
        "methods": [{"method": str(r["method"]), "requests": int(r["c"])} for r in methods],
        "statuses": [{"klass": str(r["klass"]), "requests": int(r["c"])} for r in statuses],
        "modes": {
            "monitor": mode_counts.get("monitor", 0),
            "enforce": mode_counts.get("enforce", 0),
        },
    }


async def route_breakdowns(
    ch: ClickHouse, site_id: str, range_key: str, catalog: Catalog
) -> list[dict]:
    win = window_for(range_key)
    rows = await ch.rows(
        f"SELECT route, family, verified, score < {HUMAN_SCORE_MAX} AS low_score, {_C} "
        f"FROM events WHERE {_WHERE} GROUP BY route, family, verified, low_score FORMAT JSON",
        _window_params(site_id, win),
    )
    per_route: dict[str, dict] = {}
    for row in rows:
        route = str(row["route"])
        entry = per_route.setdefault(
            route,
            {"pattern": route, "requests": 0, "counts": dict.fromkeys(VERDICT_CLASSES, 0)},
        )
        cls = _classify_row(row, catalog)
        count = int(row["c"])
        entry["requests"] += count
        entry["counts"][cls] += count
    top = sorted(per_route.values(), key=lambda r: -r["requests"])
    return top[:8]


async def score_distribution(ch: ClickHouse, site_id: str, range_key: str) -> list[dict]:
    win = window_for(range_key)
    rows = await ch.rows(
        f"SELECT intDiv(least(score, 99), 5) AS bin, {_C} "
        f"FROM events WHERE {_WHERE} GROUP BY bin FORMAT JSON",
        _window_params(site_id, win),
    )
    by_bin = {int(r["bin"]): int(r["c"]) for r in rows}
    return [
        {"from": i * 5, "to": i * 5 + 5, "count": by_bin.get(i, 0)} for i in range(20)
    ]


# --------------------------------------------------------------------------
# SDK health
# --------------------------------------------------------------------------

async def sdk_health(ch: ClickHouse, site_id: str) -> dict:
    now = utcnow()
    end = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    win = Window(start=end - timedelta(hours=24), end=end, count=24, step_s=3600)
    rows = await ch.rows(
        # Latency percentiles and the fast-path ratio are per real decision
        # (weighted). ``c`` stays a raw row count on purpose: "eventsSampled"
        # reports how many event rows the pipeline actually delivered.
        "SELECT toStartOfHour(ts) AS bucket, "
        f"round(quantileTDigestWeighted(0.5)(latency_us, {WEIGHT}) / 1000, 2) AS p50, "
        f"round(quantileTDigestWeighted(0.99)(latency_us, {WEIGHT}) / 1000, 2) AS p99, "
        f"count() AS c, {weighted()} AS w, {weighted_if('fastpath != 0')} AS fp "
        f"FROM events WHERE {_WHERE} GROUP BY bucket ORDER BY bucket FORMAT JSON",
        _window_params(site_id, win),
    )
    latency = [{"ts": _iso(start), "p50": 0.0, "p99": 0.0} for start in win.bucket_starts()]
    total = 0
    weight = 0
    fastpath = 0
    last: dict | None = None
    for row in rows:
        idx = _bucket_index(row, win)
        if idx is None:
            continue
        point = {"ts": latency[idx]["ts"], "p50": float(row["p50"]), "p99": float(row["p99"])}
        latency[idx] = point
        total += int(row["c"])
        weight += int(row.get("w", row["c"]))
        fastpath += int(row["fp"])
        last = point
    return {
        "decisionP50Ms": last["p50"] if last else 0.0,
        "decisionP99Ms": last["p99"] if last else 0.0,
        "fastPathRatio": 0.0 if weight == 0 else round(fastpath / weight, 3),
        "eventsSampled": total,
        "latency": latency,
    }


# --------------------------------------------------------------------------
# Traffic
# --------------------------------------------------------------------------

def _asn_label(asn: int) -> str:
    known = ASN_DIRECTORY.get(asn)
    return f"AS{asn} {known[0]}" if known else f"AS{asn}"


def _match_route(pattern: str, route: str) -> bool:
    if pattern.endswith("*"):
        return route.startswith(pattern[:-1])
    return route == pattern


def _policy_fired(policy_doc: dict, route: str, group: str, action: str, monitor: bool) -> str:
    for rule in policy_doc.get("routes", []):
        if group in rule.get("actions", {}) and _match_route(rule["pattern"], route):
            suffix = " (monitor)" if monitor else ""
            return f'Rule "{rule["pattern"]}": {group} → {rule["actions"][group]}{suffix}'
    default = policy_doc.get("default_actions", {}).get(group, action)
    return f"Site default: {group} → {default}"


def _signals_for_row(row: dict, name: str, verified: bool, score01: float) -> list[dict]:
    ja4 = str(row.get("ja4") or "unknown")
    latency_ms = int(row.get("latency_us") or 0) / 1000
    return [
        {"name": "user_agent", "value": name, "weight": 0.4},
        {
            "name": "ua_verified",
            "value": "rdns + ip-range match" if verified else "no operator verification",
            "weight": -0.3 if verified else 0.6,
        },
        {"name": "tls_fingerprint", "value": ja4, "weight": -0.1 if verified else 0.3},
        {
            "name": "http",
            "value": f"{row.get('method', 'GET')} {row.get('status', 200)}",
            "weight": 0,
        },
        {"name": "decision_latency", "value": f"{latency_ms:.2f} ms", "weight": 0},
        {"name": "score", "value": f"{score01:.2f}", "weight": 0},
    ]


TRAFFIC_LIMIT_DEFAULT = 100
TRAFFIC_LIMIT_MAX = 500

#: Server-side sort keys → events column. Family and class are derived in
#: Python (catalog lookups), so the dashboard sorts those within loaded rows.
TRAFFIC_SORTS: dict[str, str] = {
    "ts": "ts",
    "score": "score",
    "route": "route",
    "country": "country",
    "action": "verdict",
}
_SORT_PARAM_TYPE = {"score": "UInt8", "route": "String", "country": "String", "action": "String"}

_CH_TS = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(\.\d{1,6})?")
_ISO_TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?Z")


@dataclass(frozen=True)
class TrafficQuery:
    """Validated GET /traffic filters (see :func:`parse_traffic_query`).

    ``verdict`` is the enforcement action (events.verdict: allow/limit/...),
    ``classes`` the dashboard classification classes. ``start``/``end`` narrow
    the range window (drill-down); ``score_min`` ≤ score < ``score_max`` on the
    0–100 scale, where a ``score_max`` of 100 includes 100 (the histogram's top
    bin). ``cursor`` is the decoded keyset position (sort key, ts, request id).
    """

    range_key: str = "24h"
    family: str = ""
    verdict: str = ""
    route: str = ""
    country: str = ""
    asn: int | None = None
    classes: tuple[str, ...] = ()
    q: str = ""
    start: datetime | None = None
    end: datetime | None = None
    score_min: int | None = None
    score_max: int | None = None
    sort: str = "ts"
    dir: str = "desc"
    cursor: tuple | None = None
    limit: int = TRAFFIC_LIMIT_DEFAULT


def _parse_ts(value: str, name: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.strip().replace(" ", "T"))
    except ValueError as exc:
        raise ValueError(f"{name} must be an ISO-8601 timestamp") from exc
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt


def _parse_asn(value: str) -> int:
    m = re.fullmatch(r"\s*(?:AS)?(\d{1,10})(?:\s.*)?", value, re.I | re.S)
    if not m or int(m[1]) > 0xFFFFFFFF:
        raise ValueError("asn must look like 'AS14618' or '14618'")
    return int(m[1])


def encode_cursor(sort: str, direction: str, key, ts: str, request_id: str) -> str:
    raw = json.dumps([sort, direction, key, ts, request_id], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str, sort: str, direction: str) -> tuple:
    """(key, ts, request_id) of an opaque cursor; ValueError when it is not ours."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        c_sort, c_dir, key, ts, rid = json.loads(base64.urlsafe_b64decode(padded))
    except Exception as exc:
        raise ValueError("invalid cursor") from exc
    if (c_sort, c_dir) != (sort, direction):
        raise ValueError("cursor belongs to a different sort order")
    if not isinstance(ts, str) or not (_CH_TS.fullmatch(ts) or _ISO_TS.fullmatch(ts)):
        raise ValueError("invalid cursor")
    if not isinstance(rid, str) or len(rid) > 200:
        raise ValueError("invalid cursor")
    if sort == "ts":
        key = None
    elif sort == "score":
        if not isinstance(key, int) or isinstance(key, bool) or not 0 <= key <= 255:
            raise ValueError("invalid cursor")
    elif not isinstance(key, str) or len(key) > 2000:
        raise ValueError("invalid cursor")
    return key, ts, rid


def parse_traffic_query(
    range_key: str = "24h",
    *,
    family: str | None = None,
    verdict: str | None = None,
    route: str | None = None,
    country: str | None = None,
    asn: str | None = None,
    cls: str | None = None,
    q: str | None = None,
    from_: str | None = None,
    to: str | None = None,
    score_min: int | None = None,
    score_max: int | None = None,
    sort: str | None = None,
    dir_: str | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> TrafficQuery:
    """Validate raw query params; raises ValueError with a client-facing message."""
    if range_key not in RANGE_BUCKETS:
        raise ValueError("range must be one of " + ", ".join(RANGE_BUCKETS))
    classes: list[str] = [c.strip() for c in (cls or "").split(",") if c.strip()]
    action = (verdict or "").strip().lower()
    if action in VERDICT_CLASSES:
        # Older dashboard links used ?verdict=<class>; the class filter is cls now.
        classes.append(action)
        action = ""
    if action and action not in ACTIONS:
        raise ValueError("verdict must be one of " + ", ".join(ACTIONS))
    for c in classes:
        if c not in VERDICT_CLASSES:
            raise ValueError("cls must be one of " + ", ".join(VERDICT_CLASSES))
    for name, val in (("score_min", score_min), ("score_max", score_max)):
        if val is not None and not 0 <= val <= 100:
            raise ValueError(f"{name} must be between 0 and 100")
    sort_key = (sort or "ts").strip() or "ts"
    if sort_key not in TRAFFIC_SORTS:
        raise ValueError("sort must be one of " + ", ".join(TRAFFIC_SORTS))
    direction = (dir_ or "desc").strip().lower() or "desc"
    if direction not in ("asc", "desc"):
        raise ValueError("dir must be asc or desc")
    if any(len(v or "") > 500 for v in (family, route, country, q)):
        raise ValueError("filter values are limited to 500 characters")
    lim = TRAFFIC_LIMIT_DEFAULT if limit is None else min(max(int(limit), 1), TRAFFIC_LIMIT_MAX)
    return TrafficQuery(
        range_key=range_key,
        family=(family or "").strip(),
        verdict=action,
        route=(route or "").strip(),
        country=(country or "").strip().upper(),
        asn=_parse_asn(asn) if asn and asn.strip() else None,
        classes=tuple(dict.fromkeys(classes)),
        q=(q or "").strip(),
        start=_parse_ts(from_, "from") if from_ else None,
        end=_parse_ts(to, "to") if to else None,
        score_min=score_min,
        score_max=score_max,
        sort=sort_key,
        dir=direction,
        cursor=decode_cursor(cursor, sort_key, direction) if cursor else None,
        limit=lim,
    )


def _ch_array(values) -> str:
    """An Array(String|UInt32) query-parameter value (escaped, never inlined in SQL)."""
    out = []
    for v in values:
        if isinstance(v, int):
            out.append(str(v))
        else:
            out.append("'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'")
    return "[" + ",".join(out) + "]"


def _like_contains(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _effective_window(q: TrafficQuery, win: Window) -> tuple[datetime, datetime]:
    start = max(win.start, q.start) if q.start else win.start
    end = min(win.end, q.end) if q.end else win.end
    return start, end


def _traffic_conditions(
    q: TrafficQuery, site_id: str, start: datetime, end: datetime, catalog: Catalog
) -> tuple[list[str], dict[str, str]]:
    """WHERE conditions (AND-ed) + their parameters, cursor excluded."""
    conds = ["site_id = {site:String}", "ts >= {from:DateTime}", "ts < {to:DateTime}"]
    params = {
        "site": site_id,
        "from": format_ch_datetime(start),
        "to": format_ch_datetime(end),
    }
    needs_catalog = False
    if q.family:
        p = q.family.lower()
        keys = sorted(
            k for k, f in catalog.items()
            if k == p or f.slug.lower() == p or f.name.lower() == p
        )
        conds.append(
            f"(has({{fam_raw:Array(String)}}, {FAMILY_NORM_SQL}) "
            f"OR has({{fam_keys:Array(String)}}, {catalog_key_sql()}))"
        )
        params["fam_raw"] = _ch_array([p, ""] if p == "unknown" else [p])
        params["fam_keys"] = _ch_array(keys)
        needs_catalog = True
    if q.classes:
        preds = [class_predicate_sql(c) for c in q.classes]
        conds.append("(" + " OR ".join(preds) + ")")
        needs_catalog = True
    if q.verdict:
        conds.append("verdict = {action:String}")
        params["action"] = q.verdict
    if q.route:
        params["route"] = q.route
        if q.route.endswith("*"):
            conds.append("(route = {route:String} OR startsWith(route, {route_prefix:String}))")
            params["route_prefix"] = q.route[:-1]
        else:
            conds.append("route = {route:String}")
    if q.country:
        conds.append("country = {country:String}")
        params["country"] = q.country
    if q.asn is not None:
        conds.append("asn = {asn:UInt32}")
        params["asn"] = str(q.asn)
    if q.score_min is not None:
        conds.append("score >= {score_min:UInt8}")
        params["score_min"] = str(q.score_min)
    if q.score_max is not None and q.score_max < 100:
        conds.append("score < {score_max:UInt8}")
        params["score_max"] = str(q.score_max)
    if q.q:
        needle = q.q.lower()
        conds.append(
            "(route ILIKE {q:String} OR family ILIKE {q:String} "
            "OR concat('AS', toString(asn)) ILIKE {q:String} "
            "OR has({q_asns:Array(UInt32)}, asn) "
            f"OR has({{q_keys:Array(String)}}, {catalog_key_sql()}))"
        )
        params["q"] = _like_contains(q.q)
        params["q_asns"] = _ch_array(
            sorted(a for a in ASN_DIRECTORY if needle in _asn_label(a).lower())
        )
        params["q_keys"] = _ch_array(
            sorted(k for k, f in catalog.items() if needle in f.name.lower())
        )
        needs_catalog = True
    if needs_catalog:
        keys, search = catalog_params({k: f.purpose for k, f in catalog.items()})
        params["cat_keys"] = _ch_array(keys)
        params["cat_search"] = _ch_array(search)
    return conds, params


def _cursor_condition(q: TrafficQuery) -> tuple[str, dict[str, str]]:
    key, ts, rid = q.cursor
    op = "<" if q.dir == "desc" else ">"
    params = {"c_ts": ts.replace("T", " ").rstrip("Z"), "c_id": rid}
    if q.sort == "ts":
        return f"(ts, request_id) {op} ({{c_ts:DateTime64(3)}}, {{c_id:String}})", params
    col = TRAFFIC_SORTS[q.sort]
    params["c_key"] = str(key)
    typ = _SORT_PARAM_TYPE[q.sort]
    return (
        f"({col}, ts, request_id) {op} "
        f"({{c_key:{typ}}}, {{c_ts:DateTime64(3)}}, {{c_id:String}})",
        params,
    )


def _order_by(q: TrafficQuery) -> str:
    d = q.dir.upper()
    cols = [] if q.sort == "ts" else [TRAFFIC_SORTS[q.sort]]
    return ", ".join(f"{c} {d}" for c in [*cols, "ts", "request_id"])


def traffic_sql(
    q: TrafficQuery, site_id: str, catalog: Catalog, now: datetime | None = None
) -> tuple[str, str, dict[str, str], dict[str, str]]:
    """(rows SQL, total SQL, rows params, total params) for one page."""
    win = window_for(q.range_key, now=now)
    start, end = _effective_window(q, win)
    conds, params = _traffic_conditions(q, site_id, start, end, catalog)
    total_sql = f"SELECT {weighted()} AS c FROM events WHERE {' AND '.join(conds)} FORMAT JSON"
    row_conds, row_params = list(conds), dict(params)
    if q.cursor is not None:
        cond, extra = _cursor_condition(q)
        row_conds.append(cond)
        row_params.update(extra)
    rows_sql = (
        "SELECT request_id, ts, route, method, status, family, verified, score, "
        "verdict, mode, asn, country, ja4, latency_us "
        f"FROM events WHERE {' AND '.join(row_conds)} "
        f"ORDER BY {_order_by(q)} LIMIT {q.limit + 1} FORMAT JSON"
    )
    return rows_sql, total_sql, row_params, params


def _traffic_row(
    row: dict, catalog: Catalog, policy_doc: dict, sparkline: dict[str, list[int]], points: int
) -> dict:
    family = str(row.get("family") or "")
    verified = bool(row.get("verified"))
    score = int(row.get("score") or 0)
    purpose = _purpose(catalog, family)
    cls = classify_event(family, verified, score, purpose)
    group = group_for_event(family, verified, score, purpose)
    action = str(row.get("verdict") or "allow")
    if action not in ACTIONS:
        action = "allow"
    monitor = str(row.get("mode") or "") == "monitor"
    name = _display_name(catalog, family) or "unknown"
    score01 = round(score / 100, 2)
    return {
        "id": str(row.get("request_id") or ""),
        "ts": _iso(parse_ch_datetime(str(row["ts"]))),
        "family": name,
        "verdict": cls,
        "route": str(row.get("route") or "/"),
        "asn": _asn_label(int(row.get("asn") or 0)),
        "country": str(row.get("country") or ""),
        "score": score01,
        "action": action,
        "monitor": monitor,
        "sparkline": sparkline.get(family, [0] * points),
        "signals": _signals_for_row(row, name, verified, score01),
        "policyFired": _policy_fired(policy_doc, str(row.get("route") or "/"),
                                     group, action, monitor),
    }


async def traffic(
    ch: ClickHouse,
    site_id: str,
    query: TrafficQuery | str,
    catalog: Catalog,
    policy_doc: dict,
    now: datetime | None = None,
) -> dict:
    """One page of matching requests: ``{rows, nextCursor, totalApprox}``.

    Filters are parameterized SQL; paging is keyset on (sort key, ts,
    request_id) so ties never repeat or skip rows; ``totalApprox`` is the
    sample-weighted number of matching requests (plain allows are 1-in-10).
    """
    q = query if isinstance(query, TrafficQuery) else TrafficQuery(range_key=query)
    now = now or utcnow()
    win = window_for(q.range_key, now=now)
    start, end = _effective_window(q, win)
    if start >= end:
        return {"rows": [], "nextCursor": None, "totalApprox": 0}
    rows_sql, total_sql, row_params, total_params = traffic_sql(q, site_id, catalog, now=now)
    rows = await ch.rows(rows_sql, row_params)
    total_rows = await ch.rows(total_sql, total_params)
    spark_rows = await ch.rows(
        f"SELECT family, toStartOfInterval(ts, INTERVAL {win.step_s} SECOND) AS bucket, "
        f"{_C} FROM events WHERE {_WHERE} GROUP BY family, bucket FORMAT JSON",
        _window_params(site_id, win),
    )
    sparkline: dict[str, list[int]] = {}
    for row in spark_rows:
        idx = _bucket_index(row, win)
        if idx is None:
            continue
        series = sparkline.setdefault(str(row["family"]), [0] * win.count)
        series[idx] = int(row["c"])

    page, more = rows[: q.limit], len(rows) > q.limit
    next_cursor = None
    if more and page:
        last = page[-1]
        key = None
        if q.sort != "ts":
            raw = last.get(TRAFFIC_SORTS[q.sort])
            key = int(raw or 0) if q.sort == "score" else str(raw or "")
        next_cursor = encode_cursor(
            q.sort, q.dir, key, str(last["ts"]), str(last.get("request_id") or "")
        )
    total = int(total_rows[0].get("c") or 0) if total_rows else 0
    return {
        "rows": [_traffic_row(r, catalog, policy_doc, sparkline, win.count) for r in page],
        "nextCursor": next_cursor,
        "totalApprox": total,
    }


# --- the same filters over already-shaped rows (the demo fallback) ---------

def _row_sort_key(row: dict, sort: str):
    if sort == "score":
        return round(float(row.get("score") or 0) * 100)
    if sort == "ts":
        return None
    return str(row.get(sort) or "")


def _row_matches(row: dict, q: TrafficQuery, start: datetime, end: datetime) -> bool:
    ts = _parse_ts(str(row["ts"]), "ts")
    if not start <= ts < end:
        return False
    if q.family:
        p = q.family.lower()
        name = str(row.get("family") or "").lower()
        if name != p and not (p.split(":")[-1] == name):
            return False
    if q.classes and row.get("verdict") not in q.classes:
        return False
    if q.verdict and row.get("action") != q.verdict:
        return False
    route = str(row.get("route") or "")
    if q.route and route != q.route and not (
        q.route.endswith("*") and route.startswith(q.route[:-1])
    ):
        return False
    if q.country and str(row.get("country") or "").upper() != q.country:
        return False
    asn_label = str(row.get("asn") or "")
    if q.asn is not None:
        try:
            if _parse_asn(asn_label) != q.asn:
                return False
        except ValueError:
            return False
    score = round(float(row.get("score") or 0) * 100)
    if q.score_min is not None and score < q.score_min:
        return False
    if q.score_max is not None and q.score_max < 100 and score >= q.score_max:
        return False
    if q.q:
        needle = q.q.lower()
        hay = (route, str(row.get("family") or ""), asn_label)
        if not any(needle in h.lower() for h in hay):
            return False
    return True


def traffic_page_from_rows(rows: list[dict], q: TrafficQuery, now: datetime | None = None) -> dict:
    """Filter, sort and page TrafficEntry dicts exactly like the SQL path."""
    now = now or utcnow()
    win = window_for(q.range_key, now=now)
    # Demo rows are spread over the trailing window ending "now" (not the
    # bucket-aligned one), so start the base window a little earlier.
    trailing = Window(
        start=min(win.start, now - timedelta(seconds=win.seconds + 60)),
        end=win.end, count=win.count, step_s=win.step_s,
    )
    start, end = _effective_window(q, trailing)
    matching = [r for r in rows if _row_matches(r, q, start, end)]

    def full_key(r: dict) -> tuple:
        k = _row_sort_key(r, q.sort)
        base = (str(r["ts"]), str(r["id"]))
        return base if k is None else (k, *base)

    reverse = q.dir == "desc"
    ordered = sorted(matching, key=full_key, reverse=reverse)
    if q.cursor is not None:
        key, ts, rid = q.cursor
        pos = (ts, rid) if q.sort == "ts" else (key, ts, rid)
        try:
            ordered = [r for r in ordered if (full_key(r) < pos if reverse else full_key(r) > pos)]
        except TypeError:  # a cursor from the other (live) source: start over
            pass
    page = ordered[: q.limit]
    next_cursor = None
    if len(ordered) > q.limit and page:
        last = page[-1]
        next_cursor = encode_cursor(
            q.sort, q.dir, _row_sort_key(last, q.sort), str(last["ts"]), str(last["id"])
        )
    return {"rows": page, "nextCursor": next_cursor, "totalApprox": len(matching)}


# --------------------------------------------------------------------------
# Families / observed routes / group volumes
# --------------------------------------------------------------------------

_FAMILY_TREND_POINTS = 12


async def families_list(
    ch: ClickHouse, site_id: str, catalog: Catalog, policy_doc: dict
) -> list[dict]:
    win = window_for("30d")
    params = _window_params(site_id, win)
    totals = await ch.rows(
        f"SELECT family, {_C}, {weighted_if('verified != 0')} AS v, min(ts) AS first_seen "
        f"FROM events WHERE {_WHERE} AND family != '' AND family != 'unknown' "
        "GROUP BY family FORMAT JSON",
        params,
    )
    trend_step = win.seconds // _FAMILY_TREND_POINTS
    trend_rows = await ch.rows(
        f"SELECT family, toStartOfInterval(ts, INTERVAL {trend_step} SECOND) AS bucket, "
        f"{_C} FROM events WHERE {_WHERE} AND family != '' AND family != 'unknown' "
        "GROUP BY family, bucket FORMAT JSON",
        params,
    )
    trends: dict[str, list[int]] = {}
    for row in trend_rows:
        bucket = parse_ch_datetime(str(row["bucket"]))
        idx = (epoch_utc(bucket) - epoch_utc(win.start)) // trend_step
        if not 0 <= idx < _FAMILY_TREND_POINTS:
            continue
        series = trends.setdefault(str(row["family"]), [0] * _FAMILY_TREND_POINTS)
        series[idx] = int(row["c"])

    # Spellings of one family that slug to the same id ("openai-gptbot" and
    # "openai_gptbot") are merged: the dashboard keys rows by id.
    merged: dict[str, dict] = {}
    for row in totals:
        family = str(row["family"])
        slug = "".join(ch_ if ch_.isalnum() else "_" for ch_ in family.lower())
        first_seen = parse_ch_datetime(str(row["first_seen"]))
        trend = trends.get(family, [0] * _FAMILY_TREND_POINTS)
        acc = merged.get(slug)
        if acc is None:
            merged[slug] = {
                "family": family, "c": int(row["c"]), "v": int(row["v"]),
                "first_seen": first_seen, "trend": list(trend),
            }
            continue
        acc["c"] += int(row["c"])
        acc["v"] += int(row["v"])
        acc["first_seen"] = min(acc["first_seen"], first_seen)
        acc["trend"] = [a + b for a, b in zip(acc["trend"], trend, strict=True)]
        if catalog.get(acc["family"].strip().lower()) is None:
            acc["family"] = family

    default_actions = policy_doc.get("default_actions", {})
    out: list[dict] = []
    for slug, acc in merged.items():
        family = acc["family"]
        count = acc["c"]
        verified_pct = 0.0 if count == 0 else round(acc["v"] / count * 100, 1)
        verified = verified_pct >= 50
        purpose = _purpose(catalog, family)
        group = group_for_event(family, verified, HUMAN_SCORE_MAX, purpose)
        cat = catalog.get(family.strip().lower())
        out.append(
            {
                "id": f"fam_{slug}",
                "name": _display_name(catalog, family),
                "operator": cat.operator if cat else "Unknown",
                "purpose": PURPOSE_TO_DASHBOARD.get(purpose or "", "training"),
                "group": group,
                "verified": verified,
                "verifiedPct": verified_pct,
                "docsUrl": (cat.doc_url if cat else None) or "",
                "requests": count,
                "trend": acc["trend"],
                "action": default_actions.get(group, "allow"),
                "firstSeen": _iso(acc["first_seen"]),
            }
        )
    return sorted(out, key=lambda f: -f["requests"])


async def recent_families(
    ch: ClickHouse, site_id: str, catalog: Catalog, policy_doc: dict
) -> list[dict]:
    cutoff = _iso(utcnow() - timedelta(days=45))
    fams = [f for f in await families_list(ch, site_id, catalog, policy_doc)
            if f["firstSeen"] >= cutoff]
    return sorted(fams, key=lambda f: f["firstSeen"], reverse=True)


async def observed_routes(ch: ClickHouse, site_id: str) -> list[dict]:
    win = window_for("7d")
    rows = await ch.rows(
        f"SELECT route, {_C}, max(ts) AS last_seen "
        f"FROM events WHERE {_WHERE} GROUP BY route ORDER BY c DESC LIMIT 20 FORMAT JSON",
        _window_params(site_id, win),
    )
    return [
        {
            "pattern": str(r["route"]),
            "requestsPerDay": round(int(r["c"]) / win.days),
            "lastSeen": _iso(parse_ch_datetime(str(r["last_seen"]))),
        }
        for r in rows
    ]


async def group_volumes(ch: ClickHouse, site_id: str, catalog: Catalog) -> dict:
    win = window_for("24h")
    rows = await ch.rows(
        f"SELECT family, verified, score < {HUMAN_SCORE_MAX} AS low_score, {_C} "
        f"FROM events WHERE {_WHERE} GROUP BY family, verified, low_score FORMAT JSON",
        _window_params(site_id, win),
    )
    volumes = dict.fromkeys(FAMILY_GROUPS, 0)
    for row in rows:
        cls = _classify_row(row, catalog)
        if cls == "human":
            continue
        volumes[_group_row(row, catalog)] += int(row["c"])
    return volumes


# --------------------------------------------------------------------------
# Metadata: geo / ASN / JA4
# --------------------------------------------------------------------------

async def geo_rows(ch: ClickHouse, site_id: str, range_key: str, catalog: Catalog) -> list[dict]:
    win = window_for(range_key)
    rows = await ch.rows(
        f"SELECT country, family, verified, score < {HUMAN_SCORE_MAX} AS low_score, {_C} "
        f"FROM events WHERE {_WHERE} GROUP BY country, family, verified, low_score FORMAT JSON",
        _window_params(site_id, win),
    )
    per_country: dict[str, dict] = {}
    grand_total = 0
    for row in rows:
        code = str(row.get("country") or "??").upper()
        entry = per_country.setdefault(
            code, {"requests": 0, "automated": 0, "families": {}}
        )
        count = int(row["c"])
        grand_total += count
        entry["requests"] += count
        if is_automated(_classify_row(row, catalog)):
            entry["automated"] += count
            fam = _display_name(catalog, str(row.get("family") or "")) or "unknown"
            entry["families"][fam] = entry["families"].get(fam, 0) + count
    out = []
    for code, entry in per_country.items():
        top_family = max(entry["families"], key=entry["families"].get, default="—")
        out.append(
            {
                "code": code,
                "name": COUNTRY_NAMES.get(code, code),
                "requests": entry["requests"],
                "sharePct": 0.0 if grand_total == 0
                else round(entry["requests"] / grand_total * 100, 1),
                "automatedPct": 0.0 if entry["requests"] == 0
                else round(entry["automated"] / entry["requests"] * 100, 1),
                "topFamily": top_family,
            }
        )
    return sorted(out, key=lambda r: -r["requests"])[:10]


_ASN_TREND_POINTS = 16


async def asn_rows(ch: ClickHouse, site_id: str, range_key: str, catalog: Catalog) -> list[dict]:
    win = window_for(range_key)
    params = _window_params(site_id, win)
    rows = await ch.rows(
        f"SELECT asn, family, verified, score < {HUMAN_SCORE_MAX} AS low_score, {_C} "
        f"FROM events WHERE {_WHERE} GROUP BY asn, family, verified, low_score FORMAT JSON",
        params,
    )
    trend_step = max(1, win.seconds // _ASN_TREND_POINTS)
    trend_rows = await ch.rows(
        f"SELECT asn, toStartOfInterval(ts, INTERVAL {trend_step} SECOND) AS bucket, "
        f"{_C} FROM events WHERE {_WHERE} GROUP BY asn, bucket FORMAT JSON",
        params,
    )
    trends: dict[int, list[int]] = {}
    for row in trend_rows:
        bucket = parse_ch_datetime(str(row["bucket"]))
        idx = (epoch_utc(bucket) - epoch_utc(win.start)) // trend_step
        if not 0 <= idx < _ASN_TREND_POINTS:
            continue
        series = trends.setdefault(int(row["asn"]), [0] * _ASN_TREND_POINTS)
        series[idx] = int(row["c"])

    per_asn: dict[int, dict] = {}
    for row in rows:
        asn = int(row.get("asn") or 0)
        entry = per_asn.setdefault(asn, {"requests": 0, "automated": 0, "families": {}})
        count = int(row["c"])
        entry["requests"] += count
        if is_automated(_classify_row(row, catalog)):
            entry["automated"] += count
            fam = _display_name(catalog, str(row.get("family") or "")) or "unknown"
            entry["families"][fam] = entry["families"].get(fam, 0) + count
    out = []
    for asn, entry in per_asn.items():
        automated_pct = (
            0.0 if entry["requests"] == 0
            else round(entry["automated"] / entry["requests"] * 100, 1)
        )
        known = ASN_DIRECTORY.get(asn)
        out.append(
            {
                "asn": f"AS{asn}",
                "org": known[0] if known else f"AS{asn}",
                "type": known[1] if known
                else ("datacenter" if automated_pct >= 50 else "residential"),
                "requests": entry["requests"],
                "automatedPct": automated_pct,
                "topFamily": max(entry["families"], key=entry["families"].get, default="—"),
                "trend": trends.get(asn, [0] * _ASN_TREND_POINTS),
            }
        )
    return sorted(out, key=lambda r: -r["requests"])[:10]


async def ja4_rows(ch: ClickHouse, site_id: str, range_key: str) -> list[dict]:
    win = window_for(range_key)
    rows = await ch.rows(
        # Volumes weighted; uniqExact counts identities, deliberately unweighted.
        f"SELECT ja4, {_C}, uniqExact(ua_hash) AS uas, uniqExact(family) AS fams, "
        f"{_ALLOWED} AS allowed, {_BLOCKED} AS blocked "
        f"FROM events WHERE {_WHERE} AND ja4 != '' "
        "GROUP BY ja4 ORDER BY c DESC LIMIT 8 FORMAT JSON",
        _window_params(site_id, win),
    )
    out = []
    for row in rows:
        requests = int(row["c"])
        allowed = int(row["allowed"])
        blocked = int(row["blocked"])
        out.append(
            {
                "ja4": str(row["ja4"]),
                "requests": requests,
                "distinctUserAgents": int(row["uas"]),
                "distinctFamilies": int(row["fams"]),
                # limit/cache/tarpit all read as "limit" on the dashboard split
                "verdicts": {
                    "allow": allowed,
                    "limit": max(0, requests - allowed - blocked),
                    "block": blocked,
                },
            }
        )
    return out
