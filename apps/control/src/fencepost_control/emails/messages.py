"""Builders for the emails whose call sites have no domain module of their own.

Auth, invites, rule alerts and billing compose here; the digest, low-confidence,
anomaly and content-theft emails compose in their services modules. Every
builder is pure (settings + plain values + the recipient's ``locale`` in,
:class:`RenderedEmail` out), so the preview CLI renders exactly what the call
sites send. Text that Python composes (role descriptions, alert facts, "in 3
days") is kept here per language; everything else lives in the templates.
"""

from datetime import datetime
from typing import Any

from fencepost_control.config import Settings
from fencepost_control.emails import fmt
from fencepost_control.emails.render import RenderedEmail, render_email
from fencepost_control.services.billing import PLANS

ROLE_NAME = {
    "en": {"owner": "owner", "admin": "admin", "member": "member"},
    "de": {"owner": "Inhaber", "admin": "Admin", "member": "Mitglied"},
}

ROLE_TEXT = {
    "en": {
        "owner": "full control, including billing and deleting the organisation.",
        "admin": "manages sites, keys, members and management tokens.",
        "member": "can view and work with the organisation's sites.",
    },
    "de": {
        "owner": "volle Kontrolle, einschließlich Abrechnung und Löschen der Organisation.",
        "admin": "verwaltet Websites, Schlüssel, Mitglieder und Management-Tokens.",
        "member": "kann die Websites der Organisation ansehen und mit ihnen arbeiten.",
    },
}

ALERT_TITLES = {
    "en": {
        "new_family": "New bot family in the catalog",
        "spike": "Traffic spike",
        "block_rate": "Block-rate jump",
        "test": "Test alert",
    },
    "de": {
        "new_family": "Neue Bot-Familie im Katalog",
        "spike": "Traffic-Spitze",
        "block_rate": "Sprung der Blockierrate",
        "test": "Testalarm",
    },
}

_ALERT_EXPLANATION = {
    "en": {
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
        "test": "Sent from the Alerts screen to check this destination.",
    },
    "de": {
        "new_family": (
            "Der Bot-Katalog hat diese Familien in den letzten 24 Stunden neu aufgenommen "
            "oder aktualisiert. Ihre Richtlinie entscheidet, was mit ihnen geschieht; "
            "sehen Sie unter Bots nach, ob eine davon eine eigene Aktion braucht."
        ),
        "spike": (
            "Wird ausgelöst, wenn die letzte volle Stunde mehr Entscheidungen hat als der "
            "Schwellenwert der Regel mal der stündliche Durchschnitt der letzten 24 Stunden."
        ),
        "block_rate": (
            "Wird ausgelöst, wenn die Blockierrate der letzten Stunde über 5 % liegt und "
            "über dem Schwellenwert der Regel mal der Blockierrate der letzten 24 Stunden."
        ),
        "test": "Vom Alarme-Bildschirm gesendet, um dieses Ziel zu prüfen.",
    },
}

_WORDS = {
    "en": {
        "families": "families",
        "last_hour": "last hour",
        "trailing_avg": "trailing avg",
        "trailing_24h": "trailing 24h",
        "evaluated": "evaluated",
        "decisions": "{n} decisions",
        "per_hour": "{n} decisions/hour",
        "blocked": "{pct} blocked",
        "open_bots": "Open Bots",
        "open_traffic": "Open Traffic",
        "open_alerts": "Open Alerts",
        "new_family": "New/updated bot families in the catalog: {names}",
        "spike": (
            "Traffic spike on {site}: {n} decisions in the last hour "
            "vs a trailing average of {avg}"
        ),
        "block_rate": "Block-rate jump on {site}: {rate} in the last hour vs a trailing {trailing}",
        "test": (
            "Test alert from Fencepost for {site}: this destination is set up correctly. "
            "No action needed."
        ),
        "today": "today",
        "tomorrow": "tomorrow",
        "in_days": "in {n} days",
        "site_one": "1 site",
        "site_other": "{n} sites",
        "sites_unlimited": "unlimited sites",
        "per_month": "{price}/month",
        "your_invoice": "your invoice",
        "period": "{start} to {end}",
        "administrator": "An administrator",
    },
    "de": {
        "families": "Familien",
        "last_hour": "letzte Stunde",
        "trailing_avg": "Ø 24 Stunden",
        "trailing_24h": "letzte 24 Stunden",
        "evaluated": "ausgewertet",
        "decisions": "{n} Entscheidungen",
        "per_hour": "{n} Entscheidungen/Stunde",
        "blocked": "{pct} blockiert",
        "open_bots": "Bots öffnen",
        "open_traffic": "Traffic öffnen",
        "open_alerts": "Alarme öffnen",
        "new_family": "Neue oder aktualisierte Bot-Familien im Katalog: {names}",
        "spike": (
            "Traffic-Spitze auf {site}: {n} Entscheidungen in der letzten Stunde, "
            "sonst im Schnitt {avg} pro Stunde"
        ),
        "block_rate": (
            "Sprung der Blockierrate auf {site}: {rate} in der letzten Stunde, "
            "in den 24 Stunden davor {trailing}"
        ),
        "test": (
            "Testalarm von Fencepost für {site}: Dieses Ziel ist richtig eingerichtet. "
            "Es ist nichts zu tun."
        ),
        "today": "heute",
        "tomorrow": "morgen",
        "in_days": "in {n} Tagen",
        "site_one": "1 Website",
        "site_other": "{n} Websites",
        "sites_unlimited": "beliebig viele Websites",
        "per_month": "{price}/Monat",
        "your_invoice": "Ihre Rechnung",
        "period": "{start} bis {end}",
        "administrator": "Ein Administrator",
    },
}


def _lang(locale: str | None) -> str:
    return locale if locale in _WORDS else "en"


def word(locale: str, key: str, **params: Any) -> str:
    return _WORDS[_lang(locale)][key].format(**params)


def money(cents: int | None, currency: str | None = "eur", locale: str = "en") -> str | None:
    return fmt.money(cents, currency, _lang(locale))


def _sites(n: int | None, locale: str) -> str:
    if n is None:
        return word(locale, "sites_unlimited")
    return word(locale, "site_one") if n == 1 else word(locale, "site_other", n=n)


def magic_link_email(
    settings: Settings,
    email: str,
    link: str,
    new_user: bool = False,
    first_name: str | None = None,
    already_registered: bool = False,
    locale: str = "en",
) -> RenderedEmail:
    """Sign-in link; sign-up wording when opening it creates the account."""
    minutes = settings.magic_link_max_age // 60
    if new_user:
        return render_email(
            "signup_confirmation",
            settings,
            locale,
            email=email,
            link=link,
            minutes=minutes,
            first_name=first_name,
            trial_days=settings.trial_days,
            trial_plan="Growth",
        )
    return render_email(
        "magic_link",
        settings,
        locale,
        email=email,
        link=link,
        minutes=minutes,
        already_registered=already_registered,
    )


def email_change_verify_email(
    settings: Settings,
    old_email: str,
    new_email: str,
    link: str,
    minutes: int,
    locale: str = "en",
) -> RenderedEmail:
    """To the NEW address: confirm it (services/email_change.py)."""
    return render_email(
        "email_change_verify",
        settings,
        _lang(locale),
        old_email=old_email,
        new_email=new_email,
        link=link,
        minutes=minutes,
    )


def email_change_notice_email(
    settings: Settings,
    old_email: str,
    new_email: str,
    changed_at: datetime,
    locale: str = "en",
) -> RenderedEmail:
    """To the OLD address once the change is done."""
    lang = _lang(locale)
    return render_email(
        "email_change_notice",
        settings,
        lang,
        old_email=old_email,
        new_email=new_email,
        changed_at=fmt.moment(changed_at, lang),
    )


def mfa_locked_email(
    settings: Settings,
    email: str,
    failures: int,
    at: datetime,
    until: datetime,
    locale: str = "en",
) -> RenderedEmail:
    """To the account: too many wrong second-factor codes, code sign-in paused."""
    lang = _lang(locale)
    return render_email(
        "mfa_locked",
        settings,
        lang,
        email=email,
        failures=failures,
        at=fmt.moment(at, lang),
        until=fmt.moment(until, lang),
    )


def email_change_taken_email(
    settings: Settings, new_email: str, locale: str = "en"
) -> RenderedEmail:
    """To the requested address when it already has an account (nothing changes)."""
    return render_email(
        "email_change_taken",
        settings,
        _lang(locale),
        new_email=new_email,
        sign_in_url=f"{settings.dashboard_url.rstrip('/')}/login",
    )


def setup_check_email(
    settings: Settings,
    email: str,
    sender: str,
    stream: str,
    sent_at: datetime,
    locale: str = "en",
) -> RenderedEmail:
    """The setup check sent by ``fencepost-control emails send-test``."""
    return render_email(
        "test_email",
        settings,
        locale,
        email=email,
        sender=sender,
        stream=stream,
        sent_at=fmt.moment(sent_at, _lang(locale)),
    )


def member_invite_email(
    settings: Settings,
    email: str,
    org_name: str,
    inviter: str,
    role: str,
    accept_url: str | None = None,
    valid_days: int = 7,
    locale: str = "en",
) -> RenderedEmail:
    lang = _lang(locale)
    return render_email(
        "member_invite",
        settings,
        lang,
        email=email,
        org_name=org_name,
        inviter=inviter if "@" in inviter else word(lang, "administrator"),
        role=ROLE_NAME[lang].get(role, role),
        role_text=ROLE_TEXT[lang].get(role, ""),
        sign_in_url=settings.dashboard_url.rstrip("/"),
        accept_url=accept_url,
        valid_days=valid_days,
    )


def _alert_facts(kind: str, payload: dict[str, Any], lang: str) -> list[tuple[str, str]]:
    if kind == "new_family":
        return [(word(lang, "families"), ", ".join(payload.get("families") or []))]
    if kind == "spike":
        return [
            (
                word(lang, "last_hour"),
                word(lang, "decisions", n=fmt.number(payload.get("decisions", 0), lang)),
            ),
            (
                word(lang, "trailing_avg"),
                word(lang, "per_hour", n=fmt.number(payload.get("trailing_avg", 0), lang)),
            ),
        ]
    if kind == "block_rate":
        return [
            (
                word(lang, "last_hour"),
                word(lang, "blocked", pct=fmt.ratio(payload.get("block_rate", 0), lang)),
            ),
            (
                word(lang, "trailing_24h"),
                word(lang, "blocked", pct=fmt.ratio(payload.get("trailing_rate", 0), lang)),
            ),
        ]
    return [(key, str(value)) for key, value in payload.items()]


def alert_message(
    kind: str, site_name: str, payload: dict[str, Any], locale: str = "en"
) -> str | None:
    """The one-line alert text for a rule kind; None for kinds without one."""
    lang = _lang(locale)
    if kind == "new_family":
        return word(lang, "new_family", names=", ".join(payload.get("families") or []))
    if kind == "spike":
        return word(
            lang,
            "spike",
            site=site_name,
            n=fmt.number(payload.get("decisions", 0), lang),
            avg=fmt.number(payload.get("trailing_avg", 0), lang),
        )
    if kind == "block_rate":
        return word(
            lang,
            "block_rate",
            site=site_name,
            rate=fmt.ratio(payload.get("block_rate", 0), lang),
            trailing=fmt.ratio(payload.get("trailing_rate", 0), lang),
        )
    if kind == "test":
        return word(lang, "test", site=site_name)
    return None


def alert_email(
    settings: Settings,
    kind: str,
    site_name: str,
    message: str,
    payload: dict[str, Any] | None = None,
    fired_at: datetime | None = None,
    locale: str = "en",
) -> RenderedEmail:
    """A rule alert (new_family / spike / block_rate / test) for one email destination.

    ``message`` is the stored English line; the email composes its own in the
    recipient's language from ``payload`` and falls back to ``message``.
    """
    lang = _lang(locale)
    payload = payload or {}
    dash = settings.dashboard_url.rstrip("/")
    title = ALERT_TITLES[lang].get(kind, kind.replace("_", " ").capitalize())
    facts = _alert_facts(kind, payload, lang)
    if fired_at is not None:
        facts.append((word(lang, "evaluated"), f"{fmt.moment(fired_at, lang)} UTC"))
    if kind == "new_family":
        link, label = f"{dash}/bots", word(lang, "open_bots")
    elif kind == "test":
        link, label = f"{dash}/alerts", word(lang, "open_alerts")
    else:
        link, label = f"{dash}/traffic", word(lang, "open_traffic")
    text = alert_message(kind, site_name, payload, lang) or message
    return render_email(
        "alert",
        settings,
        lang,
        kind=kind,
        title=title,
        site_name=site_name,
        message=text,
        facts=facts,
        tone="block" if kind == "block_rate" else "warn",
        explanation=_ALERT_EXPLANATION[lang].get(kind, ""),
        link=link,
        link_label=label,
        preheader=text,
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
    locale: str = "en",
) -> RenderedEmail:
    lang = _lang(locale)
    return render_email(
        "payment_failed",
        settings,
        lang,
        org_name=org_name,
        plan=plan.capitalize(),
        amount=money(amount_cents, currency, lang),
        grace_until=fmt.day(grace_until, lang),
        grace_days=grace_days if grace_days is not None else settings.grace_days,
        billing_url=f"{settings.dashboard_url.rstrip('/')}/billing",
        invoice_url=invoice_url,
    )


def trial_ending_email(
    settings: Settings,
    org_name: str,
    plan: str,
    trial_ends_at: datetime,
    now: datetime,
    locale: str = "en",
) -> RenderedEmail:
    lang = _lang(locale)
    days = max(0, (trial_ends_at - now).days)
    if days == 0:
        ends_in = word(lang, "today")
    elif days == 1:
        ends_in = word(lang, "tomorrow")
    else:
        ends_in = word(lang, "in_days", n=days)
    spec, free = PLANS.get(plan, PLANS["growth"]), PLANS["free"]
    return render_email(
        "trial_ending",
        settings,
        lang,
        org_name=org_name,
        plan=spec.name.capitalize(),
        ends_in=ends_in,
        trial_ends_at=fmt.moment(trial_ends_at, lang),
        trial_ends_day=fmt.day(trial_ends_at, lang),
        plan_price=word(lang, "per_month", price=fmt.euros(spec.price_eur, lang)),
        plan_sites=_sites(spec.max_sites, lang),
        plan_decisions=fmt.number(spec.included_decisions, lang),
        free_sites=_sites(free.max_sites, lang),
        free_decisions=fmt.number(free.included_decisions, lang),
        billing_url=f"{settings.dashboard_url.rstrip('/')}/billing",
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
    locale: str = "en",
) -> RenderedEmail:
    lang = _lang(locale)
    amount = money(amount_cents, currency, lang) or word(lang, "your_invoice")
    return render_email(
        "invoice_paid",
        settings,
        lang,
        org_name=org_name,
        amount=amount,
        invoice_number=invoice_number,
        period=(
            word(lang, "period", start=fmt.day(period[0], lang), end=fmt.day(period[1], lang))
            if period
            else None
        ),
        invoice_url=invoice_url,
        recovered=recovered,
        billing_url=f"{settings.dashboard_url.rstrip('/')}/billing",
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
    """Informational notice of a material change.

    ``locale`` is the recipient's language; ``both`` (no choice on record)
    sends German first, then English. Each part links the document in its
    own language and carries that language's summary of changes.
    """
    languages = locale if locale in ("de", "en") else "both"
    either = summaries.get("de") or summaries.get("en") or ""
    names = {**LEGAL_TITLES.get(document, {"de": document, "en": document}), **(titles or {})}
    site = settings.public_site_url
    primary = "en" if languages == "en" else "de"
    return render_email(
        "legal_update",
        settings,
        primary,
        languages=languages,
        version=version,
        effective_de=fmt.day(effective_at, "de") if effective_at else version,
        effective_en=fmt.day(effective_at, "en") if effective_at else version,
        summary_de=summaries.get("de") or either,
        summary_en=summaries.get("en") or either,
        title_de=names["de"],
        title_en=names["en"],
        url_de=f"{site}/legal/{document}?lang=de",
        url_en=f"{site}/legal/{document}?lang=en",
    )


def org_mfa_required_email(
    settings: Settings,
    email: str,
    org_name: str,
    owner: str,
    deadline: datetime | None,
    locale: str = "en",
) -> RenderedEmail:
    """An owner required two-factor for the org; ``deadline`` None = at once."""
    lang = _lang(locale)
    return render_email(
        "org_mfa_required",
        settings,
        lang,
        email=email,
        org_name=org_name,
        owner=owner,
        deadline=fmt.moment(deadline, lang) if deadline else None,
        setup_url=settings.dashboard_url.rstrip("/") + "/settings#two-factor",
    )
