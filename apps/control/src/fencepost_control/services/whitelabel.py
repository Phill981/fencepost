"""White-label client reports for agencies: branding rules + the printable HTML.

Branding (one ``org_branding`` row per org, models.OrgBranding)
----------------------------------------------------------------
- ``displayName``  <= 80 chars, single line; falls back to the org name.
- ``logoUrl``      URL only for the MVP (no uploads): ``https://`` with a host,
                   no credentials, no whitespace/quotes, <= 500 chars. It is the
                   ONLY external asset the report loads (CSP ``img-src https:``),
                   sent with ``referrerpolicy="no-referrer"``.
- ``accentColor``  ``#rgb`` / ``#rrggbb`` (stored lowercase ``#rrggbb``). It
                   colours headings and bars on the report's white page, so it
                   MUST reach WCAG 3:1 (non-text / large-text) against white.
                   Contrast against the dark dashboard background (#111827) is
                   reported as a warning only — the report itself is never dark.
- ``footerText``   <= 140 chars, single line.
- ``hideBadge``    removes "Powered by Fencepost"; only allowed on the scale
                   plan (services/billing.py PLANS). Re-checked at render time,
                   so a downgrade brings the badge back without a data change.

Client report (``GET /api/v1/whitelabel/report``)
-------------------------------------------------
Per-site sections built from the SAME sample-weighted aggregates as the public
report (services/report.py ``tally`` / ``build_report``: same classification,
same bucketed shares, same top-family ranking). Because it is authenticated,
org-scoped and the agency's own data, it deliberately contains MORE than the
public report:

- exact (sample-weighted) request totals: all, automated, blocked, impersonators,
  and exact requests per traffic class and per top family;
- the site's real name/domain regardless of any public-share "hide name";
- the top routes by automated requests (route, requests, automated, share).

It never contains IPs, prefixes, ASNs, countries, fingerprints, user agents,
policy contents, or any other org's sites. ClickHouse is queried twice for the
whole report (rows + routes, ``site_id IN``), never per site. No ClickHouse →
503; a document sent to a customer never shows demo numbers.
"""

import base64
import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from html import escape
from urllib.parse import urlsplit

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
)
from fencepost_control.services.dashboard_stats import Catalog, _lookup
from fencepost_control.services.plans import plan_allows, required_plan
from fencepost_control.services.portfolio import _array_param
from fencepost_control.services.report import build_report, share, tally
from fencepost_control.services.report_render import CLASS_COLORS

#: White-label reports (and hiding the "Powered by Fencepost" badge) are the
#: `white_label` feature of services/plans.py: Agency and up.
BADGE_REMOVAL_PLAN = required_plan("white_label")

DISPLAY_NAME_MAX = 80
LOGO_URL_MAX = 500
FOOTER_MAX = 140
MIN_CONTRAST = 3.0
WHITE = "#ffffff"
DARK = "#111827"
DEFAULT_ACCENT = "#2563eb"
MAX_REPORT_SITES = 50
TOP_ROUTES = 10

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})\Z")
_BAD_URL_CHARS = re.compile(r"[\s\"'<>\\`{}|^]")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class BrandingError(ValueError):
    """Invalid branding; ``errors`` maps field (camelCase) → message."""

    def __init__(self, errors: dict[str, str]):
        super().__init__("; ".join(f"{k}: {v}" for k, v in errors.items()))
        self.errors = errors


class PlanRequired(PermissionError):
    pass


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def normalize_hex(value: str) -> str:
    v = value.strip()
    if not _HEX.match(v):
        raise ValueError("Use a hex colour like #2563eb")
    v = v.lower()
    if len(v) == 4:
        v = "#" + "".join(c * 2 for c in v[1:])
    return v


def _luminance(hex_color: str) -> float:
    rgb = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast_ratio(a: str, b: str) -> float:
    """WCAG 2 contrast ratio between two ``#rrggbb`` colours (1.0 – 21.0)."""
    la, lb = _luminance(normalize_hex(a)), _luminance(normalize_hex(b))
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def validate_logo_url(value: str) -> str:
    v = value.strip()
    if len(v) > LOGO_URL_MAX:
        raise ValueError(f"At most {LOGO_URL_MAX} characters")
    if _BAD_URL_CHARS.search(v) or _CONTROL.search(v):
        raise ValueError("The URL contains characters that are not allowed")
    parts = urlsplit(v)
    if parts.scheme.lower() != "https":
        raise ValueError("The logo must be an https:// URL")
    if not parts.hostname or parts.username or parts.password:
        raise ValueError("The logo URL needs a host and no credentials")
    return v


def _single_line(value: str, limit: int) -> str:
    v = value.strip()
    if _CONTROL.search(v):
        raise ValueError("Use a single line of plain text")
    if len(v) > limit:
        raise ValueError(f"At most {limit} characters")
    return v


def can_hide_badge(plan: str) -> bool:
    return plan_allows(plan, "white_label")


@dataclass(frozen=True)
class Branding:
    display_name: str | None = None
    logo_url: str | None = None
    accent_color: str | None = None
    footer_text: str | None = None
    hide_badge: bool = False


def validate_branding(raw: dict, plan: str) -> Branding:
    """Validate a camelCase PUT body; raises BrandingError / PlanRequired."""
    errors: dict[str, str] = {}
    out: dict = {}

    def opt(key: str, fn) -> str | None:
        value = raw.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        try:
            return fn(str(value))
        except ValueError as exc:
            errors[key] = str(exc)
            return None

    out["display_name"] = opt("displayName", lambda v: _single_line(v, DISPLAY_NAME_MAX))
    out["logo_url"] = opt("logoUrl", validate_logo_url)
    out["footer_text"] = opt("footerText", lambda v: _single_line(v, FOOTER_MAX))

    def accent(v: str) -> str:
        color = normalize_hex(v)
        ratio = contrast_ratio(color, WHITE)
        if ratio < MIN_CONTRAST:
            raise ValueError(
                f"Too light on the report's white page ({ratio}:1); needs at least "
                f"{MIN_CONTRAST:g}:1 — pick a darker shade"
            )
        return color

    out["accent_color"] = opt("accentColor", accent)
    if errors:
        raise BrandingError(errors)
    hide = bool(raw.get("hideBadge", False))
    if hide and not can_hide_badge(plan):
        raise PlanRequired(
            f"Removing the Fencepost badge requires the {BADGE_REMOVAL_PLAN.capitalize()} plan"
        )
    return Branding(**out, hide_badge=hide)


def contrast_info(accent: str | None) -> dict:
    color = accent or DEFAULT_ACCENT
    on_white = contrast_ratio(color, WHITE)
    on_dark = contrast_ratio(color, DARK)
    warnings = []
    if on_dark < MIN_CONTRAST:
        warnings.append(
            f"Low contrast on dark backgrounds ({on_dark}:1). Fine for the printed report, "
            "but the colour may be hard to see in dark-mode previews."
        )
    return {"color": color, "onWhite": on_white, "onDark": on_dark,
            "minimum": MIN_CONTRAST, "warnings": warnings}


def branding_out(b: Branding, plan: str, org_name: str) -> dict:
    return {
        "displayName": b.display_name,
        "logoUrl": b.logo_url,
        "accentColor": b.accent_color,
        "footerText": b.footer_text,
        "hideBadge": b.hide_badge,
        "orgName": org_name,
        "plan": plan,
        "canHideBadge": can_hide_badge(plan),
        "effective": {
            "displayName": b.display_name or org_name,
            "accentColor": b.accent_color or DEFAULT_ACCENT,
            "showBadge": show_badge(b, plan),
        },
        "contrast": contrast_info(b.accent_color),
        "limits": {"displayName": DISPLAY_NAME_MAX, "logoUrl": LOGO_URL_MAX,
                   "footerText": FOOTER_MAX},
    }


def show_badge(b: Branding, plan: str) -> bool:
    return not (b.hide_badge and can_hide_badge(plan))


# --------------------------------------------------------------------------
# Data (two ClickHouse queries for the whole report)
# --------------------------------------------------------------------------

_WHERE = "site_id IN {sites:Array(String)} AND ts >= {from:DateTime} AND ts < {to:DateTime}"


@dataclass(frozen=True)
class ReportSite:
    id: str
    name: str
    domains: list[str]


async def fetch_report_rows(
    ch: ClickHouse, site_ids: list[str], win: Window
) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    def params(ids: list[str]) -> dict[str, str]:
        return {"sites": _array_param(ids), "from": format_ch_datetime(win.start),
                "to": format_ch_datetime(win.end)}

    # rows_for: per data region when the sites span regions (RegionalClickHouse).
    rows = await ch.rows_for(
        site_ids,
        f"SELECT site_id, family, verified, score < {HUMAN_SCORE_MAX} AS low_score, verdict, "
        f"{weighted()} AS c FROM events WHERE {_WHERE} "  # real requests, not rows
        "GROUP BY site_id, family, verified, low_score, verdict FORMAT JSON",
        params,
    )
    routes = await ch.rows_for(
        site_ids,
        f"SELECT site_id, route, family, verified, score < {HUMAN_SCORE_MAX} AS low_score, "
        f"{weighted()} AS c FROM events WHERE {_WHERE} "
        "GROUP BY site_id, route, family, verified, low_score FORMAT JSON",
        params,
    )
    by_site: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_site[str(r.get("site_id"))].append(r)
    routes_by_site: dict[str, list[dict]] = defaultdict(list)
    for r in routes:
        routes_by_site[str(r.get("site_id"))].append(r)
    return by_site, routes_by_site


def top_routes(rows: list[dict], catalog: Catalog, limit: int = TOP_ROUTES) -> list[dict]:
    per: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for row in rows:
        count = int(row.get("c") or 0)
        if count <= 0:
            continue
        family = str(row.get("family") or "")
        lowered = family.strip().lower()
        entry = None if lowered.startswith("spoofed:") else _lookup(catalog, lowered)
        score = 0 if row.get("low_score") else HUMAN_SCORE_MAX
        cls = classify_event(family, bool(row.get("verified")), score,
                             entry.purpose if entry else None)
        acc = per[str(row.get("route") or "/")]
        acc[0] += count
        if is_automated(cls):
            acc[1] += count
    ranked = sorted(per.items(), key=lambda kv: (-kv[1][1], -kv[1][0], kv[0]))[:limit]
    return [
        {"route": route, "requests": total, "automated": auto, "share": share(auto, total)}
        for route, (total, auto) in ranked
    ]


def site_section(
    site: ReportSite,
    rows: list[dict],
    route_rows: list[dict],
    catalog: Catalog,
    *,
    range_key: str,
    win_from: datetime,
    win_to: datetime,
    now: datetime,
) -> dict:
    label = next((d for d in site.domains if d), "") or site.name
    public = build_report(rows, catalog, site=label, site_hidden=False, range_key=range_key,
                          window_from=win_from, window_to=win_to, generated_at=now)
    t = tally(rows, catalog)
    return {
        "id": site.id,
        "name": site.name,
        "label": label,
        "public": public,
        "exact": {
            "total": t.total,
            "automated": t.automated,
            "blocked": t.blocked,
            "impersonators": t.impersonators,
            "classes": {cls: t.classes[cls] for cls in VERDICT_CLASSES},
            "families": [count for _, count in t.ranked_families()],
        },
        "routes": top_routes(route_rows, catalog),
    }


# --------------------------------------------------------------------------
# HTML
# --------------------------------------------------------------------------

_PRINT_SCRIPT = (
    "document.getElementById('print').addEventListener('click',function(){window.print()});"
)
_PRINT_HASH = base64.b64encode(hashlib.sha256(_PRINT_SCRIPT.encode()).digest()).decode()
#: Self-contained: inline styles, one hashed inline script, https images only.
REPORT_CSP = (
    "default-src 'none'; img-src https:; style-src 'unsafe-inline'; "
    f"script-src 'sha256-{_PRINT_HASH}'; base-uri 'none'; form-action 'none'"
)


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _n(v: int) -> str:
    return f"{int(v):,}"


def _date(d: datetime) -> str:
    return f"{d.day} {d.strftime('%b')} {d.year}"


def _bar(classes: list[dict]) -> str:
    segs = []
    for c in classes:
        w = 0.5 if c["pct"] is None else float(c["pct"])
        if w <= 0:
            continue
        segs.append(
            f'<span style="width:{w:.1f}%;background:{CLASS_COLORS[c["class"]]}" '
            f'title="{_e(c["label"])} {_e(c["text"])}"></span>'
        )
    return f'<div class="bar">{"".join(segs)}</div>'


def _site_html(sec: dict) -> str:
    p, x = sec["public"], sec["exact"]
    stats = [
        ("Requests", _n(x["total"]), ""),
        ("Automated", _n(x["automated"]), p["automated"]["text"]),
        ("Blocked", _n(x["blocked"]), p["blocked"]["text"]),
        ("Impersonators", _n(x["impersonators"]), p["impersonators"]["text"]),
    ]
    stat_html = "".join(
        f'<div class="stat"><dt>{_e(k)}</dt><dd>{_e(v)}</dd>'
        f'{f"<small>{_e(s)}</small>" if s else ""}</div>'
        for k, v, s in stats
    )
    class_rows = "".join(
        f'<tr><td><i style="background:{CLASS_COLORS[c["class"]]}"></i>{_e(c["label"])}</td>'
        f'<td class="num">{_n(x["classes"][c["class"]])}</td>'
        f'<td class="num">{_e(c["text"])}</td></tr>'
        for c in p["classes"]
    )
    fam_rows = "".join(
        f'<tr><td>{_e(f["name"])}</td><td>{_e(f["operator"])}</td><td>{_e(f["purpose"])}</td>'
        f'<td class="num">{_n(count)}</td><td class="num">{_e(f["text"])}</td></tr>'
        for f, count in zip(p["families"], x["families"], strict=False)
    ) or '<tr><td colspan="5" class="muted">No automated traffic in this period.</td></tr>'
    route_rows = "".join(
        f'<tr><td class="mono">{_e(r["route"])}</td><td class="num">{_n(r["requests"])}</td>'
        f'<td class="num">{_n(r["automated"])}</td>'
        f'<td class="num">{_e(r["share"]["text"])}</td></tr>'
        for r in sec["routes"]
    ) or '<tr><td colspan="4" class="muted">No requests in this period.</td></tr>'
    return (
        f'<section class="site" data-site="{_e(sec["id"])}">'
        f'<h2>{_e(sec["label"])}</h2>'
        + (f'<p class="muted">{_e(sec["name"])}</p>' if sec["name"] != sec["label"] else "")
        + f'<p class="headline"><b>{_e(p["automated"]["text"])}</b> of requests were automated</p>'
        f'<dl class="stats">{stat_html}</dl>'
        f'<h3>Traffic by class</h3>{_bar(p["classes"])}'
        '<table><thead><tr><th>Class</th><th class="num">Requests</th>'
        f'<th class="num">Share</th></tr></thead><tbody>{class_rows}</tbody></table>'
        '<h3>Top bot families</h3>'
        '<table><thead><tr><th>Family</th><th>Operator</th><th>Purpose</th>'
        '<th class="num">Requests</th><th class="num">Of automated</th></tr></thead>'
        f'<tbody>{fam_rows}</tbody></table>'
        '<h3>Most crawled pages</h3>'
        '<table><thead><tr><th>Route</th><th class="num">Requests</th>'
        '<th class="num">Automated</th><th class="num">Automated share</th></tr></thead>'
        f'<tbody>{route_rows}</tbody></table>'
        "</section>"
    )


def _summary_html(sections: list[dict]) -> str:
    if len(sections) < 2:
        return ""
    total = sum(s["exact"]["total"] for s in sections)
    auto = sum(s["exact"]["automated"] for s in sections)
    blocked = sum(s["exact"]["blocked"] for s in sections)
    rows = "".join(
        f'<tr><td>{_e(s["label"])}</td><td class="num">{_n(s["exact"]["total"])}</td>'
        f'<td class="num">{_e(s["public"]["automated"]["text"])}</td>'
        f'<td class="num">{_e(s["public"]["blocked"]["text"])}</td></tr>'
        for s in sections
    )
    return (
        '<section class="summary"><h2>All sites</h2>'
        f'<p class="headline"><b>{_e(share(auto, total)["text"])}</b> of '
        f"{_n(total)} requests across {len(sections)} sites were automated; "
        f"{_e(share(blocked, total)['text'])} were blocked.</p>"
        '<table><thead><tr><th>Site</th><th class="num">Requests</th>'
        '<th class="num">Automated</th><th class="num">Blocked</th></tr></thead>'
        f"<tbody>{rows}</tbody></table></section>"
    )


_CSS = """
:root{--accent:%(accent)s;--ink:#111827;--ink2:#4b5563;--rule:#e5e7eb}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:var(--ink);
font:14px/1.5 Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:860px;margin:0 auto;padding:32px 16px 48px}
header.brand{display:flex;align-items:center;gap:16px;padding-bottom:16px;
border-bottom:3px solid var(--accent)}
header.brand img{max-height:48px;max-width:200px;object-fit:contain}
header.brand h1{font-size:22px;margin:0}
header.brand p{margin:2px 0 0;color:var(--ink2)}
.tools{margin-left:auto}
.tools button{font:inherit;padding:6px 12px;border:1px solid var(--accent);color:var(--accent);
background:#fff;border-radius:6px;cursor:pointer}
h2{font-size:20px;margin:32px 0 4px;color:var(--accent);overflow-wrap:anywhere}
h3{font-size:14px;margin:20px 0 8px;text-transform:uppercase;letter-spacing:.04em;
color:var(--ink2)}
.headline{font-size:16px;margin:8px 0 12px}
.headline b{font-size:28px;color:var(--accent)}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:0}
.stat{border:1px solid var(--rule);border-radius:8px;padding:10px 12px}
.stat dt{font-size:12px;color:var(--ink2)}.stat dd{margin:2px 0 0;font-size:20px;font-weight:600}
.stat small{color:var(--ink2)}
.bar{display:flex;height:14px;border-radius:7px;overflow:hidden;background:var(--rule);
margin-bottom:8px}
.bar span{display:block;height:100%%}
table{width:100%%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--rule);vertical-align:top}
th{font-weight:600;color:var(--ink2)}
td i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.mono{font-family:"JetBrains Mono",ui-monospace,monospace;overflow-wrap:anywhere}
.muted{color:var(--ink2)}
footer{margin-top:40px;padding-top:12px;border-top:1px solid var(--rule);color:var(--ink2);
font-size:12px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
.badge{color:var(--ink2);text-decoration:none}
.note{font-size:12px;color:var(--ink2);margin-top:24px}
@media (max-width:640px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}}
@page{size:A4;margin:14mm}
@media print{
.tools{display:none}
main{padding:0;max-width:none}
*{-webkit-print-color-adjust:exact;print-color-adjust:exact}
.site{break-before:page}.summary+.site{break-before:page}
header.brand+.site{break-before:auto}
table,tr,.stats{break-inside:avoid}
}
"""


def render_client_report(
    *,
    branding: Branding,
    org_name: str,
    plan: str,
    sections: list[dict],
    range_key: str,
    win_from: datetime,
    win_to: datetime,
    now: datetime,
) -> str:
    name = branding.display_name or org_name
    accent = branding.accent_color or DEFAULT_ACCENT
    period = f"{_date(win_from)} – {_date(win_to)}"
    title = f"Bot traffic report — {name} — {period}"
    logo = (
        f'<img src="{_e(branding.logo_url)}" alt="{_e(name)}" referrerpolicy="no-referrer">'
        if branding.logo_url
        else ""
    )
    badge = (
        '<span class="badge" data-badge="fencepost">Powered by Fencepost</span>'
        if show_badge(branding, plan)
        else ""
    )
    footer_text = _e(branding.footer_text) if branding.footer_text else ""
    range_label = "Last 30 days" if range_key == "30d" else "Last 7 days"
    body = "".join(_site_html(s) for s in sections)
    return (
        "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="{_e(REPORT_CSP)}">'
        '<meta name="robots" content="noindex, nofollow">'
        '<meta name="referrer" content="no-referrer">'
        f"<title>{_e(title)}</title>"
        f"<style>{_CSS % {'accent': accent}}</style></head><body><main>"
        f'<header class="brand">{logo}<div><h1>{_e(name)}</h1>'
        f"<p>Bot traffic report · {_e(range_label)} · {_e(period)}</p></div>"
        '<div class="tools"><button id="print" type="button">Print / Save as PDF</button>'
        "</div></header>"
        f"{_summary_html(sections)}{body}"
        '<p class="note">Confidential: exact request counts and page paths for the sites '
        "above. Requests are sample-weighted totals; shares under 1% show as “&lt;1%”. "
        "Impersonators send a known crawler’s user agent but fail its operator "
        f"verification. Generated {_e(_date(now))}.</p>"
        f'<footer><span class="footer-text">{footer_text}</span>{badge}</footer>'
        f"</main><script>{_PRINT_SCRIPT}</script></body></html>\n"
    )


def unavailable_report_html() -> str:
    return (
        "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<title>Report unavailable</title></head><body style=\"font:16px system-ui;"
        "max-width:40rem;margin:4rem auto;padding:0 16px\"><h1>Report unavailable</h1>"
        "<p>Live statistics are unavailable right now, and a client report never shows "
        "demo numbers. Please try again in a minute.</p></body></html>\n"
    )


__all__ = [
    "BrandingError",
    "Branding",
    "PlanRequired",
    "ReportSite",
    "branding_out",
    "contrast_ratio",
    "fetch_report_rows",
    "render_client_report",
    "site_section",
    "validate_branding",
]
