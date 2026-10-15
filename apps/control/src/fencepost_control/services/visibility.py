"""AI visibility: which AI search/agent crawlers read the site, and what they read.

Crawler data reframed as a growth signal. Everything here is computed from the
ClickHouse ``events`` table, joined with the bot catalog for purpose and the
compiled policy for the current action:

- families: AI search + AI agent families (plus classic search engines for
  context) with requests, distinct routes, verified share, last seen, trend.
- routes: "what AI reads" — per route, which AI crawlers fetched it and the
  hours since the freshest AI *search* fetch (index freshness).
- blockedButValuable: AI search/agent families the current policy blocks or
  limits — they keep the site out of AI answers.
- referrals: visits arriving FROM AI assistants, from the ``referer_host``
  column (infra/clickhouse/002_referer.sql). The SDKs report only the HOST of a
  cross-site Referer — never the URL — and only hosts in
  :data:`AI_ASSISTANT_HOSTS` count. Visits are scaled back up by each row's
  ``sample_rate`` (plain allows are sampled 1-in-10), so the numbers are real
  request counts, not raw rows. ``[]`` = tracked, nothing matched in range;
  ``None`` + ``referralsNote`` = the column is missing (an un-migrated
  ClickHouse) or the referral query failed — never a 500, never invented.

  The crawler aggregates are sample-weighted the same way (requests, trend,
  per-route counts, verified share); only the distinct-route count is a plain
  ``uniqExact`` — it counts routes, not volume.

Live and demo share one pure builder (:func:`build_visibility`), so the demo is
the live code path fed synthetic ClickHouse-shaped rows. SQL is parameterized
({name:Type}); the only interpolated values are server-derived integers.
"""

import logging
import random
from datetime import datetime, timedelta

from fencepost_control.api.blocked import explain_family
from fencepost_control.db import utcnow
from fencepost_control.services.clickhouse import (
    ClickHouse,
    ClickHouseError,
    Window,
    epoch_utc,
    format_ch_datetime,
    parse_ch_datetime,
    weighted,
    weighted_if,
    window_for,
)
from fencepost_control.services.dashboard_stats import (
    _WHERE,
    Catalog,
    CatalogFamily,
    _iso,
    _lookup,
    _window_params,
)

log = logging.getLogger(__name__)

#: Purposes that feed AI answers (the growth side).
AI_PURPOSES = ("ai_search", "ai_agent")
#: Classic search engines, listed for context next to the AI families.
CONTEXT_PURPOSES = ("search_engine",)
VISIBLE_PURPOSES = AI_PURPOSES + CONTEXT_PURPOSES

#: Actions that keep a crawler from reading (and so citing) the site.
WITHHOLDING_ACTIONS = ("block", "limit", "tarpit")

TOP_ROUTES = 20

#: Shown when the events table has no referer_host / sample_rate column yet.
REFERRALS_NOTE = (
    "Referral tracking needs the referer_host column in ClickHouse: apply "
    "infra/clickhouse/002_referer.sql (SDK v0.2 reports the Referer host)."
)
#: Shown when the referral query failed for any other reason.
REFERRALS_UNAVAILABLE_NOTE = "Referral data is temporarily unavailable."

#: Referer host → AI assistant. Only these hosts count as AI referrals (exact
#: match on the stored host, which the SDKs lowercase and strip of "www.").
#: Hosts only: the pipeline never keeps a Referer path, so path-scoped entry
#: points such as bing.com/chat cannot be told apart from Bing search and are
#: deliberately absent (Copilot counts via copilot.microsoft.com).
AI_ASSISTANT_HOSTS: dict[str, str] = {
    "chatgpt.com": "ChatGPT",
    "chat.openai.com": "ChatGPT",
    "perplexity.ai": "Perplexity",
    "claude.ai": "Claude",
    "gemini.google.com": "Gemini",
    "bard.google.com": "Gemini",
    "copilot.microsoft.com": "Copilot",
    "you.com": "You.com",
    "phind.com": "Phind",
    "kagi.com": "Kagi Assistant",
    "poe.com": "Poe",
    "deepseek.com": "DeepSeek",
    "chat.deepseek.com": "DeepSeek",
    "meta.ai": "Meta AI",
    "mistral.ai": "Le Chat",
    "chat.mistral.ai": "Le Chat",
}


def assistant_for(host: str | None) -> str | None:
    """The AI assistant a referer host belongs to, or None (not an AI referral)."""
    key = (host or "").strip().lower().rstrip(".")
    key = key.removeprefix("www.")
    return AI_ASSISTANT_HOSTS.get(key)

#: AI search/agent families from packages/bots/bots.json that the seeded
#: Postgres catalog does not carry yet: (operator, slug, display name, purpose).
#: Consulted only when the catalog has no entry for an event's family.
_SUPPLEMENT_DEFS = (
    ("Anthropic", "claude-user", "Claude-User", "ai_agent"),
    ("Perplexity", "perplexity-user", "Perplexity-User", "ai_agent"),
    ("DuckDuckGo", "duckassistbot", "DuckAssistBot", "ai_search"),
    ("Apple", "applebot", "Applebot", "ai_search"),
    ("Amazon", "amazonbot", "Amazonbot", "ai_search"),
    ("You.com", "youbot", "YouBot", "ai_search"),
    ("Meta", "meta-externalfetcher", "meta-externalfetcher", "ai_agent"),
    ("Mistral AI", "mistralai-user", "MistralAI-User", "ai_agent"),
)


def _operator_slug(operator: str) -> str:
    return "".join(c for c in operator.lower() if c.isalnum())


def _supplement_catalog() -> Catalog:
    catalog: Catalog = {}
    for operator, slug, name, purpose in _SUPPLEMENT_DEFS:
        entry = CatalogFamily(
            slug=slug, name=name, operator=operator, purpose=purpose, doc_url=None
        )
        catalog[slug] = entry
        catalog[f"{_operator_slug(operator)}:{slug}"] = entry
        catalog[f"{_operator_slug(operator)}:{name.lower()}"] = entry
    return catalog


SUPPLEMENT_CATALOG = _supplement_catalog()


def resolve_family(catalog: Catalog, family: str) -> CatalogFamily | None:
    """Catalog entry for an event family id; impersonators and raw tools never resolve.

    ``spoofed:openai:oai-searchbot`` would otherwise resolve through the
    operator:name fallback in :func:`_lookup` and be counted as the real crawler.
    """
    key = (family or "").strip().lower()
    if not key or key == "unknown" or key.startswith(("spoofed:", "raw:")):
        return None
    return _lookup(catalog, key) or _lookup(SUPPLEMENT_CATALOG, key)


def policy_for(policy_doc: dict, purpose: str, family_id: str) -> tuple[str, str]:
    """(source, action) the policy applies to the genuine (verified) crawler."""
    return explain_family(policy_doc, purpose, family_id)


def _hours_since(ts: datetime, now: datetime) -> float:
    return max(0.0, round((now - ts).total_seconds() / 3600, 1))


# --------------------------------------------------------------------------
# Pure builder (shared by live + demo)
# --------------------------------------------------------------------------

def build_visibility(
    range_key: str,
    win: Window,
    now: datetime,
    family_rows: list[dict],
    trend_rows: list[dict],
    route_rows: list[dict],
    catalog: Catalog,
    policy_doc: dict,
    referral_rows: list[dict] | None = None,
    referrals_note: str = REFERRALS_NOTE,
) -> dict:
    """Assemble the /visibility payload from ClickHouse-shaped rows.

    family_rows:   {family, c, routes, last_seen, verified_share}
    trend_rows:    {family, bucket, c}
    route_rows:    {route, family, c, last_seen}
    referral_rows: {bucket, host, visits} — visits already sample-weighted;
                   host '' (or any non-assistant host) = other visits, the
                   share denominator. None = referrals not available.
    """
    resolved: dict[str, CatalogFamily] = {}
    for row in family_rows:
        fam_id = str(row["family"])
        fam = resolve_family(catalog, fam_id)
        if fam is not None and fam.purpose in VISIBLE_PURPOSES:
            resolved[fam_id] = fam

    trends: dict[str, list[int]] = {}
    for row in trend_rows:
        fam_id = str(row["family"])
        if fam_id not in resolved:
            continue
        bucket = parse_ch_datetime(str(row["bucket"]))
        idx = (epoch_utc(bucket) - epoch_utc(win.start)) // win.step_s
        if not 0 <= idx < win.count:
            continue
        trends.setdefault(fam_id, [0] * win.count)[idx] += int(row["c"])

    families: list[dict] = []
    for row in family_rows:
        fam_id = str(row["family"])
        fam = resolved.get(fam_id)
        if fam is None:
            continue
        source, action = policy_for(policy_doc, fam.purpose, fam_id)
        families.append(
            {
                "id": fam_id,
                "operator": fam.operator,
                "name": fam.name,
                "purpose": fam.purpose,
                "requests": int(row["c"]),
                "routes": int(row["routes"]),
                "verifiedPct": round(float(row.get("verified_share") or 0) * 100, 1),
                "lastSeen": _iso(parse_ch_datetime(str(row["last_seen"]))),
                "trend": trends.get(fam_id, [0] * win.count),
                "action": action,
                "source": source,
            }
        )
    # AI families first (the point of the page), then search engines; busiest first.
    families.sort(key=lambda f: (f["purpose"] not in AI_PURPOSES, -f["requests"], f["id"]))

    # --- what AI reads --------------------------------------------------------
    per_route: dict[str, dict] = {}
    indexed_routes: set[str] = set()
    for row in route_rows:
        fam_id = str(row["family"])
        fam = resolved.get(fam_id)
        if fam is None or fam.purpose not in AI_PURPOSES:
            continue
        route = str(row["route"] or "/")
        count = int(row["c"])
        hours = _hours_since(parse_ch_datetime(str(row["last_seen"])), now)
        entry = per_route.setdefault(
            route, {"route": route, "requests": 0, "crawlers": {}, "freshestHours": None}
        )
        entry["requests"] += count
        crawler = entry["crawlers"].setdefault(
            fam_id, {"id": fam_id, "name": fam.name, "requests": 0, "hoursSince": hours}
        )
        crawler["requests"] += count
        crawler["hoursSince"] = min(crawler["hoursSince"], hours)
        if fam.purpose == "ai_search":
            indexed_routes.add(route)
            fresh = entry["freshestHours"]
            entry["freshestHours"] = hours if fresh is None else min(fresh, hours)
    routes = sorted(per_route.values(), key=lambda r: (-r["requests"], r["route"]))[:TOP_ROUTES]
    for entry in routes:
        entry["crawlers"] = sorted(
            entry["crawlers"].values(), key=lambda c: (-c["requests"], c["id"])
        )

    # --- blocked but valuable -------------------------------------------------
    blocked: dict[str, dict] = {}
    for fam in families:
        if fam["purpose"] in AI_PURPOSES and fam["action"] in WITHHOLDING_ACTIONS:
            blocked[fam["id"].lower()] = {
                "id": fam["id"],
                "name": fam["name"],
                "operator": fam["operator"],
                "purpose": fam["purpose"],
                "action": fam["action"],
                "source": fam["source"],
                "requestsPerDay": round(fam["requests"] / win.days),
            }
    # Explicit overrides withholding an AI family count even when it was not seen.
    for fam_id, action in (policy_doc.get("family_actions") or {}).items():
        fam = resolve_family(catalog, fam_id)
        if (
            fam is None
            or fam.purpose not in AI_PURPOSES
            or action not in WITHHOLDING_ACTIONS
            or fam_id.lower() in blocked
        ):
            continue
        blocked[fam_id.lower()] = {
            "id": fam_id,
            "name": fam.name,
            "operator": fam.operator,
            "purpose": fam.purpose,
            "action": action,
            "source": "family_override",
            "requestsPerDay": 0,
        }
    blocked_list = sorted(blocked.values(), key=lambda b: (-b["requestsPerDay"], b["id"]))

    ai = [f for f in families if f["purpose"] in AI_PURPOSES]
    referrals = None if referral_rows is None else build_referrals(win, referral_rows)
    body = {
        "range": range_key,
        "buckets": [_iso(b) for b in win.bucket_starts()],
        "totals": {
            "aiSearchRequests": sum(f["requests"] for f in ai if f["purpose"] == "ai_search"),
            "aiAgentRequests": sum(f["requests"] for f in ai if f["purpose"] == "ai_agent"),
            "crawlersSeen": len(ai),
            "routesIndexed": len(indexed_routes),
            "aiReferrals": None if referrals is None else sum(r["visits"] for r in referrals),
        },
        "families": families,
        "routes": routes,
        "blockedButValuable": blocked_list,
        "referrals": referrals,
    }
    if referrals is None:
        body["referralsNote"] = referrals_note
    return body


def _pct(part: int, whole: int) -> float:
    return round(part * 100 / whole, 2) if whole else 0.0


def build_referrals(win: Window, rows: list[dict]) -> list[dict]:
    """Per AI-assistant host: visits, share of all visits, and per-bucket trends.

    ``visits`` in each row is already scaled by ``sample_rate``. Rows whose
    host is not in :data:`AI_ASSISTANT_HOSTS` only feed the denominator.
    """
    totals = [0] * win.count
    per_host: dict[str, list[int]] = {}
    for row in rows:
        bucket = parse_ch_datetime(str(row["bucket"]))
        idx = (epoch_utc(bucket) - epoch_utc(win.start)) // win.step_s
        if not 0 <= idx < win.count:
            continue
        visits = int(row.get("visits") or 0)
        totals[idx] += visits
        host = str(row.get("host") or "").strip().lower().removeprefix("www.")
        if assistant_for(host) is not None:
            per_host.setdefault(host, [0] * win.count)[idx] += visits
    all_visits = sum(totals)
    out = [
        {
            "host": host,
            "assistant": assistant_for(host),
            "visits": sum(trend),
            "share": _pct(sum(trend), all_visits),
            "trend": trend,
            "shareTrend": [_pct(v, t) for v, t in zip(trend, totals, strict=True)],
        }
        for host, trend in per_host.items()
        if sum(trend) > 0
    ]
    out.sort(key=lambda r: (-r["visits"], r["host"]))
    return out


# --------------------------------------------------------------------------
# Live (ClickHouse)
# --------------------------------------------------------------------------

def _array_param(values: list[str]) -> str:
    """ClickHouse Array(String) literal for an HTTP query parameter."""
    escaped = (v.replace("\\", "\\\\").replace("'", "\\'") for v in values)
    return "[" + ",".join(f"'{v}'" for v in escaped) + "]"


async def visibility_live(
    ch: ClickHouse, site_id: str, range_key: str, catalog: Catalog, policy_doc: dict
) -> dict:
    now = utcnow()
    win = window_for(range_key, now=now)
    params = _window_params(site_id, win)
    family_rows = await ch.rows(
        # uniqExact(route) counts distinct routes: deliberately unweighted.
        f"SELECT family, {weighted()} AS c, uniqExact(route) AS routes, max(ts) AS last_seen, "
        f"{weighted_if('verified != 0')} / {weighted()} AS verified_share "
        f"FROM events WHERE {_WHERE} AND family != '' AND family != 'unknown' "
        "GROUP BY family FORMAT JSON",
        params,
    )
    visible = [
        str(r["family"])
        for r in family_rows
        if (fam := resolve_family(catalog, str(r["family"]))) is not None
        and fam.purpose in VISIBLE_PURPOSES
    ]
    trend_rows: list[dict] = []
    route_rows: list[dict] = []
    if visible:
        fam_params = {**params, "fams": _array_param(visible)}
        trend_rows = await ch.rows(
            f"SELECT family, toStartOfInterval(ts, INTERVAL {win.step_s} SECOND) AS bucket, "
            f"{weighted()} AS c FROM events WHERE {_WHERE} AND family IN {{fams:Array(String)}} "
            "GROUP BY family, bucket FORMAT JSON",
            fam_params,
        )
        route_rows = await ch.rows(
            f"SELECT route, family, {weighted()} AS c, max(ts) AS last_seen "
            f"FROM events WHERE {_WHERE} AND family IN {{fams:Array(String)}} "
            "GROUP BY route, family FORMAT JSON",
            fam_params,
        )
    referral_rows, note = await _referral_rows(ch, params, win)
    return build_visibility(
        range_key, win, now, family_rows, trend_rows, route_rows, catalog, policy_doc,
        referral_rows, note,
    )


#: ClickHouse error fragments that mean "the 002 columns are not there".
_MISSING_COLUMN_MARKERS = ("referer_host", "sample_rate", "UNKNOWN_IDENTIFIER", "Missing columns")


async def _referral_rows(
    ch: ClickHouse, params: dict[str, str], win: Window
) -> tuple[list[dict] | None, str]:
    """Sample-weighted visits per (bucket, AI host); '' host = every other visit.

    The denominator is every visit not attributed to a known crawler (family
    '' / 'unknown') plus every AI-referred visit. A failing query — typically
    an un-migrated table without referer_host/sample_rate — yields None and a
    note instead of an error.
    """
    hosts = sorted(AI_ASSISTANT_HOSTS)
    try:
        rows = await ch.rows(
            f"SELECT toStartOfInterval(ts, INTERVAL {win.step_s} SECOND) AS bucket, "
            "if(referer_host IN {hosts:Array(String)}, referer_host, '') AS host, "
            f"{weighted()} AS visits "
            f"FROM events WHERE {_WHERE} "
            "AND (family IN ('', 'unknown') OR referer_host IN {hosts:Array(String)}) "
            "GROUP BY bucket, host FORMAT JSON",
            {**params, "hosts": _array_param(hosts)},
        )
    except ClickHouseError as exc:
        missing = any(m in str(exc) for m in _MISSING_COLUMN_MARKERS)
        log.warning("visibility: referral query failed (%s)", "schema" if missing else exc)
        return None, REFERRALS_NOTE if missing else REFERRALS_UNAVAILABLE_NOTE
    return rows, REFERRALS_NOTE


# --------------------------------------------------------------------------
# Demo (no ClickHouse): synthetic rows through the same builder
# --------------------------------------------------------------------------

#: (family id, requests/day, verified share, minutes since last seen)
_DEMO_FAMILIES = (
    ("google:googlebot", 96_000, 0.996, 1),
    ("microsoft:bingbot", 31_000, 0.99, 2),
    ("openai:oai-searchbot", 7_400, 0.97, 4),
    ("perplexity:perplexitybot", 6_900, 0.95, 5),
    ("anthropic:claude-searchbot", 3_100, 0.96, 9),
    ("apple:applebot", 2_600, 0.98, 14),
    ("openai:chatgpt-user", 2_200, 0.93, 3),
    ("duckduckgo:duckassistbot", 900, 0.97, 38),
    ("anthropic:claude-user", 640, 0.94, 22),
    ("perplexity:perplexity-user", 410, 0.9, 51),
)

#: (route, relative weight, extra hours of staleness for AI search crawlers)
_DEMO_ROUTES = (
    ("/docs/*", 0.30, 0.0),
    ("/blog/*", 0.22, 1.5),
    ("/pricing", 0.12, 0.5),
    ("/", 0.10, 0.2),
    ("/changelog/*", 0.08, 6.0),
    ("/customers/*", 0.07, 18.0),
    ("/api/public/*", 0.06, 30.0),
    ("/sitemap.xml", 0.05, 2.0),
)

#: (host, visits/day) — demo only; flows through the live referral builder.
_DEMO_REFERRALS = (
    ("chatgpt.com", 410),
    ("perplexity.ai", 230),
    ("gemini.google.com", 120),
    ("claude.ai", 95),
    ("copilot.microsoft.com", 40),
)
#: Demo visits/day not referred by an AI assistant (the share denominator).
_DEMO_OTHER_VISITS = 18_000


def _demo_trend(rand: random.Random, total: int, points: int) -> list[int]:
    weights = [0.75 + rand.random() * 0.5 for _ in range(points)]
    scale = total / sum(weights)
    return [round(w * scale) for w in weights]


def visibility_demo(range_key: str, catalog: Catalog, policy_doc: dict) -> dict:
    now = utcnow().replace(microsecond=0)
    win = window_for(range_key, now=now)
    rand = random.Random(4207)
    family_rows: list[dict] = []
    trend_rows: list[dict] = []
    route_rows: list[dict] = []
    buckets = win.bucket_starts()
    for fam_id, per_day, verified, mins_ago in _DEMO_FAMILIES:
        total = max(1, round(per_day * win.days))
        last_seen = now - timedelta(minutes=mins_ago)
        trend = _demo_trend(rand, total, win.count)
        for bucket, c in zip(buckets, trend, strict=True):
            trend_rows.append({"family": fam_id, "bucket": format_ch_datetime(bucket), "c": c})
        is_search = fam_id.endswith(("searchbot", "perplexitybot", "applebot", "duckassistbot"))
        read = 0
        for route, weight, stale_h in _DEMO_ROUTES:
            share = weight * (0.7 + rand.random() * 0.6)
            c = round(total * share)
            if c == 0:
                continue
            read += 1
            lag = timedelta(hours=stale_h if is_search else stale_h / 3) + timedelta(
                minutes=mins_ago + rand.random() * 30
            )
            route_rows.append(
                {
                    "route": route,
                    "family": fam_id,
                    "c": c,
                    "last_seen": format_ch_datetime(min(now - lag, last_seen)),
                }
            )
        family_rows.append(
            {
                "family": fam_id,
                "c": total,
                "routes": read,
                "last_seen": format_ch_datetime(last_seen),
                "verified_share": verified,
            }
        )
    referral_rows: list[dict] = []
    for host, per_day in (*_DEMO_REFERRALS, ("", _DEMO_OTHER_VISITS)):
        visits = max(1, round(per_day * win.days))
        trend = _demo_trend(rand, visits, win.count)
        for bucket, c in zip(buckets, trend, strict=True):
            referral_rows.append({"bucket": format_ch_datetime(bucket), "host": host, "visits": c})
    body = build_visibility(
        range_key, win, now, family_rows, trend_rows, route_rows, catalog, policy_doc,
        referral_rows,
    )
    for ref in body["referrals"]:
        ref["demo"] = True
    body["demo"] = True
    return body
