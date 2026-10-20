"""Builders for the emails whose call sites have no domain module of their own.

Auth, invites, rule alerts and billing compose here; the digest, low-confidence,
anomaly and content-theft emails compose in their services modules. Every
builder is pure (settings + plain values in, :class:`RenderedEmail` out), so
the preview CLI renders exactly what the call sites send.
"""

from datetime import datetime
from typing import Any

from fencepost_control.config import Settings
from fencepost_control.emails.render import RenderedEmail, render_email
from fencepost_control.services.billing import PLANS

ROLE_TEXT = {
    "owner": "full control, including billing and deleting the organisation.",
    "admin": "manages sites, keys, members and management tokens.",
    "member": "can view and work with the organisation's sites.",
}

ALERT_TITLES = {
    "new_family": "New bot family in the catalog",
    "spike": "Traffic spike",
    "block_rate": "Block-rate jump",
}

_ALERT_EXPLANATION = {
    "new_family": (
        "The bot catalog gained or updated these families in the last 24 hours. "
        "Your policy decides what happens to them; check the Bots screen if one "
        "needs its own action."
    ),
    "spike": (
        "Fires when the latest full hour has more decisions than the rule's "
        "threshold times the trailing 24-hour hourly average."
    ),
    "block_rate": (
        "Fires when the latest hour's block rate is above 5% and above the rule's "
        "threshold times the trailing 24-hour block rate."
    ),
}


def _date(value: datetime) -> str:
    return value.strftime("%Y-%m-%d")


def _datetime(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M")


def money(cents: int | None, currency: str | None = "eur") -> str | None:
    if cents is None:
        return None
    code = (currency or "eur").upper()
    amount = f"{cents / 100:,.2f}"
    return f"€{amount}" if code == "EUR" else f"{amount} {code}"


def _sites(n: int | None) -> str:
    if n is None:
        return "unlimited sites"
    return f"{n} site" if n == 1 else f"{n} sites"


def magic_link_email(
    settings: Settings,
    email: str,
    link: str,
    new_user: bool = False,
    first_name: str | None = None,
    already_registered: bool = False,
) -> RenderedEmail:
    """Sign-in link; sign-up wording when opening it creates the account."""
    minutes = settings.magic_link_max_age // 60
    if new_user:
        return render_email(
            "signup_confirmation",
            settings,
            email=email,
            link=link,
            minutes=minutes,
            first_name=first_name,
            trial_days=settings.trial_days,
            trial_plan="Growth",
            preheader=f"Confirm your email to start a {settings.trial_days}-day trial.",
        )
    return render_email(
        "magic_link",
        settings,
        email=email,
        link=link,
        minutes=minutes,
        already_registered=already_registered,
        preheader=f"Your sign-in link, valid for {minutes} minutes.",
    )


def email_change_verify_email(
    settings: Settings, old_email: str, new_email: str, link: str, minutes: int
) -> RenderedEmail:
    """To the NEW address: confirm it (services/email_change.py)."""
    return render_email(
        "email_change_verify",
        settings,
        old_email=old_email,
        new_email=new_email,
        link=link,
        minutes=minutes,
        preheader=f"Confirm {new_email} within {minutes} minutes.",
    )


def email_change_notice_email(
    settings: Settings, old_email: str, new_email: str, changed_at: datetime
) -> RenderedEmail:
    """To the OLD address once the change is done."""
    return render_email(
        "email_change_notice",
        settings,
        old_email=old_email,
        new_email=new_email,
        changed_at=_datetime(changed_at),
        preheader=f"Your account now signs in with {new_email}.",
    )


def email_change_taken_email(settings: Settings, new_email: str) -> RenderedEmail:
    """To the requested address when it already has an account (nothing changes)."""
    return render_email(
        "email_change_taken",
        settings,
        new_email=new_email,
        sign_in_url=f"{settings.dashboard_url.rstrip('/')}/login",
        preheader="Nothing was changed.",
    )


def setup_check_email(settings: Settings, email: str, sender: str, stream: str, sent_at: datetime):
    """The setup check sent by ``fencepost-control emails send-test``."""
    return render_email(
        "test_email",
        settings,
        email=email,
        sender=sender,
        stream=stream,
        sent_at=_datetime(sent_at),
        preheader="Your Fencepost email setup works.",
    )


def member_invite_email(
    settings: Settings,
    email: str,
    org_name: str,
    inviter: str,
    role: str,
    accept_url: str | None = None,
    valid_days: int = 7,
) -> RenderedEmail:
    return render_email(
        "member_invite",
        settings,
        email=email,
        org_name=org_name,
        inviter=inviter if "@" in inviter else "An administrator",
        role=role,
        role_text=ROLE_TEXT.get(role, ""),
        sign_in_url=settings.dashboard_url.rstrip("/"),
        accept_url=accept_url,
        valid_days=valid_days,
        preheader=f"Join {org_name} on Fencepost.",
    )


def _alert_facts(kind: str, payload: dict[str, Any]) -> list[tuple[str, str]]:
    if kind == "new_family":
        return [("families", ", ".join(payload.get("families") or []))]
    if kind == "spike":
        return [
            ("last hour", f"{payload.get('decisions', 0):,} decisions"),
            ("trailing avg", f"{payload.get('trailing_avg', 0):,.0f} decisions/hour"),
        ]
    if kind == "block_rate":
        return [
            ("last hour", f"{payload.get('block_rate', 0):.1%} blocked"),
            ("trailing 24h", f"{payload.get('trailing_rate', 0):.1%} blocked"),
        ]
    return [(key, str(value)) for key, value in payload.items()]


def alert_email(
    settings: Settings,
    kind: str,
    site_name: str,
    message: str,
    payload: dict[str, Any] | None = None,
    fired_at: datetime | None = None,
) -> RenderedEmail:
    """A rule alert (new_family / spike / block_rate) for one email destination."""
    payload = payload or {}
    dash = settings.dashboard_url.rstrip("/")
    title = ALERT_TITLES.get(kind, kind.replace("_", " ").capitalize())
    facts = _alert_facts(kind, payload)
    if fired_at is not None:
        facts.append(("evaluated", f"{_datetime(fired_at)} UTC"))
    if kind == "new_family":
        link, label = f"{dash}/bots", "Open Bots"
    else:
        link, label = f"{dash}/traffic", "Open Traffic"
    return render_email(
        "alert",
        settings,
        kind=kind,
        title=title,
        site_name=site_name,
        message=message,
        facts=facts,
        tone="block" if kind == "block_rate" else "warn",
        explanation=_ALERT_EXPLANATION.get(kind, ""),
        link=link,
        link_label=label,
        preheader=message,
    )


def payment_failed_email(
    settings: Settings,
    org_name: str,
    plan: str,
    grace_until: datetime,
    grace_days: int | None = None,
    amount_cents: int | None = None,
    currency: str | None = "eur",
    invoice_url: str | None = None,
) -> RenderedEmail:
    return render_email(
        "payment_failed",
        settings,
        org_name=org_name,
        plan=plan.capitalize(),
        amount=money(amount_cents, currency),
        grace_until=_date(grace_until),
        grace_days=grace_days if grace_days is not None else settings.grace_days,
        billing_url=f"{settings.dashboard_url.rstrip('/')}/billing",
        invoice_url=invoice_url,
        preheader=f"Your sites keep running until {_date(grace_until)}.",
    )


def trial_ending_email(
    settings: Settings, org_name: str, plan: str, trial_ends_at: datetime, now: datetime
) -> RenderedEmail:
    days = max(0, (trial_ends_at - now).days)
    ends_in = "today" if days == 0 else ("tomorrow" if days == 1 else f"in {days} days")
    spec, free = PLANS.get(plan, PLANS["growth"]), PLANS["free"]
    return render_email(
        "trial_ending",
        settings,
        org_name=org_name,
        plan=spec.name.capitalize(),
        ends_in=ends_in,
        trial_ends_at=_datetime(trial_ends_at),
        plan_price=f"€{spec.price_eur}/month",
        plan_sites=_sites(spec.max_sites),
        plan_decisions=f"{spec.included_decisions:,}",
        free_sites=_sites(free.max_sites),
        free_decisions=f"{free.included_decisions:,}",
        billing_url=f"{settings.dashboard_url.rstrip('/')}/billing",
        preheader=f"Choose a plan to keep {spec.name.capitalize()} after {_date(trial_ends_at)}.",
    )


def invoice_paid_email(
    settings: Settings,
    org_name: str,
    amount_cents: int | None,
    currency: str | None = "eur",
    invoice_number: str | None = None,
    period: tuple[datetime, datetime] | None = None,
    invoice_url: str | None = None,
    recovered: bool = False,
) -> RenderedEmail:
    amount = money(amount_cents, currency) or "your invoice"
    return render_email(
        "invoice_paid",
        settings,
        org_name=org_name,
        amount=amount,
        invoice_number=invoice_number,
        period=f"{_date(period[0])} to {_date(period[1])}" if period else None,
        invoice_url=invoice_url,
        recovered=recovered,
        billing_url=f"{settings.dashboard_url.rstrip('/')}/billing",
        preheader=f"Receipt for {amount}.",
    )


LEGAL_TITLES = {
    "terms": {"de": "Nutzungsbedingungen", "en": "Terms of Service"},
    "privacy": {"de": "Datenschutzerklärung", "en": "Privacy Policy"},
    "imprint": {"de": "Impressum", "en": "Imprint"},
}


def legal_update_email(
    settings: Settings,
    *,
    document: str,
    version: str,
    locale: str,
    summaries: dict[str, str],
    effective_at: datetime | None,
    titles: dict[str, str] | None = None,
) -> RenderedEmail:
    """Informational notice of a material change (``locale``: de, en or both)."""
    either = summaries.get("de") or summaries.get("en") or ""
    names = {**LEGAL_TITLES.get(document, {"de": document, "en": document}), **(titles or {})}
    site = settings.public_site_url
    effective = _date(effective_at) if effective_at else version
    return render_email(
        "legal_update",
        settings,
        locale=locale if locale in ("de", "en") else "both",
        version=version,
        effective=effective,
        summary_de=summaries.get("de") or either,
        summary_en=summaries.get("en") or either,
        title_de=names["de"],
        title_en=names["en"],
        url_de=f"{site}/legal/{document}?lang=de",
        url_en=f"{site}/legal/{document}?lang=en",
        preheader=f"{names['de']} / {names['en']}: {effective}",
    )
