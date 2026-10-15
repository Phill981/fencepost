"""Public, shareable per-site bot report: anonymized aggregates only.

A site owner/admin opts in by creating a share link (api/report.py). Anyone
holding the link can read ``GET /public/report/{token}`` — no auth — so this
module is the privacy boundary and the JSON it builds is a public contract.

PUBLIC DATA CONTRACT — the report contains exactly these fields:

- ``site``            first site domain (else site name), or "A Fencepost site"
                      when the owner hid it (``siteNameHidden: true``)
- ``range``           "7d" | "30d"
- ``from`` / ``to``   window dates (YYYY-MM-DD, UTC) and ``generatedAt`` (date)
- ``totalRequests``   all requests in the window, rounded to 2 significant figures
- ``automated``       share of requests that are not human
- ``classes``         share per traffic class, fixed order: human, verified
                      search, verified AI crawler, unverified automation, unknown
- ``families``        top 10 automated families by share OF AUTOMATED requests:
                      public catalog name + operator + purpose label only
- ``blocked``         share of requests Fencepost blocked
- ``impersonators``   share of requests from clients faking a known crawler's UA

Every share is ``{"pct": float | None, "text": str}``: one decimal at >= 1%,
``{"pct": None, "text": "<1%"}`` below 1% (never a small exact figure), and
``{"pct": 0.0, "text": "0%"}`` for none at all.

NEVER included (tests assert their absence): routes or paths, IPs or prefixes,
ASNs, countries, JA4/TLS fingerprints, user agents, exact counts of anything
(only the rounded total), policy contents or actions, site/org ids, the token.

Data source: ClickHouse only. A real token is never answered with demo data —
when ClickHouse is not configured or fails, the endpoint answers 503 and the
public page shows "report unavailable".
"""

import math
import secrets
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from fencepost_control.db import utcnow
from fencepost_control.services.classification import (
    HUMAN_SCORE_MAX,
    VERDICT_CLASSES,
    classify_event,
    is_automated,
)
from fencepost_control.services.clickhouse import (
    ClickHouse,
    Window,
    format_ch_datetime,
    weighted,
    window_for,
)
from fencepost_control.services.dashboard_stats import Catalog, _lookup

REPORT_RANGES = ("7d", "30d")
HIDDEN_SITE_LABEL = "A Fencepost site"
TOP_FAMILIES = 10

CLASS_LABELS = {
    "human": "Human",
    "verified_search": "Verified search",
    "verified_ai_crawler": "Verified AI crawler",
    "unverified_automation": "Unverified automation",
    "unknown": "Unknown",
}

PURPOSE_LABELS = {
    "search_engine": "Search engine",
    "ai_training": "AI training",
    "ai_search": "AI search",
    "ai_agent": "AI agent",
}

_NO_FAMILY = ("", "unknown", "-", "none")


# --------------------------------------------------------------------------
# Tokens
# --------------------------------------------------------------------------

def new_share_token() -> str:
    """32 random bytes, urlsafe base64 (43 chars). Only its sha256 is stored."""
    return secrets.token_urlsafe(32)


def looks_like_token(value: str) -> bool:
    """Cheap shape check before touching the DB (urlsafe alphabet, sane length)."""
    if not 32 <= len(value) <= 64:
        return False
    return all(c.isascii() and (c.isalnum() or c in "-_") for c in value)


# --------------------------------------------------------------------------
# Anonymizing formatters
# --------------------------------------------------------------------------

def round_sig(n: int | float, sig: int = 2) -> int:
    """Round a count to ``sig`` significant figures (12_345 → 12_000, 987 → 990)."""
    n = int(n)
    if n == 0:
        return 0
    digits = int(math.floor(math.log10(abs(n))))
    factor = 10 ** max(0, digits - sig + 1)
    return int(round(n / factor) * factor)


def share(part: int | float, whole: int | float) -> dict:
    """A public share: one decimal at >= 1%, bucketed to "<1%" below, "0%" at zero."""
    if whole <= 0 or part <= 0:
        return {"pct": 0.0, "text": "0%"}
    pct = part / whole * 100
    if pct < 1:
        return {"pct": None, "text": "<1%"}
    value = round(pct, 1)
    text = f"{value:g}%" if value != int(value) else f"{int(value)}%"
    return {"pct": value, "text": text}


def site_label(name: str, domains: list[str] | None, show_name: bool) -> str:
    if not show_name:
        return HIDDEN_SITE_LABEL
    first = next((d for d in (domains or []) if d), "")
    return first or name or HIDDEN_SITE_LABEL


# --------------------------------------------------------------------------
# Aggregation
# --------------------------------------------------------------------------

def _family_identity(family: str, catalog: Catalog) -> tuple[str, dict] | None:
    """(group key, public identity) for an automated family; None for no family."""
    fam = (family or "").strip().lower()
    if fam in _NO_FAMILY:
        return None
    entry = _lookup(catalog, fam)
    if entry is not None:
        return entry.slug, {
            "name": entry.name,
            "operator": entry.operator,
            "purpose": PURPOSE_LABELS.get(entry.purpose, "Automation"),
        }
    if fam.startswith("raw:"):
        tool = fam.split(":", 1)[1] or "tool"
        return fam, {"name": tool, "operator": "Unidentified", "purpose": "Raw tool"}
    name = fam.rsplit(":", 1)[-1]
    return fam, {"name": name, "operator": "Unknown", "purpose": "Unclassified automation"}


@dataclass
class Tally:
    """Exact, sample-weighted request counts behind one report.

    The public report only ever exposes these as rounded totals and bucketed
    shares (:func:`build_report`); the authenticated white-label client report
    (services/whitelabel.py) shows the agency its own exact figures.
    """

    total: int = 0
    blocked: int = 0
    impersonators: int = 0
    classes: dict[str, int] = field(default_factory=lambda: dict.fromkeys(VERDICT_CLASSES, 0))
    fam_counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    fam_meta: dict[str, dict] = field(default_factory=dict)

    @property
    def automated(self) -> int:
        return self.total - self.classes["human"]

    def ranked_families(self, limit: int = TOP_FAMILIES) -> list[tuple[dict, int]]:
        ranked = sorted(
            self.fam_counts.items(), key=lambda kv: (-kv[1], self.fam_meta[kv[0]]["name"])
        )
        return [(self.fam_meta[key], count) for key, count in ranked[:limit]]


def tally(rows: list[dict], catalog: Catalog) -> Tally:
    """Classify grouped event rows (``{family, verified, low_score, verdict, c}``)."""
    t = Tally()
    for row in rows:
        count = int(row.get("c") or 0)
        if count <= 0:
            continue
        family = str(row.get("family") or "")
        verified = bool(row.get("verified"))
        score = 0 if row.get("low_score") else HUMAN_SCORE_MAX
        lowered = family.strip().lower()
        spoofed = lowered.startswith("spoofed:")
        entry = None if spoofed else _lookup(catalog, lowered)
        cls = classify_event(family, verified, score, entry.purpose if entry else None)

        t.total += count
        t.classes[cls] += count
        if str(row.get("verdict") or "") == "block":
            t.blocked += count
        if spoofed:
            t.impersonators += count
            continue  # impersonators are not credited to the family they fake
        if not is_automated(cls):
            continue
        ident = _family_identity(family, catalog)
        if ident is None:
            continue
        key, meta = ident
        t.fam_counts[key] += count
        t.fam_meta.setdefault(key, meta)
    return t


def build_report(
    rows: list[dict],
    catalog: Catalog,
    *,
    site: str,
    site_hidden: bool,
    range_key: str,
    window_from: datetime,
    window_to: datetime,
    generated_at: datetime,
) -> dict:
    """Turn grouped event rows into the public report (see the module contract).

    ``rows``: ``{family, verified, low_score, verdict, c}`` slices, as
    :func:`fetch_rows` returns them.
    """
    t = tally(rows, catalog)
    automated = t.automated
    families = [{**meta, **share(count, automated)} for meta, count in t.ranked_families()]
    return {
        "site": site,
        "siteNameHidden": site_hidden,
        "range": range_key,
        "from": window_from.date().isoformat(),
        "to": window_to.date().isoformat(),
        "generatedAt": generated_at.date().isoformat(),
        "totalRequests": round_sig(t.total),
        "automated": share(automated, t.total),
        "classes": [
            {"class": cls, "label": CLASS_LABELS[cls], **share(t.classes[cls], t.total)}
            for cls in VERDICT_CLASSES
        ],
        "families": families,
        "blocked": share(t.blocked, t.total),
        "impersonators": share(t.impersonators, t.total),
    }


async def fetch_rows(ch: ClickHouse, site_id: str, range_key: str) -> tuple[list[dict], Window]:
    """One grouped query over the report window; returns (rows, window)."""
    win = window_for(range_key, now=utcnow())
    sql = (
        f"SELECT family, verified, score < {HUMAN_SCORE_MAX} AS low_score, verdict, "
        f"{weighted()} AS c FROM events "  # real requests, not event rows
        "WHERE site_id = {site:String} AND ts >= {from:DateTime} AND ts < {to:DateTime} "
        "GROUP BY family, verified, low_score, verdict FORMAT JSON"
    )
    rows = await ch.rows(
        sql,
        {"site": site_id, "from": format_ch_datetime(win.start), "to": format_ch_datetime(win.end)},
    )
    return rows, win


async def public_report(
    ch: ClickHouse,
    site_id: str,
    catalog: Catalog,
    *,
    range_key: str,
    site: str,
    site_hidden: bool,
) -> dict:
    rows, win = await fetch_rows(ch, site_id, range_key)
    now = utcnow()
    return build_report(
        rows,
        catalog,
        site=site,
        site_hidden=site_hidden,
        range_key=range_key,
        window_from=win.start,
        window_to=min(win.end, now),
        generated_at=now,
    )
