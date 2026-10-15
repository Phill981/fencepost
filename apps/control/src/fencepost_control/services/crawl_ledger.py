"""Pay-per-crawl (beta) ledger: what verified AI crawlers would be billed.

The decision API answers a ``charge`` policy action with HTTP 402 + a
``crawler-price`` header, or lets a verified crawler through when it declared
``crawler-max-price`` >= price (Cloudflare's pay-per-crawl header convention;
see services/decide/README.md). Every such decision is written by decide to
the ClickHouse ``crawl_ledger`` table (infra/clickhouse/004_crawl_ledger.sql)
— the SDK events cannot carry it: today's SDKs report a 402 as a plain block.

NOTHING IS SETTLED. "charged" means "would be billed"; there is no payment
provider, no invoice and no payout in the beta.

Aggregation is sample-weighted like every other request count
(:func:`~fencepost_control.services.clickhouse.weighted`); ledger rows are
written unsampled (sample_rate 1), so this is the same as counting rows but
stays correct if decide ever samples them. Revenue is computed as
Σ weighted requests × price over (family, outcome, price) groups, in integer
micro-dollars, so no float error accumulates in SQL.

Live and demo share one pure builder (:func:`build_monetize`); the demo is the
same code path fed synthetic ledger-shaped rows and is flagged ``demo: true``.
"""

import logging
from collections.abc import Iterable
from typing import Any

from fencepost_control.services.clickhouse import ClickHouse, ClickHouseError, weighted, window_for
from fencepost_control.services.dashboard_stats import Catalog, _lookup, _window_params

log = logging.getLogger(__name__)

LEDGER_TABLE = "crawl_ledger"
CURRENCY = "USD"

#: Ledger outcomes (crawl_ledger.outcome) → perFamily field.
OUTCOME_FIELDS = {
    "charged": "charged",
    "payment_required": "declined402",
    "would_charge": "wouldCharge",
    "unverified": "unverified",
}

#: The wire convention decide implements (shown on the dashboard).
PROTOCOL = {
    "status": 402,
    "priceHeader": "crawler-price",
    "maxPriceHeader": "crawler-max-price",
    "exactPriceHeader": "crawler-exact-price",
    "chargedHeader": "crawler-charged",
    "format": "USD 0.01",
    "convention": "Cloudflare pay per crawl (no IETF standard yet)",
}

BETA_NOTE = (
    "Pay-per-crawl is in beta: settlement is not live. Earnings shown are what "
    "would be billed — no money moves."
)
MISSING_TABLE_NOTE = (
    "The crawl_ledger table is missing in ClickHouse: apply "
    "infra/clickhouse/004_crawl_ledger.sql. Showing demo numbers."
)

_WHERE = "site_id = {site:String} AND ts >= {from:DateTime} AND ts < {to:DateTime}"


# --------------------------------------------------------------------------
# Pricing (from the compiled policy)
# --------------------------------------------------------------------------

def pricing_from_policy(policy_doc: dict[str, Any] | None) -> dict[str, Any]:
    """Summarise where the policy charges and at what price.

    Price resolution mirrors decide: route prices[group] > charge.prices[group]
    > charge.default_price_usd.
    """
    doc = policy_doc or {}
    charge = doc.get("charge") or {}
    default_price = charge.get("default_price_usd")
    group_prices: dict[str, float] = dict(charge.get("prices") or {})
    site_mode = doc.get("default_mode", "monitor")

    def price_for(group: str | None, route_prices: dict | None = None) -> float | None:
        if group and route_prices and group in route_prices:
            return route_prices[group]
        if group and group in group_prices:
            return group_prices[group]
        return default_price

    rules: list[dict[str, Any]] = []
    for group, action in (doc.get("default_actions") or {}).items():
        if action == "charge":
            rules.append({"scope": "default", "target": group, "group": group,
                          "priceUsd": price_for(group), "mode": site_mode})
    for route in doc.get("routes") or []:
        for group, action in (route.get("actions") or {}).items():
            if action == "charge":
                rules.append({
                    "scope": "route", "target": route.get("pattern"), "group": group,
                    "priceUsd": price_for(group, route.get("prices")),
                    "mode": route.get("mode") or site_mode,
                })
    for family, action in (doc.get("family_actions") or {}).items():
        if action == "charge":
            rules.append({"scope": "family", "target": family, "group": None,
                          "priceUsd": default_price, "mode": site_mode})
    return {
        "enabled": bool(rules),
        "currency": CURRENCY,
        "defaultPriceUsd": default_price,
        "prices": group_prices,
        "fallback": charge.get("fallback", "block"),
        "mode": site_mode,
        "rules": rules,
    }


# --------------------------------------------------------------------------
# Aggregation
# --------------------------------------------------------------------------

def _usd(micros: float) -> float:
    return round(micros / 1e6, 6)


def build_monetize(
    rows: Iterable[dict[str, Any]],
    policy_doc: dict[str, Any] | None,
    catalog: Catalog,
    range_key: str,
    demo: bool = False,
    note: str | None = None,
) -> dict[str, Any]:
    """Pivot (family, outcome, price_micros, requests) rows into the view."""
    fams: dict[str, dict[str, Any]] = {}
    for row in rows:
        family = str(row.get("family") or "unknown")
        outcome = str(row.get("outcome") or "")
        field = OUTCOME_FIELDS.get(outcome)
        if field is None:
            continue
        n = int(row.get("requests") or 0)
        price = int(row.get("price_micros") or 0)
        f = fams.get(family)
        if f is None:
            entry = _lookup(catalog, family)
            f = fams[family] = {
                "family": family,
                "name": entry.name if entry else family,
                "operator": entry.operator if entry else (family.split(":", 1)[0] or "unknown"),
                "group": str(row.get("family_group") or (entry.purpose if entry else "")),
                "verified": False,
                "requests": 0, "charged": 0, "wouldCharge": 0, "declined402": 0, "unverified": 0,
                "_rev": 0, "_would": 0, "_asked": 0,
            }
        f[field] += n
        f["requests"] += n
        if outcome != "unverified":
            f["verified"] = True  # decide only prices a verified identity
        if outcome == "charged":
            f["_rev"] += n * price
        elif outcome == "would_charge":
            f["_would"] += n * price
        elif outcome == "payment_required":
            f["_asked"] += n * price

    per_family = []
    for f in fams.values():
        f["revenueUsd"] = _usd(f.pop("_rev"))
        f["wouldRevenueUsd"] = _usd(f.pop("_would"))
        f["declinedUsd"] = _usd(f.pop("_asked"))
        per_family.append(f)
    per_family.sort(key=lambda f: (-f["revenueUsd"], -f["wouldRevenueUsd"], -f["requests"],
                                   f["family"]))

    def total(key: str) -> Any:
        return sum(f[key] for f in per_family)

    totals = {
        "requests": total("requests"),
        "charged": total("charged"),
        "wouldCharge": total("wouldCharge"),
        "declined402": total("declined402"),
        "unverified": total("unverified"),
        "revenueUsd": round(total("revenueUsd"), 6),
        "wouldRevenueUsd": round(total("wouldRevenueUsd"), 6),
        "declinedUsd": round(total("declinedUsd"), 6),
        "families": sum(1 for f in per_family if f["verified"]),
    }
    payable = totals["charged"] + totals["declined402"]
    totals["acceptRate"] = round(totals["charged"] / payable, 4) if payable else None

    out: dict[str, Any] = {
        "range": range_key,
        "beta": True,
        "settlement": "not_live",
        "betaNote": BETA_NOTE,
        "currency": CURRENCY,
        "pricing": pricing_from_policy(policy_doc),
        "protocol": PROTOCOL,
        "perFamily": per_family,
        "totals": totals,
    }
    if demo:
        out["demo"] = True
    if note:
        out["note"] = note
    return out


async def ledger_rows(ch: ClickHouse, site_id: str, range_key: str) -> list[dict]:
    win = window_for(range_key)
    sql = (
        f"SELECT family, outcome, price_micros, any(family_group) AS family_group, "
        f"{weighted()} AS requests "
        f"FROM {LEDGER_TABLE} WHERE {_WHERE} "
        "GROUP BY family, outcome, price_micros FORMAT JSON"
    )
    return await ch.rows(sql, _window_params(site_id, win))


def _missing_table(exc: ClickHouseError) -> bool:
    body = exc.body or str(exc)
    return LEDGER_TABLE in body and ("UNKNOWN_TABLE" in body or "Code: 60." in body)


async def monetize_view(
    ch: ClickHouse | None,
    site_id: str,
    range_key: str,
    catalog: Catalog,
    policy_doc: dict[str, Any] | None,
) -> dict[str, Any]:
    """Live ledger view; demo (flagged) when ClickHouse is absent or fails."""
    if ch is not None:
        try:
            rows = await ledger_rows(ch, site_id, range_key)
            return build_monetize(rows, policy_doc, catalog, range_key)
        except ClickHouseError as exc:
            if _missing_table(exc):
                log.warning("crawl_ledger table missing; serving demo ledger")
                return monetize_demo(range_key, catalog, policy_doc, note=MISSING_TABLE_NOTE)
            log.warning("crawl ledger query failed; serving demo ledger", exc_info=True)
        except Exception:  # never 500: the page is a beta preview
            log.warning("crawl ledger build failed; serving demo ledger", exc_info=True)
    return monetize_demo(range_key, catalog, policy_doc)


# --------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------

#: (family, group, per-day charged, per-day 402, per-day would-charge, price micros)
_DEMO_FAMILIES: tuple[tuple[str, str, int, int, int, int], ...] = (
    ("openai:gptbot", "ai_training", 1840, 3120, 0, 2_000),
    ("anthropic:claudebot", "ai_training", 960, 1410, 0, 2_000),
    ("perplexity:perplexitybot", "ai_search", 0, 0, 2240, 1_000),
    ("common-crawl:ccbot", "ai_training", 0, 2650, 0, 2_000),
    ("openai:chatgpt-user", "ai_agent", 310, 120, 0, 5_000),
)
_DEMO_UNVERIFIED = ("spoofed:openai:gptbot", "unverified_automation", 780)

_RANGE_DAYS = {"1h": 1 / 24, "24h": 1.0, "7d": 7.0, "30d": 30.0}


def monetize_demo(
    range_key: str,
    catalog: Catalog,
    policy_doc: dict[str, Any] | None,
    note: str | None = None,
) -> dict[str, Any]:
    days = _RANGE_DAYS.get(range_key, 1.0)
    rows: list[dict[str, Any]] = []
    for family, group, charged, asked, would, price in _DEMO_FAMILIES:
        for outcome, per_day in (("charged", charged), ("payment_required", asked),
                                 ("would_charge", would)):
            n = round(per_day * days)
            if n:
                rows.append({"family": family, "outcome": outcome, "price_micros": price,
                             "family_group": group, "requests": n})
    fam, group, per_day = _DEMO_UNVERIFIED
    rows.append({"family": fam, "outcome": "unverified", "price_micros": 2_000,
                 "family_group": group, "requests": round(per_day * days)})
    return build_monetize(rows, policy_doc, catalog, range_key, demo=True, note=note)
