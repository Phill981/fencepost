"""Render one email: subject + plain text + HTML from the Jinja2 templates."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from fencepost_control.config import Settings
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
        # Settings → Email address (services/email_change.py). English only for
        # now: TODO(i18n) render in the recipient's locale once that lands.
        "email_change_verify",
        "email_change_notice",
        "email_change_taken",
    }
)
#: Sent on a schedule or a trigger; these carry the manage-notifications link.
NOTIFICATION = frozenset(
    {"weekly_digest", "alert", "low_confidence", "anomaly", "content_theft"}
)
TEMPLATES = TRANSACTIONAL | NOTIFICATION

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


@lru_cache(maxsize=2)
def environment(html: bool) -> Environment:
    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=html,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["num"] = lambda v: f"{v:,}"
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


def render_email(name: str, settings: Settings, **context: Any) -> RenderedEmail:
    if name not in TEMPLATES:
        raise KeyError(f"unknown email template {name!r}")
    dash = settings.dashboard_url.rstrip("/")
    site = site_url(settings)
    ctx: dict[str, Any] = {
        "brand": BRAND,
        "company": company(settings),
        "dashboard_url": dash,
        "imprint_url": f"{site}/legal/imprint",
        "privacy_url": f"{site}/legal/privacy",
        "notification": name in NOTIFICATION,
        "manage_url": f"{dash}/settings#notifications",
        "preheader": "",
        **context,
    }
    text_tmpl = environment(False).get_template(f"{name}.txt")
    # The subject is the text template's own `subject` block (the layout never
    # renders it), so each email keeps subject and body in one file.
    subject = " ".join("".join(text_tmpl.blocks["subject"](text_tmpl.new_context(ctx))).split())
    ctx["subject"] = subject
    text = text_tmpl.render(ctx).strip() + "\n"
    html = environment(True).get_template(f"{name}.html").render(ctx).strip() + "\n"
    return RenderedEmail(name=name, subject=subject, text=text, html=html)
