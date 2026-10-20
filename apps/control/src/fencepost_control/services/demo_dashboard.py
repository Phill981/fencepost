"""Deterministic demo payloads for the dashboard-compat API.

When FENCEPOST_CLICKHOUSE_URL is unset (or ClickHouse errors) every stats
endpoint serves these instead of failing, so the dashboard always renders.
The shapes mirror apps/dashboard/src/lib/api/mock.ts and metadata.ts exactly
(camelCase field names included); objects carry an extra ``"demo": true`` where
the TypeScript shape allows it. All values derive from fixed seeds + the
current bucket-aligned window, so repeated calls are stable within a bucket.
"""

import math
import random
from datetime import datetime, timedelta

from fencepost_control.db import utcnow
from fencepost_control.services.clickhouse import RANGE_BUCKETS, Window, window_for
from fencepost_control.services.plans import (
    OVERAGE_CENTS_PER_1M,
    PAY_PER_CRAWL_COMMISSION_PCT,
    PLANS,
    TRIAL_PLAN,
    entitlements,
    plan_out,
)
from fencepost_control.services.policy_compiler import compile_policy

VERDICTS = ("human", "verified_search", "verified_ai_crawler", "unverified_automation", "unknown")

VERDICT_SHARE = {
    "human": 0.62,
    "verified_search": 0.14,
    "verified_ai_crawler": 0.11,
    "unverified_automation": 0.09,
    "unknown": 0.04,
}

GROUP_VERDICT = {
    "search_engine": "verified_search",
    "ai_training": "verified_ai_crawler",
    "ai_search": "verified_ai_crawler",
    "ai_agent": "verified_ai_crawler",
    "unverified_automation": "unverified_automation",
    "unknown": "unknown",
}

def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat() + "Z"


def _rng(seed: int) -> random.Random:
    return random.Random(seed)


def range_days(range_key: str) -> float:
    count, step = RANGE_BUCKETS[range_key]
    return count * step / 86_400


def _trend(seed: int, base: float, points: int = 12) -> list[int]:
    rand = _rng(seed)
    out: list[int] = []
    level = base / points
    for _ in range(points):
        level = max(1.0, level * (0.86 + rand.random() * 0.3))
        out.append(round(level))
    return out


# --------------------------------------------------------------------------
# Sites / families
# --------------------------------------------------------------------------

def sites() -> list[dict]:
    return [
        {"id": "site_demo", "name": "demo-site", "domain": "demo.fencepost.dev"},
    ]


_FAMILY_DEFS = [
    # (id, name, operator, purpose, group, verified, verifiedPct, docsUrl, action,
    #  base requests, first seen days ago)
    ("fam_googlebot", "Googlebot", "Google", "search", "search_engine", True, 99.6,
     "https://developers.google.com/search/docs/crawling-indexing/googlebot",
     "allow", 96_000, 420),
    ("fam_gptbot", "GPTBot", "OpenAI", "training", "ai_training", True, 98.2,
     "https://platform.openai.com/docs/bots", "block", 41_200, 210),
    ("fam_claudebot", "ClaudeBot", "Anthropic", "training", "ai_training", True, 97.8,
     "https://support.anthropic.com/en/articles/8896518", "block", 28_400, 180),
    ("fam_perplexitybot", "PerplexityBot", "Perplexity", "search", "ai_search", True, 96.1,
     "https://docs.perplexity.ai/guides/bots", "limit", 17_800, 120),
    ("fam_bytespider", "Bytespider", "ByteDance", "training", "unverified_automation", False, 7.4,
     "https://www.bytedance.com", "tarpit", 22_600, 96),
    ("fam_amazonbot", "Amazonbot", "Amazon", "search", "search_engine", True, 95.3,
     "https://developer.amazon.com/amazonbot", "allow", 9_400, 300),
    ("fam_chatgpt_user", "ChatGPT-User", "OpenAI", "agent", "ai_agent", True, 97.2,
     "https://platform.openai.com/docs/bots", "allow", 6_100, 40),
    ("fam_claude_user", "Claude-User", "Anthropic", "agent", "ai_agent", True, 96.8,
     "https://support.anthropic.com/en/articles/8896518", "allow", 4_300, 33),
    ("fam_ccbot", "CCBot", "Common Crawl", "training", "ai_training", False, 38.5,
     "https://commoncrawl.org/ccbot", "limit", 7_600, 365),
    ("fam_scrapy", "scrapy/unlabelled", "Unknown", "training", "unverified_automation", False, 1.2,
     "https://scrapy.org", "tarpit", 12_900, 3),
]


def families(now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    out = []
    for i, d in enumerate(_FAMILY_DEFS):
        fid, name, operator, purpose, group, verified, vpct, docs, action, base, days_ago = d
        out.append(
            {
                "id": fid,
                "name": name,
                "operator": operator,
                "purpose": purpose,
                "group": group,
                "verified": verified,
                "verifiedPct": vpct,
                "docsUrl": docs,
                "requests": base,
                "trend": _trend(100 + i, base),
                "action": action,
                "firstSeen": _iso(now - timedelta(days=days_ago)),
            }
        )
    return out


def recent_families(now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    cutoff = _iso(now - timedelta(days=45))
    fams = [f for f in families(now) if f["firstSeen"] >= cutoff]
    return sorted(fams, key=lambda f: f["firstSeen"], reverse=True)


# --------------------------------------------------------------------------
# Classification series / overview
# --------------------------------------------------------------------------

def _series(range_key: str, periods_back: int, now: datetime | None = None) -> list[dict]:
    win = window_for(range_key, now=now, periods_back=periods_back)
    rand = _rng(7 + win.count + periods_back * 101)
    per_bucket = {"1h": 900, "24h": 4200}.get(range_key, 16_000)
    base = per_bucket * (1.0 if periods_back == 0 else 0.93)
    out: list[dict] = []
    for i, start in enumerate(win.bucket_starts()):
        swell = 1 + 0.35 * math.sin((i / win.count) * math.pi * 2)
        total = base * swell * (0.85 + rand.random() * 0.3)
        counts = {
            v: round(total * VERDICT_SHARE[v] * (0.8 + rand.random() * 0.4)) for v in VERDICTS
        }
        out.append({"ts": _iso(start), "counts": counts})
    return out


def classification_series(range_key: str, now: datetime | None = None) -> dict:
    return {
        "current": _series(range_key, 0, now),
        "previous": _series(range_key, 1, now),
        "demo": True,
    }


def verdict_series(range_key: str, now: datetime | None = None) -> list[dict]:
    return _series(range_key, 0, now)


def _snapshot(series: list[dict]) -> dict:
    requests = sum(sum(p["counts"].values()) for p in series)
    automated = sum(
        sum(c for v, c in p["counts"].items() if v != "human") for p in series
    )
    verified = sum(
        p["counts"]["verified_search"] + p["counts"]["verified_ai_crawler"] for p in series
    )
    blocked = round(automated * 0.31)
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


def overview_stats(range_key: str, now: datetime | None = None) -> dict:
    cur = _snapshot(_series(range_key, 0, now))
    prev = _snapshot(_series(range_key, 1, now))
    return {
        **cur,
        "previous": prev,
        "deltas": {k: _pct_change(cur[k], prev[k]) for k in cur},
        "demo": True,
    }


# --------------------------------------------------------------------------
# HTTP mix / routes / scores / SDK health
# --------------------------------------------------------------------------

def http_mix(range_key: str, now: datetime | None = None) -> dict:
    total = _snapshot(_series(range_key, 0, now))["requests"]

    def split(shares: list[tuple[str, float]]) -> list[tuple[str, int]]:
        assigned = 0
        out: list[tuple[str, int]] = []
        for i, (key, share) in enumerate(shares):
            if i == len(shares) - 1:
                out.append((key, total - assigned))
            else:
                n = round(total * share)
                assigned += n
                out.append((key, n))
        return out

    methods = split(
        [("PUT", 0.004), ("DELETE", 0.002), ("HEAD", 0.031), ("POST", 0.088), ("GET", 0.875)]
    )
    statuses = split([("5xx", 0.008), ("3xx", 0.064), ("4xx", 0.147), ("2xx", 0.781)])
    monitor = round(total * 0.63)
    return {
        "methods": sorted(
            ({"method": m, "requests": r} for m, r in methods),
            key=lambda x: -x["requests"],
        ),
        "statuses": sorted(
            ({"klass": k, "requests": r} for k, r in statuses), key=lambda x: x["klass"]
        ),
        "modes": {"monitor": monitor, "enforce": total - monitor},
        "demo": True,
    }


_ROUTE_MIX: dict[str, dict[str, float]] = {
    "/blog/*": {"human": 0.48, "verified_ai_crawler": 0.22, "unverified_automation": 0.14},
    "/docs/*": {"human": 0.42, "verified_ai_crawler": 0.28, "unverified_automation": 0.12},
    "/api/public/*": {"human": 0.1, "unverified_automation": 0.52, "unknown": 0.18},
    "/sitemap.xml": {"human": 0.02, "verified_search": 0.66, "verified_ai_crawler": 0.22},
}


def route_breakdowns(range_key: str, now: datetime | None = None) -> list[dict]:
    days = range_days(range_key)
    rand = _rng(313)
    out = []
    for r in observed_routes(now)[:7]:
        requests = round(r["requestsPerDay"] * days * (0.9 + rand.random() * 0.2))
        mix = {**VERDICT_SHARE, **_ROUTE_MIX.get(r["pattern"], {})}
        weight = sum(mix.get(v, 0) for v in VERDICTS)
        counts = {}
        assigned = 0
        for v in VERDICTS:
            counts[v] = round(requests * mix.get(v, 0) / weight)
            assigned += counts[v]
        counts["human"] += requests - assigned
        out.append({"pattern": r["pattern"], "requests": requests, "counts": counts})
    return sorted(out, key=lambda x: -x["requests"])


def score_distribution(range_key: str) -> list[dict]:
    days = range_days(range_key)
    rand = _rng(577)
    total = 9000 * days
    out = []
    for i in range(20):
        mid = i * 5 + 2.5
        human_hump = math.exp(-((mid - 8) ** 2) / (2 * 9**2))
        bot_hump = 0.38 * math.exp(-((mid - 88) ** 2) / (2 * 8**2))
        count = round(total * 0.06 * (human_hump + bot_hump + 0.015) * (0.85 + rand.random() * 0.3))
        out.append({"from": i * 5, "to": i * 5 + 5, "count": count})
    return out


def sdk_health(now: datetime | None = None) -> dict:
    now = now or utcnow()
    rand = _rng(1234)
    latency = []
    for i in range(24):
        p50 = round(0.34 + rand.random() * 0.14, 2)
        latency.append(
            {
                "ts": _iso(now - timedelta(hours=23 - i)),
                "p50": p50,
                "p99": round(p50 * 4.2 + rand.random() * 0.9, 2),
            }
        )
    last = latency[-1]
    return {
        "decisionP50Ms": last["p50"],
        "decisionP99Ms": last["p99"],
        "fastPathRatio": 0.968,
        "eventsSampled": 184_320,
        "latency": latency,
        "demo": True,
    }


# --------------------------------------------------------------------------
# Traffic
# --------------------------------------------------------------------------

_ROUTES = ("/blog/*", "/docs/*", "/api/public/*", "/pricing", "/")
_ASNS = {
    "Googlebot": "AS15169 Google",
    "GPTBot": "AS14618 Amazon (OpenAI)",
    "ClaudeBot": "AS16509 Amazon (Anthropic)",
    "PerplexityBot": "AS396982 Google Cloud",
    "Bytespider": "AS4134 ChinaNet",
    "Amazonbot": "AS16509 Amazon",
    "ChatGPT-User": "AS14618 Amazon (OpenAI)",
    "Claude-User": "AS16509 Amazon (Anthropic)",
    "CCBot": "AS14618 Amazon",
    "scrapy/unlabelled": "AS9009 M247",
}
_COUNTRIES = ("US", "US", "US", "DE", "SG", "CN", "NL", "IE")


def _signals(family: str, verified: bool, score: float, rand: random.Random) -> list[dict]:
    return [
        {"name": "user_agent", "value": f"{family}/2.1", "weight": 0.4},
        {
            "name": "ua_verified",
            "value": "rdns + ip-range match" if verified else "FAILED: ip outside published range",
            "weight": -0.3 if verified else 0.6,
        },
        {
            "name": "tls_fingerprint",
            "value": "known-crawler ja4" if verified else "golang/default ja4",
            "weight": -0.1 if verified else 0.3,
        },
        {
            "name": "req_rate",
            "value": f"{round(6 + rand.random() * 90)}/min from /24",
            "weight": 0.2,
        },
        {
            "name": "robots_txt_fetched",
            "value": "yes, 4h ago" if rand.random() > 0.3 else "no",
            "weight": -0.05,
        },
        {"name": "score", "value": f"{score:.2f}", "weight": 0},
    ]


def traffic(range_key: str, now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    fams = families(now)
    rand = _rng(42)
    count, step = RANGE_BUCKETS[range_key]
    window_s = count * step
    out = []
    for i in range(60):
        fam = fams[int(rand.random() * len(fams))]
        verdict = GROUP_VERDICT[fam["group"]]
        score = (
            0.05 + rand.random() * 0.2 if fam["verified"] else 0.55 + rand.random() * 0.42
        )
        monitor = fam["action"] != "allow" and rand.random() < 0.25
        route = _ROUTES[int(rand.random() * len(_ROUTES))]
        if fam["action"] == "allow":
            fired = f"Site default: {fam['group']} → allow"
        else:
            pat = _ROUTES[int(rand.random() * 3)]
            suffix = " (monitor)" if monitor else ""
            fired = f'Rule "{pat}": {fam["group"]} → {fam["action"]}{suffix}'
        out.append(
            {
                "id": f"req_demo_{i}_{int(rand.random() * 1e6):x}",
                "ts": _iso(now - timedelta(seconds=rand.random() * window_s)),
                "family": fam["name"],
                "verdict": verdict,
                "route": route,
                "asn": _ASNS.get(fam["name"], "AS0 Unknown"),
                "country": _COUNTRIES[int(rand.random() * len(_COUNTRIES))],
                "score": round(score, 2),
                "action": fam["action"],
                "monitor": monitor,
                "sparkline": _trend(500 + i, 400 + rand.random() * 2000, 16),
                "signals": _signals(fam["name"], fam["verified"], score, rand),
                "policyFired": fired,
            }
        )
    return sorted(out, key=lambda e: e["ts"], reverse=True)


# --------------------------------------------------------------------------
# Policy / routes / groups / SDK status
# --------------------------------------------------------------------------

def policy(site_id: str) -> dict:
    """A compiled baseline policy (version 0 = never saved from the dashboard)."""
    return compile_policy(
        site_id,
        0,
        {
            "default_mode": "monitor",
            "default_actions": {"ai_training": "block", "ai_search": "limit"},
            "routes": [
                {"pattern": "/blog/*", "mode": "enforce", "actions": {"ai_training": "block"}}
            ],
            "allowlist": [],
        },
    )


def observed_routes(now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    rand = _rng(77)
    patterns = (
        "/blog/*", "/docs/*", "/api/public/*", "/pricing", "/",
        "/changelog/*", "/customers/*", "/api/v2/search", "/sitemap.xml",
    )
    return [
        {
            "pattern": p,
            "requestsPerDay": round(42_000 / (i + 1) + rand.random() * 900),
            "lastSeen": _iso(now - timedelta(seconds=rand.random() * 3600)),
        }
        for i, p in enumerate(patterns)
    ]


def group_volumes(now: datetime | None = None) -> dict:
    volumes = {
        "search_engine": 0,
        "ai_training": 0,
        "ai_search": 0,
        "ai_agent": 0,
        "unverified_automation": 0,
        "unknown": 2400,
    }
    for f in families(now):
        volumes[f["group"]] += f["requests"]
    return volumes


def sdk_status(now: datetime | None = None) -> dict:
    now = now or utcnow()
    return {
        "heartbeat": "ok",
        "lastSeen": _iso(now - timedelta(seconds=42)),
        "sdkVersion": "0.4.2",
        "fastPathVersion": 1,
        "siteKey": "fp_test_demo_000000000000",
        "demo": True,
    }


# --------------------------------------------------------------------------
# Alerts / billing / org
# --------------------------------------------------------------------------

def alert_rules() -> list[dict]:
    """Shape of api/dashboard_alerts.py ``GET /alerts/rules`` (no real site behind it)."""

    def rule(rid, kind, label, threshold, value, enabled, system, dests):
        return {
            "id": rid, "kind": kind, "label": label, "threshold": threshold,
            "thresholdValue": value, "enabled": enabled, "system": system,
            "destinations": dests, "apiDestinations": 0, "createdAt": None,
        }

    return [
        rule("al_new_family", "new_family", "New family seen",
             "a bot family was added to or updated in the catalog in the last 24 h",
             None, True, False, ["dst_slack", "dst_email"]),
        rule("al_spike", "spike", "Traffic spike",
             "last full hour's decisions > 3× the trailing 24 h hourly average",
             3.0, True, False, ["dst_slack"]),
        rule("al_blockrate", "block_rate_change", "Block-rate change",
             "last hour's block rate > 2× the trailing 24 h rate (and above 5%)",
             None, False, False, ["dst_email"]),
        rule("sys_low_confidence", "low_confidence", "Low-confidence traffic",
             "≥ 50 unsure-band (score 20–60) requests/hour from one family on one enforced "
             "route", None, True, True, []),
        rule("sys_weekly_digest", "weekly_digest", "Weekly digest",
             "every Monday: last week's numbers", None, True, True, []),
        rule("sys_anomaly", "anomaly", "Traffic anomaly",
             "a route or family deviates from its 14-day baseline (robust z ≥ 4 and ≥ 30 "
             "requests/hour)", None, True, True, []),
        rule("sys_content_theft", "content_theft", "Fresh content scraped fast",
             "a page first seen in the last 48 h is fetched within 15 min by ≥ 3 automated "
             "families or ≥ 2 unverified networks", None, True, True, []),
    ]


def alert_destinations() -> list[dict]:
    return [
        {"id": "dst_slack", "kind": "slack", "target": "hooks.slack.com/services/…demo",
         "label": "#fencepost-alerts", "enabled": True, "createdAt": None, "rules": 2},
        {"id": "dst_email", "kind": "email", "target": "ops@demo.fencepost.dev",
         "label": None, "enabled": True, "createdAt": None, "rules": 2},
    ]


def alert_events(now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    return [
        {
            "id": "ev_1",
            "ts": _iso(now - timedelta(hours=2)),
            "kind": "new_family",
            "ruleId": "al_new_family",
            "message": 'New family "scrapy/unlabelled" first seen on /api/public/* (AS9009, NL)',
            "delivered": ["slack:hooks.slack.com/services/…demo", "email:ops@demo.fencepost.dev"],
        },
        {
            "id": "ev_2",
            "ts": _iso(now - timedelta(hours=26)),
            "kind": "spike",
            "ruleId": "al_spike",
            "message": "Bytespider at 4.1× baseline on /blog/* for 22 min (tarpit applied)",
            "delivered": ["slack:hooks.slack.com/services/…demo"],
        },
    ]


def billing(now: datetime | None = None) -> dict:
    now = now or utcnow()
    trial_end = now + timedelta(days=9)
    spec = PLANS[TRIAL_PLAN]
    return {
        "plan": TRIAL_PLAN.capitalize(),
        "planId": TRIAL_PLAN,
        "pricePerMonthUsd": spec.price_eur,
        "priceFrom": spec.price_from,
        "currency": "EUR",
        "includedRequests": spec.included_decisions,
        "usedRequests": 1_064_000,
        "overageCents": 0,
        "overagePer1mCents": OVERAGE_CENTS_PER_1M,
        "commissionPct": PAY_PER_CRAWL_COMMISSION_PCT,
        "features": entitlements(TRIAL_PLAN),
        "trialPlan": TRIAL_PLAN,
        "spendCapUsd": 250,
        "spendCapCents": 25_000,
        "trialDaysLeft": 9,
        "trialEndsAt": _iso(trial_end),
        "graceUntil": None,
        "sitesSuspended": False,
        "subscription": None,
        "invoices": [
            {
                "id": "in_demo_1",
                "number": "DEMO-0001",
                "date": (now - timedelta(days=30)).date().isoformat(),
                "amountUsd": spec.price_eur,
                "amountCents": spec.price_eur * 100,
                "status": "paid",
                "url": None,
            }
        ],
        "portalUrl": "",
        "plans": [
            {
                "id": name,
                "name": p["name"],
                "priceEur": p["price_eur"],
                "priceFrom": p["price_from"],
                "maxSites": p["max_sites"],
                "includedDecisions": p["included_requests"],
                "features": p["features"],
            }
            for name, p in ((n, plan_out(n)) for n in PLANS)
        ],
        "canManage": False,
        "manageReason": "Demo data: there is no real org behind this dashboard.",
        "hasBillingAccount": False,
        "testMode": True,
        "demo": True,
    }


def members() -> list[dict]:
    return [
        {"id": "u_1", "name": "Demo Owner", "email": "owner@example.com", "role": "owner",
         "you": False},
    ]


def api_tokens() -> list[dict]:
    return []


def org_settings() -> dict:
    return {"orgName": "Demo Org", "dataRegion": "eu-central", "retentionDays": 30, "demo": True}


# --------------------------------------------------------------------------
# Metadata: geo / ASN / JA4 (shapes from metadata.ts)
# --------------------------------------------------------------------------

_GEO_DEFS = [
    ("US", "United States", 182_000, 34, "Googlebot"),
    ("DE", "Germany", 54_000, 63, "GPTBot"),
    ("CN", "China", 41_000, 88, "Bytespider"),
    ("SG", "Singapore", 33_000, 79, "scrapy/unlabelled"),
    ("NL", "Netherlands", 28_000, 74, "ClaudeBot"),
    ("FR", "France", 21_000, 41, "ClaudeBot"),
    ("GB", "United Kingdom", 19_000, 37, "Googlebot"),
    ("IN", "India", 14_000, 56, "GPTBot"),
    ("BR", "Brazil", 9_800, 44, "Amazonbot"),
    ("IE", "Ireland", 8_600, 68, "CCBot"),
]


def geo_rows(range_key: str) -> list[dict]:
    days = range_days(range_key)
    rand = _rng(4101)
    rows = []
    for code, name, per_day, auto_pct, top in _GEO_DEFS:
        jitter = 0.92 + rand.random() * 0.16
        rows.append(
            {
                "code": code,
                "name": name,
                "requests": max(1, round(per_day * days * jitter)),
                "automatedPct": round(min(99, auto_pct * (0.96 + rand.random() * 0.08)), 1),
                "topFamily": top,
            }
        )
    total = sum(r["requests"] for r in rows) / 0.93
    for r in rows:
        r["sharePct"] = round(r["requests"] / total * 100, 1)
    return sorted(rows, key=lambda r: -r["requests"])


_ASN_DEFS = [
    ("AS14618", "Amazon.com", "datacenter", 72_000, 94, "GPTBot"),
    ("AS15169", "Google", "datacenter", 64_000, 97, "Googlebot"),
    ("AS16509", "Amazon", "datacenter", 58_000, 91, "ClaudeBot"),
    ("AS8075", "Microsoft", "datacenter", 31_000, 89, "GPTBot"),
    ("AS24940", "Hetzner Online", "datacenter", 26_000, 96, "scrapy/unlabelled"),
    ("AS4134", "Chinanet", "datacenter", 24_000, 93, "Bytespider"),
    ("AS7922", "Comcast", "residential", 21_000, 8, "ChatGPT-User"),
    ("AS13335", "Cloudflare", "datacenter", 18_000, 71, "PerplexityBot"),
    ("AS3320", "Deutsche Telekom", "residential", 15_000, 11, "Claude-User"),
    ("AS9009", "M247 Europe", "datacenter", 12_000, 98, "scrapy/unlabelled"),
]


def asn_rows(range_key: str) -> list[dict]:
    days = range_days(range_key)
    rand = _rng(4202)
    rows = []
    for i, (asn, org, typ, per_day, auto_pct, top) in enumerate(_ASN_DEFS):
        jitter = 0.92 + rand.random() * 0.16
        requests = max(1, round(per_day * days * jitter))
        rows.append(
            {
                "asn": asn,
                "org": org,
                "type": typ,
                "requests": requests,
                "automatedPct": round(min(99, auto_pct * (0.96 + rand.random() * 0.08)), 1),
                "topFamily": top,
                "trend": _trend(4300 + i, requests, 16),
            }
        )
    return sorted(rows, key=lambda r: -r["requests"])


_JA4_DEFS = [
    ("t13d1516h2_8daaf6152771_02713d6af862", 96_000, 4, 2, (0.91, 0.07, 0.02)),
    ("t13d1715h2_5b57614c22b0_93c746dc12af", 54_000, 2, 1, (0.88, 0.10, 0.02)),
    ("t13d1517h2_5b57614c22b0_3d5424432f57", 38_000, 3, 2, (0.72, 0.21, 0.07)),
    ("t12d1413h1_c866b44c5a26_e3b0cb8ad9e3", 31_000, 14, 4, (0.06, 0.22, 0.72)),
    ("t13d1908h2_0d8feac7bc37_7395dae3b2f3", 22_000, 9, 3, (0.11, 0.31, 0.58)),
    ("t13d1414h2_a09f3c656075_14788d8d241b", 14_000, 1, 1, (0.64, 0.28, 0.08)),
    ("t12d0908h1_e3b0c44298fc_d41d8cd98f00", 9_000, 5, 2, (0.09, 0.40, 0.51)),
    ("t13d1516h2_02713d6af862_8daaf6152771", 6_200, 1, 1, (0.83, 0.12, 0.05)),
]


def ja4_rows(range_key: str) -> list[dict]:
    days = range_days(range_key)
    rand = _rng(4404)
    rows = []
    for ja4, per_day, uas, fams, mix in _JA4_DEFS:
        jitter = 0.92 + rand.random() * 0.16
        requests = max(3, round(per_day * days * jitter))
        allow = round(requests * mix[0])
        limit = round(requests * mix[1])
        rows.append(
            {
                "ja4": ja4,
                "requests": requests,
                "distinctUserAgents": uas,
                "distinctFamilies": fams,
                "verdicts": {"allow": allow, "limit": limit, "block": requests - allow - limit},
            }
        )
    return sorted(rows, key=lambda r: -r["requests"])


__all__ = [
    "Window",
    "alert_destinations",
    "alert_events",
    "alert_rules",
    "api_tokens",
    "asn_rows",
    "billing",
    "classification_series",
    "families",
    "geo_rows",
    "group_volumes",
    "http_mix",
    "ja4_rows",
    "members",
    "observed_routes",
    "org_settings",
    "overview_stats",
    "policy",
    "recent_families",
    "route_breakdowns",
    "score_distribution",
    "sdk_health",
    "sdk_status",
    "sites",
    "traffic",
    "verdict_series",
]
