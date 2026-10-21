"""Render one email: subject + plain text + HTML from the Jinja2 templates."""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from fencepost_control.config import Settings
from fencepost_control.emails import fmt
from fencepost_control.services.legal import company_override

TEMPLATE_DIR = Path(__file__).parent / "templates"

#: Sent because the recipient did something (signed in, was invited, pays).
TRANSACTIONAL = frozenset(
    {
        "magic_link",
        "signup_confirmation",
        "member_invite",
        "payment_failed",
        "trial_ending",
        "invoice_paid",
        "test_email",
        # A material change to the terms or the privacy policy (services/broadcast.py).
        "legal_update",
        # An owner required two-factor for the org (services/org_mfa.py).
        "org_mfa_required",
        # Settings → Email address (services/email_change.py).
        "email_change_verify",
        "email_change_notice",
        "email_change_taken",
        # Too many wrong second-factor codes (api/mfa.py).
        "mfa_locked",
    }
)
#: Sent on a schedule or a trigger; these carry the manage-notifications link.
NOTIFICATION = frozenset(
    {"weekly_digest", "alert", "low_confidence", "anomaly", "content_theft"}
)
TEMPLATES = TRANSACTIONAL | NOTIFICATION
#: Every template exists once per language (tests/test_email_templates.py).
LOCALES = ("en", "de")

# Light values of apps/dashboard/src/lib/styles/tokens.css; the dark set is in
# templates/_layout.html (prefers-color-scheme), where clients honour it.
BRAND = {
    "bg": "#f6f4ef",
    "panel": "#edeae2",
    "inset": "#ffffff",
    "ink": "#2b2b2b",
    "ink2": "#5a5a57",
    "rule": "#d9d5cc",
    "accent": "#6b7f6a",
    "warn": "#a66a2c",
    "block": "#8a3b3b",
    "on_accent": "#ffffff",
    "font": "-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif",
    "mono": "ui-monospace, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace",
}


@dataclass(frozen=True)
class RenderedEmail:
    name: str
    subject: str
    text: str
    html: str
    locale: str = "en"


@lru_cache(maxsize=4)
def environment(html: bool, locale: str = "en") -> Environment:
    # Per-language templates first (templates/<locale>/), then the shared
    # base layouts and macros at the top level.
    env = Environment(
        loader=FileSystemLoader([TEMPLATE_DIR / locale, TEMPLATE_DIR]),
        autoescape=html,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["num"] = lambda v, decimals=0: fmt.number(v, locale, decimals)
    env.filters["pct"] = lambda v, decimals=1: fmt.percent(v, locale, decimals)
    env.filters["signed"] = lambda v, decimals=1: fmt.signed(v, locale, decimals)
    return env


def company(settings: Settings) -> dict[str, str]:
    """The Impressum block of the footer (placeholders until the operator fills them).

    The company profile edited in the admin panel wins field by field;
    FENCEPOST_COMPANY_* is the fallback (services/legal.company_override).
    """
    c = company_override()
    out = {
        "name": settings.company_name,
        "legal_form": settings.company_legal_form,
        "address": settings.company_address,
        "register": settings.company_register,
        "vat_id": settings.company_vat_id,
        "email": settings.company_email,
    }
    if c.get("name"):
        out["name"] = c["name"]
    if c.get("legalForm"):
        out["legal_form"] = c["legalForm"]
    if all(c.get(k) for k in ("street", "postalCode", "city")):
        country = c.get("country") or "Österreich"
        out["address"] = f"{c['street']}, {c['postalCode']} {c['city']}, {country}"
    if c.get("registerNumber") and c.get("registerCourt"):
        out["register"] = f"{c['registerNumber']}, {c['registerCourt']}"
    if c.get("vatId"):
        out["vat_id"] = c["vatId"]
    if c.get("email"):
        out["email"] = c["email"]
    return out


def site_url(settings: Settings) -> str:
    return settings.public_site_url


def render_email(
    name: str, settings: Settings, locale: str = "en", **context: Any
) -> RenderedEmail:
    """Render ``name`` in ``locale`` (``en`` | ``de``; anything else falls back to English)."""
    if name not in TEMPLATES:
        raise KeyError(f"unknown email template {name!r}")
    locale = locale if locale in LOCALES else "en"
    dash = settings.dashboard_url.rstrip("/")
    site = site_url(settings)
    ctx: dict[str, Any] = {
        "brand": BRAND,
        "company": company(settings),
        "dashboard_url": dash,
        "imprint_url": f"{site}/legal/imprint?lang={locale}",
        "privacy_url": f"{site}/legal/privacy?lang={locale}",
        "notification": name in NOTIFICATION,
        "manage_url": f"{dash}/settings#notifications",
        "preheader": "",
        "locale": locale,
        **context,
    }
    text_tmpl = environment(False, locale).get_template(f"{name}.txt")
    # Subject and preheader are the text template's own `subject` / `preheader`
    # blocks (the layout never renders them), so each email keeps them with its body.
    def block(name: str) -> str:
        # ASCII whitespace only: the no-break spaces of German numbers stay.
        text = "".join(text_tmpl.blocks[name](text_tmpl.new_context(ctx)))
        return re.sub(r"[ \t\r\n]+", " ", text).strip()

    subject = block("subject")
    ctx["subject"] = subject
    # The inbox preview line: the caller's, else the template's `preheader` block.
    if not ctx["preheader"] and "preheader" in text_tmpl.blocks:
        ctx["preheader"] = block("preheader")
    text = text_tmpl.render(ctx).strip() + "\n"
    html = environment(True, locale).get_template(f"{name}.html").render(ctx).strip() + "\n"
    return RenderedEmail(name=name, subject=subject, text=text, html=html, locale=locale)
