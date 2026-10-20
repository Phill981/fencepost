"""Email templates: snapshot per template, key facts in the text part, well-formed HTML.

Snapshots (subject + text part) live in tests/snapshots/emails/<name>.txt.
Regenerate after an intended wording change with:

    UPDATE_SNAPSHOTS=1 uv run pytest tests/test_email_templates.py
"""

import os
from html.parser import HTMLParser
from pathlib import Path

import pytest

from fencepost_control.cli import main as cli_main
from fencepost_control.emails import NOTIFICATION, TEMPLATES, render_email
from fencepost_control.emails.samples import SAMPLES, preview_settings, render_sample
from fencepost_control.services.emailer import ConsoleEmailer

SNAPSHOTS = Path(__file__).parent / "snapshots" / "emails"

#: (subject, facts the text part must carry) per sample.
EXPECTED: dict[str, tuple[str, list[str]]] = {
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
    "weekly_digest": (
        "[Fencepost] Your week in bots on example.com: 12,400 requests, 59.7% automated",
        [
            "Week 2026-10-05 to 2026-10-12 (UTC)",
            "+14.8% vs previous week",
            "was 55.6% (+4.1 pts)",
            "limited 300",
            "perplexity:perplexitybot     first seen 2026-10-08",
            "http://localhost:5173/policies",
        ],
    ),
    "alert-new_family": (
        "[Fencepost alert] New bot family in the catalog on example.com",
        ["gptbot, claude-searchbot", "http://localhost:5173/bots"],
    ),
    "alert-spike": (
        "[Fencepost alert] Traffic spike on example.com",
        ["1,000 decisions", "100 decisions/hour", "2026-10-12 09:00 UTC"],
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
            "2026-10-12T08:00:00Z - 2026-10-12T09:00:00Z",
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
        "Payment failed for Example GmbH: please update your payment method by 2026-10-19",
        ["€79.00", "7-day grace period", "fail-open", "http://localhost:5173/billing"],
    ),
    "trial_ending": (
        "Your Fencepost trial for Example GmbH ends in 3 days",
        ["2026-10-15 09:00 (UTC)", "€149/month", "10 sites", "Free plan (1 site"],
    ),
    "invoice_paid": (
        "Payment received: €79.00 for Example GmbH",
        ["FP-2026-0042", "2026-09-12 to 2026-10-12", "https://invoice.stripe.local/i/sample"],
    ),
    "legal_update": (
        "Datenschutzerklärung / Privacy Policy: Änderung ab / changes from 2026-12-01",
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
    "legal_update-en": (
        "Terms of Service: changes from 2026-12-01",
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
        ["ada@example.com", "ada@new.example.com", "2026-10-12 09:00 UTC", "did not make"],
    ),
    "email_change_taken": (
        "Email change to this address was not possible",
        ["ada@new.example.com", "nothing was", "http://localhost:5173/login"],
    ),
}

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
    assert set(EXPECTED) == set(SAMPLES)


@pytest.mark.parametrize("name", list(SAMPLES))
def test_template_snapshot_subject_facts_and_html(name):
    mail = render_sample(name)
    subject, facts = EXPECTED[name]
    assert mail.subject == subject
    for fact in facts:
        assert fact in mail.text, fact
    assert "{{" not in mail.text and "{%" not in mail.text

    snapshot = SNAPSHOTS / f"{name}.txt"
    rendered = f"Subject: {mail.subject}\n\n{mail.text}"
    if os.environ.get("UPDATE_SNAPSHOTS"):
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_text(rendered, encoding="utf-8")
    assert snapshot.exists(), f"missing snapshot {snapshot}; run with UPDATE_SNAPSHOTS=1"
    assert rendered == snapshot.read_text(encoding="utf-8")

    html = mail.html
    assert html.startswith("<!DOCTYPE html>")
    parser = _check_html(html)
    assert 'name="color-scheme" content="light dark"' in html
    assert "prefers-color-scheme: dark" in html
    assert all(h.startswith(("http://", "https://")) for h in parser.hrefs), parser.hrefs

    # Footer: Impressum placeholders in both parts, plus the legal links.
    for part in (mail.text, html):
        assert "[Firmenname]" in part and "[UID-Nummer]" in part and "[Firmenbuchnummer]" in part
        assert "http://localhost:5173/legal/imprint" in part
    is_notification = name.split("-", 1)[0] in NOTIFICATION
    assert ("Manage notifications" in mail.text) is is_notification
    assert ("Manage notifications" in html) is is_notification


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
    assert "Zaun GmbH" in mail.text and "UID ATU00000000" in mail.text
    assert "Zaun GmbH" in mail.html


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
        assert (tmp_path / f"{name}.html").read_text().startswith("<!DOCTYPE html>")
        assert (tmp_path / f"{name}.txt").read_text().startswith("Subject: ")
    assert (tmp_path / "index.html").exists()
    assert cli_main(["emails", "preview", "nope", "--out", str(tmp_path)]) == 2
    assert cli_main(["emails", "list"]) == 0
    assert "weekly_digest" in capsys.readouterr().out
