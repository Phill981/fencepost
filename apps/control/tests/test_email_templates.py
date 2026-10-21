"""Email templates: snapshot per template and language, key facts, well-formed HTML.

Snapshots (subject + text part) live in tests/snapshots/emails/<locale>/<name>.txt.
Regenerate after an intended wording change with:

    UPDATE_SNAPSHOTS=1 uv run pytest tests/test_email_templates.py
"""

import os
import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import pytest

from fencepost_control.cli import main as cli_main
from fencepost_control.emails import NOTIFICATION, TEMPLATES, fmt, render_email
from fencepost_control.emails.render import LOCALES, TEMPLATE_DIR
from fencepost_control.emails.samples import SAMPLES, preview_settings, render_sample
from fencepost_control.services.emailer import ConsoleEmailer

SNAPSHOTS = Path(__file__).parent / "snapshots" / "emails"

#: (subject, facts the text part must carry) per language and sample.
EXPECTED: dict[str, dict[str, tuple[str, list[str]]]] = {
    "en": {
        "magic_link": (
            "Sign in to Fencepost",
            [
                "ada@example.com",
                "15 minutes",
                "works once",
                "login/verify?token=SAMPLE.TOKEN.signature",
            ],
        ),
        "signup_confirmation": (
            "Confirm your Fencepost account",
            ["ada@example.com", "Hi Ada", "14-day", "Growth", "Free plan", "login/verify?token="],
        ),
        "test_email": (
            "Fencepost test email",
            ["ada@example.com", "Fencepost <login@example.com>", "transactional", "SPF and DKIM"],
        ),
        "member_invite": (
            "You've been invited to Example GmbH on Fencepost",
            ["ada@example.com", "grace@example.com", "admin", "http://localhost:5173"],
        ),
        "org_mfa_required": (
            "Example GmbH now requires two-factor authentication",
            ["ada@example.com", "grace@example.com", "12 Oct 2026, 09:00 UTC",
             "http://localhost:5173/settings#two-factor", "Management tokens"],
        ),
        "weekly_digest": (
            "[Fencepost] Your week in bots on example.com: 12,400 requests, 59.7% automated",
            [
                "Week 5 Oct 2026 to 12 Oct 2026 (UTC)",
                "+14.8% vs previous week",
                "was 55.6% (+4.1 pts)",
                "limited 300",
                "perplexity:perplexitybot     first seen 8 Oct 2026",
                "http://localhost:5173/policies",
            ],
        ),
        "alert-new_family": (
            "[Fencepost alert] New bot family in the catalog on example.com",
            ["gptbot, claude-searchbot", "http://localhost:5173/bots"],
        ),
        "alert-spike": (
            "[Fencepost alert] Traffic spike on example.com",
            ["1,000 decisions", "100 decisions/hour", "12 Oct 2026, 09:00 UTC"],
        ),
        "alert-block_rate": (
            "[Fencepost alert] Block-rate jump on example.com",
            ["31.0% blocked", "4.2% blocked"],
        ),
        "low_confidence": (
            "[Fencepost] Unsure traffic on example.com: anthropic:claudebot hit /blog/* "
            "80× in the last hour",
            [
                "Block anthropic:claudebot site-wide:",
                "Allow anthropic:claudebot site-wide:",
                "/actions/low-confidence?token=SAMPLE-BLOCK-TOKEN",
                "/actions/low-confidence?token=SAMPLE-ALLOW-TOKEN",
                "req_123",
                "12 Oct 2026, 08:00–09:00 UTC",
            ],
        ),
        "anomaly": (
            "[Fencepost] 2 traffic anomalies on example.com",
            [
                "GPTBot traffic 1,240/h vs a usual 85/h (14× normal) on /docs/*",
                "baseline: same hour of day, 14 samples over 14 days; robust z 14.2",
                "no baseline: under 50 requests in 14 days",
                "http://localhost:5173/traffic?family=openai%3Agptbot",
            ],
        ),
        "content_theft": (
            "[Fencepost] Fresh page scraped fast on example.com: /blog/new-post",
            [
                "(GPTBot, Bytespider, python-requests)",
                "1,180 automated requests in the first 15 minutes",
                "http://localhost:5173/traffic?route=%2Fblog%2Fnew-post",
                "not a publishing timestamp",
            ],
        ),
        "payment_failed": (
            "Payment failed for Example GmbH: please update your payment method by 19 Oct 2026",
            ["€79.00", "7-day grace period", "fail-open", "http://localhost:5173/billing"],
        ),
        "trial_ending": (
            "Your Fencepost trial for Example GmbH ends in 3 days",
            ["15 Oct 2026, 09:00 (UTC)", "€149/month", "10 sites", "Free plan (1 site"],
        ),
        "invoice_paid": (
            "Payment received: €79.00 for Example GmbH",
            [
                "FP-2026-0042",
                "12 Sep 2026 to 12 Oct 2026",
                "https://invoice.stripe.local/i/sample",
            ],
        ),
        "legal_update": (
            "Privacy Policy: changes from 1 Dec 2026",
            [
                "version (2026-11-02)",
                "(Resend, USA; EU standard contractual clauses)",
                "http://localhost:5173/legal/privacy?lang=en",
                "information only",
            ],
        ),
        "legal_update-both": (
            "Datenschutzerklärung / Privacy Policy: Änderung ab / changes from 01.12.2026",
            [
                "Version 2026-11-02",
                "(Resend, USA; EU-Standardvertragsklauseln)",
                "(Resend, USA; EU standard contractual clauses)",
                "http://localhost:5173/legal/privacy?lang=de",
                "http://localhost:5173/legal/privacy?lang=en",
                "Ihrer Information",
                "information only",
            ],
        ),
        "legal_update-terms": (
            "Terms of Service: changes from 1 Dec 2026",
            ["per started 1M requests", "/legal/terms?lang=en"],
        ),
        "invoice_paid-recovered": (
            "Payment received: €79.00 for Example GmbH",
            ["payment problem is resolved"],
        ),
        "email_change_verify": (
            "Confirm your new Fencepost email address",
            [
                "ada@example.com",
                "ada@new.example.com",
                "15 minutes",
                "works once",
                "email-change?token=SAMPLE-TOKEN",
            ],
        ),
        "email_change_notice": (
            "Your Fencepost email address was changed",
            ["ada@example.com", "ada@new.example.com", "12 Oct 2026, 09:00 UTC", "did not make"],
        ),
        "email_change_taken": (
            "Email change to this address was not possible",
            ["ada@new.example.com", "nothing was", "http://localhost:5173/login"],
        ),
        "mfa_locked": (
            "Two-factor sign-in paused for your Fencepost account",
            ["ada@example.com", "10 wrong", "13 Oct 2026, 00:00 UTC", "was not you"],
        ),
    },
    "de": {
        "magic_link": (
            "Bei Fencepost anmelden",
            [
                "ada@example.com",
                "15 Minuten",
                "funktioniert einmal",
                "login/verify?token=SAMPLE.TOKEN.signature",
            ],
        ),
        "signup_confirmation": (
            "Bestätigen Sie Ihr Fencepost-Konto",
            [
                "ada@example.com",
                "Hallo Ada",
                "14-tägige",
                "Growth-Testphase",
                "Free-Tarif",
                "login/verify?token=",
            ],
        ),
        "test_email": (
            "Fencepost-Test-E-Mail",
            ["ada@example.com", "Fencepost <login@example.com>", "SPF- und DKIM-Einträge"],
        ),
        "member_invite": (
            "Einladung zu Example GmbH auf Fencepost",
            ["ada@example.com", "grace@example.com", "Rolle Admin", "http://localhost:5173"],
        ),
        "org_mfa_required": (
            "Example GmbH verlangt jetzt die Zwei-Faktor-Authentifizierung",
            ["ada@example.com", "grace@example.com", "12.10.2026, 09:00 UTC",
             "http://localhost:5173/settings#two-factor", "Management-Tokens"],
        ),
        "weekly_digest": (
            "[Fencepost] Ihre Bot-Woche auf example.com: 12.400 Anfragen, "
            "59,7\u00a0% automatisiert",
            [
                "Woche vom 05.10.2026 bis 12.10.2026 (UTC)",
                "+14,8\u00a0% zur Vorwoche",
                "vorher 55,6\u00a0% (+4,1 Pkt.)",
                "gedrosselt 300",
                "perplexity:perplexitybot     zuerst gesehen am 08.10.2026",
                "Sie haben 42 Tage Überwachungsdaten",
                "http://localhost:5173/policies",
            ],
        ),
        "alert-new_family": (
            "[Fencepost-Alarm] Neue Bot-Familie im Katalog auf example.com",
            ["gptbot, claude-searchbot", "Bots öffnen: http://localhost:5173/bots"],
        ),
        "alert-spike": (
            "[Fencepost-Alarm] Traffic-Spitze auf example.com",
            ["1.000 Entscheidungen", "100 Entscheidungen/Stunde", "12.10.2026, 09:00 UTC"],
        ),
        "alert-block_rate": (
            "[Fencepost-Alarm] Sprung der Blockierrate auf example.com",
            ["31,0\u00a0% blockiert", "4,2\u00a0% blockiert"],
        ),
        "low_confidence": (
            "[Fencepost] Unsicherer Traffic auf example.com: anthropic:claudebot hat /blog/* "
            "in der letzten Stunde 80× aufgerufen",
            [
                "anthropic:claudebot auf der ganzen Website blockieren:",
                "anthropic:claudebot auf der ganzen Website zulassen:",
                "/actions/low-confidence?token=SAMPLE-BLOCK-TOKEN",
                "req_123",
                "12.10.2026, 08:00–09:00 UTC",
            ],
        ),
        "anomaly": (
            "[Fencepost] 2 Traffic-Anomalien auf example.com",
            [
                "Traffic von GPTBot 1.240/h statt üblicherweise 85/h (14× normal) auf /docs/*",
                "Basislinie: gleiche Tageszeit, 14 Werte über 14 Tage; robuster z-Wert 14,2",
                "keine Basislinie: weniger als 50 Anfragen in 14 Tagen",
                "http://localhost:5173/traffic?family=openai%3Agptbot",
            ],
        ),
        "content_theft": (
            "[Fencepost] Neue Seite schnell abgegriffen auf example.com: /blog/new-post",
            [
                "(GPTBot, Bytespider, python-requests)",
                "1.180 automatisierte Anfragen in den ersten 15 Minuten",
                "Veröffentlichungszeitstempel",
            ],
        ),
        "payment_failed": (
            "Zahlung für Example GmbH fehlgeschlagen: bitte aktualisieren Sie Ihre "
            "Zahlungsmethode bis 19.10.2026",
            ["79,00\u00a0€", "Kulanzfrist von", "fail-open", "http://localhost:5173/billing"],
        ),
        "trial_ending": (
            "Ihre Fencepost-Testphase für Example GmbH endet in 3 Tagen",
            ["15.10.2026, 09:00 (UTC)", "149\u00a0€/Monat", "10 Websites", "Free-Tarif (1 Website"],
        ),
        "invoice_paid": (
            "Zahlung erhalten: 79,00\u00a0€ für Example GmbH",
            ["FP-2026-0042", "12.09.2026 bis 12.10.2026", "https://invoice.stripe.local/i/sample"],
        ),
        "legal_update": (
            "Datenschutzerklärung: Änderung ab 01.12.2026",
            [
                "Version 2026-11-02",
                "(Resend, USA; EU-Standardvertragsklauseln)",
                "http://localhost:5173/legal/privacy?lang=de",
                "Ihrer Information",
            ],
        ),
        "legal_update-both": (
            "Datenschutzerklärung / Privacy Policy: Änderung ab / changes from 01.12.2026",
            ["Ihrer Information", "information only", "/legal/privacy?lang=en"],
        ),
        "legal_update-terms": (
            "Nutzungsbedingungen: Änderung ab 01.12.2026",
            ["per started 1M requests", "/legal/terms?lang=de"],
        ),
        "invoice_paid-recovered": (
            "Zahlung erhalten: 79,00\u00a0€ für Example GmbH",
            ["Zahlungsproblem ist gelöst"],
        ),
        "email_change_verify": (
            "Bestätigen Sie Ihre neue E-Mail-Adresse für Fencepost",
            [
                "ada@example.com",
                "ada@new.example.com",
                "15 Minuten",
                "funktioniert einmal",
                "email-change?token=SAMPLE-TOKEN",
            ],
        ),
        "email_change_notice": (
            "Ihre E-Mail-Adresse bei Fencepost wurde geändert",
            [
                "ada@example.com",
                "ada@new.example.com",
                "12.10.2026, 09:00 UTC",
                "nicht vorgenommen",
            ],
        ),
        "email_change_taken": (
            "Die Änderung auf diese E-Mail-Adresse war nicht möglich",
            ["ada@new.example.com", "wurde nichts geändert", "http://localhost:5173/login"],
        ),
        "mfa_locked": (
            "Zwei-Faktor-Anmeldung für Ihr Fencepost-Konto pausiert",
            ["ada@example.com", "10 falsche", "13.10.2026, 00:00 UTC", "nicht waren"],
        ),
    },
}

#: Footer words per language: manage-notifications link, VAT label, legal links.
FOOTER = {
    "en": ("Manage notifications", "VAT ID", "Imprint", "Privacy"),
    "de": ("Benachrichtigungen verwalten", "UID", "Impressum", "Datenschutz"),
}

#: English words that must not show up in a German email's own text (the
#: bilingual legal notice and English-only summaries are exempt).
ENGLISH_SENTINELS = re.compile(
    # Not part of a hyphenated name such as python-requests.
    r"(?<![\w-])(the|you|your|with|this|sign in|invoice|trial|request|requests|blocked|"
    r"week|valid|link is|click|button)(?![\w-])",
    re.IGNORECASE,
)
ENGLISH_EXEMPT = {"legal_update-both", "legal_update-terms"}

CASES = [(locale, name) for locale in LOCALES for name in SAMPLES]


VOID = {"meta", "br", "img", "hr", "input", "link", "col", "area", "base", "source", "wbr"}


class _Balance(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.errors: list[str] = []
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.hrefs += [v for k, v in attrs if k == "href" and v]
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag not in VOID:
            self.errors.append(f"self-closed <{tag}>")

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"</{tag}> closes <{self.stack[-1] if self.stack else None}>")
            return
        self.stack.pop()


def _check_html(html: str) -> _Balance:
    parser = _Balance()
    parser.feed(html)
    parser.close()
    assert parser.errors == []
    assert parser.stack == [], f"unclosed: {parser.stack}"
    return parser


def test_every_template_has_a_sample():
    covered = {name.split("-", 1)[0] for name in SAMPLES}
    assert covered == set(TEMPLATES)
    for locale in LOCALES:
        assert set(EXPECTED[locale]) == set(SAMPLES), locale


def test_every_template_exists_in_every_language():
    """A template (or partial) in one language only fails here."""
    files = {
        locale: sorted(p.name for p in (TEMPLATE_DIR / locale).iterdir() if p.is_file())
        for locale in LOCALES
    }
    assert files["de"] == files["en"]
    for locale in LOCALES:
        for name in TEMPLATES:
            for ext in ("txt", "html"):
                assert f"{name}.{ext}" in files[locale], f"{locale}/{name}.{ext}"
        assert "_layout.txt" in files[locale] and "_layout.html" in files[locale]
    # Only the language-neutral base layouts and macros sit at the top level.
    shared = sorted(p.name for p in TEMPLATE_DIR.iterdir() if p.is_file())
    assert shared == ["_base.html", "_base.txt", "_macros.html"]


@pytest.mark.parametrize(("locale", "name"), CASES)
def test_template_snapshot_subject_facts_and_html(locale, name):
    mail = render_sample(name, locale=locale)
    # The bilingual legal notice is German-first whatever the sample language.
    lang = "de" if name == "legal_update-both" else locale
    assert mail.locale == lang
    subject, facts = EXPECTED[locale][name]
    assert mail.subject == subject
    for fact in facts:
        assert fact in mail.text, fact
    assert "{{" not in mail.text and "{%" not in mail.text

    snapshot = SNAPSHOTS / locale / f"{name}.txt"
    rendered = f"Subject: {mail.subject}\n\n{mail.text}"
    if os.environ.get("UPDATE_SNAPSHOTS"):
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_text(rendered, encoding="utf-8")
    assert snapshot.exists(), f"missing snapshot {snapshot}; run with UPDATE_SNAPSHOTS=1"
    assert rendered == snapshot.read_text(encoding="utf-8")

    html = mail.html
    assert html.startswith("<!DOCTYPE html>")
    assert f'<html lang="{lang}"' in html
    parser = _check_html(html)
    assert 'name="color-scheme" content="light dark"' in html
    assert "prefers-color-scheme: dark" in html
    assert all(h.startswith(("http://", "https://")) for h in parser.hrefs), parser.hrefs

    # Footer: Impressum placeholders in both parts, the legal links in the
    # email's language, the manage-notifications link on notifications only.
    manage, vat, imprint, privacy = FOOTER[lang]
    for part in (mail.text, html):
        assert "[Firmenname]" in part and "[UID-Nummer]" in part and "[Firmenbuchnummer]" in part
        assert f"http://localhost:5173/legal/imprint?lang={lang}" in part
        assert f"{vat} [UID-Nummer]" in part
        assert imprint in part and privacy in part
    is_notification = name.split("-", 1)[0] in NOTIFICATION
    for part in (mail.text, html):
        assert (manage in part) is is_notification
        other = FOOTER["en" if lang == "de" else "de"][0]
        assert other not in part

    # A preheader on every email, in the email's language.
    assert 'style="display:none;' in html

    if locale == "de" and name not in ENGLISH_EXEMPT:
        prose = re.sub(r"https?://\S+", "", f"{mail.subject}\n{mail.text}")
        stray = ENGLISH_SENTINELS.findall(prose)
        assert stray == [], stray


def test_html_escapes_untrusted_values():
    mail = render_email(
        "member_invite",
        preview_settings(),
        email="x@example.com",
        org_name="<script>alert(1)</script>",
        inviter="a@example.com",
        role="member",
        role_text="",
        sign_in_url="http://localhost:5173",
    )
    assert "<script>" not in mail.html
    assert "&lt;script&gt;" in mail.html
    assert "<script>alert(1)</script>" in mail.text  # plain text is not HTML


def test_company_settings_fill_the_footer():
    settings = preview_settings().model_copy(
        update={"company_name": "Zaun GmbH", "company_vat_id": "ATU00000000"}
    )
    mail = render_sample("magic_link", settings)
    assert "Zaun GmbH" in mail.text and "VAT ID ATU00000000" in mail.text
    assert "Zaun GmbH" in mail.html
    german = render_sample("magic_link", settings, "de")
    assert "UID ATU00000000" in german.text


def test_unknown_locale_falls_back_to_english():
    mail = render_sample("magic_link", locale="fr")
    assert mail.locale == "en" and mail.subject == "Sign in to Fencepost"


def test_locale_formatting():
    when = datetime(2026, 3, 5, 7, 4)
    assert fmt.number(1234567, "en") == "1,234,567"
    assert fmt.number(1234567, "de") == "1.234.567"
    assert fmt.number(0.5, "de", 1) == "0,5"
    assert fmt.percent(59.7, "en") == "59.7%"
    assert fmt.percent(59.7, "de") == "59,7\u00a0%"
    assert fmt.ratio(0.042, "de") == "4,2\u00a0%"
    assert fmt.signed(-0.5, "de") == "-0,5" and fmt.signed(4.1, "en") == "+4.1"
    assert fmt.money(123456, "eur", "en") == "€1,234.56"
    assert fmt.money(123456, "eur", "de") == "1.234,56\u00a0€"
    assert fmt.money(900, "usd", "de") == "9,00\u00a0USD"
    assert fmt.money(None) is None
    assert fmt.euros(149, "de") == "149\u00a0€" and fmt.euros(149, "en") == "€149"
    assert fmt.day(when, "en") == "5 Mar 2026" and fmt.day(when, "de") == "05.03.2026"
    assert fmt.moment(when, "de") == "05.03.2026, 07:04"


async def test_console_emailer_saves_html_and_logs_path(tmp_path, caplog):
    emailer = ConsoleEmailer(tmp_path / "outbox")
    mail = render_sample("magic_link")
    with caplog.at_level("INFO", logger="fencepost.email"):
        await emailer.send("ada@example.com", mail.subject, mail.text, html=mail.html)
    path = Path(emailer.sent[0]["html_path"])
    assert path.parent == tmp_path / "outbox" and path.suffix == ".html"
    assert path.read_text(encoding="utf-8") == mail.html
    log = caplog.text
    assert "not sent" in log and mail.subject in log and "valid for 15 minutes" in log
    assert str(path) in log


async def test_console_emailer_text_only_still_works(tmp_path):
    emailer = ConsoleEmailer(tmp_path)
    await emailer.send("a@example.com", "Hi", "plain")
    assert emailer.sent[0]["html_path"] is None
    assert list(tmp_path.iterdir()) == []


def test_preview_cli_writes_every_template(tmp_path, capsys):
    assert cli_main(["emails", "preview", "all", "--out", str(tmp_path)]) == 0
    for name in SAMPLES:
        for stem in (name, f"{name}.de"):
            assert (tmp_path / f"{stem}.html").read_text().startswith("<!DOCTYPE html>")
            assert (tmp_path / f"{stem}.txt").read_text().startswith("Subject: ")
    assert 'href="magic_link.de.html"' in (tmp_path / "index.html").read_text()
    only_de = tmp_path / "de"
    args = ["emails", "preview", "magic_link", "--out", str(only_de), "--locale", "de"]
    assert cli_main(args) == 0
    assert sorted(p.name for p in only_de.iterdir()) == ["magic_link.de.html", "magic_link.de.txt"]
    assert cli_main(["emails", "preview", "nope", "--out", str(tmp_path)]) == 2
    assert cli_main(["emails", "list"]) == 0
    assert "weekly_digest" in capsys.readouterr().out
