"""Sample data for every email, rendered through the real composition code.

Used by ``fencepost-control emails preview`` and the snapshot tests. All
values are fixed so the output is deterministic.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from fencepost_control.config import Settings
from fencepost_control.emails.messages import (
    alert_email,
    email_change_notice_email,
    email_change_taken_email,
    email_change_verify_email,
    invoice_paid_email,
    legal_update_email,
    magic_link_email,
    member_invite_email,
    payment_failed_email,
    setup_check_email,
    trial_ending_email,
)
from fencepost_control.emails.render import RenderedEmail
from fencepost_control.models import Site

NOW = datetime(2026, 10, 12, 9, 0, 0)
SAMPLE_LINK = "http://localhost:5173/login/verify?token=SAMPLE.TOKEN.signature"


def preview_settings() -> Settings:
    """Shipped defaults (placeholders, localhost URLs), independent of the environment."""
    return Settings(_env_file=None, secret_key="preview-secret")


def _site() -> Site:
    return Site(id="site_demo", org_id="org_demo", name="example.com", default_mode="monitor")


def _digest(settings: Settings) -> RenderedEmail:
    from fencepost_control.services.digest import Recommendation, WeekStats, build_digest

    start = NOW - timedelta(days=7)
    cur = WeekStats(
        requests=12_400,
        automated=7_400,
        unverified=1_900,
        blocked=400,
        limited=300,
        families={
            "anthropic:claudebot": 4_200,
            "openai:gptbot": 2_100,
            "scrapy": 400,
            "bytespider": 300,
            "perplexity:perplexitybot": 250,
        },
    )
    prev = WeekStats(
        requests=10_800,
        automated=6_005,
        unverified=1_700,
        blocked=380,
        limited=250,
        families={
            "anthropic:claudebot": 3_000,
            "openai:gptbot": 2_500,
            "scrapy": 400,
            "bytespider": 100,
        },
    )
    first_seen = {
        "anthropic:claudebot": datetime(2026, 8, 1),
        "perplexity:perplexitybot": datetime(2026, 10, 8, 14, 0),
    }
    reco = Recommendation(
        "enforce",
        "You have 42 days of monitor data — consider enforcing content routes.",
        f"{settings.dashboard_url.rstrip('/')}/policies",
    )
    digest = build_digest(_site(), settings, start, NOW, cur, prev, first_seen, reco)
    return RenderedEmail("weekly_digest", digest.subject, digest.body, digest.html)


def _low_confidence(settings: Settings) -> RenderedEmail:
    from fencepost_control.services.lowconf import action_link, compose_email

    group = {"family": "anthropic:claudebot", "route": "/blog/*", "count": 80, "sample": "req_123"}
    return compose_email(
        _site(),
        group,
        NOW,
        action_link(settings.base_url, "SAMPLE-BLOCK-TOKEN"),
        action_link(settings.base_url, "SAMPLE-ALLOW-TOKEN"),
        settings,
    )


def _anomaly(settings: Settings) -> RenderedEmail:
    from fencepost_control.services.anomaly import Anomaly, compose_email

    anomalies = [
        Anomaly(
            dimension="family",
            key="openai:gptbot",
            observed=1240,
            expected=85,
            z=14.2,
            direction="spike",
            summary="GPTBot traffic 1,240/h vs a usual 85/h (14× normal) on /docs/*",
            baseline_method="hour_of_day",
            samples=14,
            context="/docs/*",
        ),
        Anomaly(
            dimension="route",
            key="/pricing",
            observed=640,
            expected=0,
            z=None,
            direction="new",
            summary="/pricing: 640 requests/h from a route with no history (mostly Bytespider)",
            samples=0,
            context="bytespider",
        ),
    ]
    return compose_email(_site(), anomalies, NOW, settings.dashboard_url, settings)


def _content_theft(settings: Settings) -> RenderedEmail:
    from fencepost_control.services.anomaly import build_catalog
    from fencepost_control.services.theft import TheftFinding, compose_email

    catalog = build_catalog(
        [
            {"id": "gptbot", "ua_tokens": ["GPTBot"], "operator": "openai", "purpose": "training"},
            {"id": "bytespider", "ua_tokens": ["Bytespider"], "operator": "bytedance"},
        ]
    )
    first = datetime(2026, 10, 12, 8, 2, 0)
    finding = TheftFinding(
        route="/blog/new-post",
        first_seen=first,
        families={
            "openai:gptbot": first + timedelta(minutes=2),
            "bytedance:bytespider": first + timedelta(minutes=4),
            "raw:python-requests": first + timedelta(minutes=6),
        },
        automated_requests=1_180,
        last_client_at=first + timedelta(minutes=6),
        reason="families",
    )
    return compose_email(_site(), [finding], catalog, settings.dashboard_url, settings)


SAMPLES: dict[str, Callable[[Settings], RenderedEmail]] = {
    "magic_link": lambda s: magic_link_email(s, "ada@example.com", SAMPLE_LINK),
    "signup_confirmation": lambda s: magic_link_email(
        s, "ada@example.com", SAMPLE_LINK, new_user=True, first_name="Ada"
    ),
    "test_email": lambda s: setup_check_email(
        s, "ada@example.com", "Fencepost <login@example.com>", "transactional", NOW
    ),
    "email_change_verify": lambda s: email_change_verify_email(
        s,
        "ada@example.com",
        "ada@new.example.com",
        "http://localhost:5173/email-change?token=SAMPLE-TOKEN",
        15,
    ),
    "email_change_notice": lambda s: email_change_notice_email(
        s, "ada@example.com", "ada@new.example.com", NOW
    ),
    "email_change_taken": lambda s: email_change_taken_email(s, "ada@new.example.com"),
    "member_invite": lambda s: member_invite_email(
        s, "grace@example.com", "Example GmbH", "ada@example.com", "admin"
    ),
    "weekly_digest": _digest,
    "alert-new_family": lambda s: alert_email(
        s,
        "new_family",
        "example.com",
        "New/updated bot families in the catalog: gptbot, claude-searchbot",
        {"families": ["gptbot", "claude-searchbot"]},
        NOW,
    ),
    "alert-spike": lambda s: alert_email(
        s,
        "spike",
        "example.com",
        "Traffic spike on site_demo: 1000 decisions in the last hour vs trailing avg 100",
        {"decisions": 1000, "trailing_avg": 100.0},
        NOW,
    ),
    "alert-block_rate": lambda s: alert_email(
        s,
        "block_rate",
        "example.com",
        "Block-rate jump on site_demo: 31.0% in the last hour vs trailing 4.2%",
        {"block_rate": 0.31, "trailing_rate": 0.042},
        NOW,
    ),
    "low_confidence": _low_confidence,
    "anomaly": _anomaly,
    "content_theft": _content_theft,
    "payment_failed": lambda s: payment_failed_email(
        s,
        "Example GmbH",
        "growth",
        NOW + timedelta(days=s.grace_days),
        amount_cents=7_900,
        currency="eur",
        invoice_url="https://invoice.stripe.local/i/sample",
    ),
    "trial_ending": lambda s: trial_ending_email(
        s, "Example GmbH", "growth", NOW + timedelta(days=3), NOW
    ),
    "invoice_paid": lambda s: invoice_paid_email(
        s,
        "Example GmbH",
        7_900,
        currency="eur",
        invoice_number="FP-2026-0042",
        period=(datetime(2026, 9, 12), datetime(2026, 10, 12)),
        invoice_url="https://invoice.stripe.local/i/sample",
    ),
    "legal_update": lambda s: legal_update_email(
        s,
        document="privacy",
        version="2026-11-02",
        locale="both",
        summaries={
            "de": "Wir nennen jetzt den E-Mail-Versanddienstleister der Anmeldelinks "
            "(Resend, USA; EU-Standardvertragsklauseln).",
            "en": "We now name the email provider that sends sign-in links (Resend, USA; EU "
            "standard contractual clauses).",
        },
        effective_at=datetime(2026, 12, 1),
    ),
    "legal_update-en": lambda s: legal_update_email(
        s,
        document="terms",
        version="2026-11-02",
        locale="en",
        summaries={"en": "Overage is billed per started 1M requests."},
        effective_at=datetime(2026, 12, 1),
    ),
    "invoice_paid-recovered": lambda s: invoice_paid_email(
        s,
        "Example GmbH",
        7_900,
        currency="eur",
        invoice_number="FP-2026-0043",
        recovered=True,
    ),
}


def render_sample(name: str, settings: Settings | None = None) -> RenderedEmail:
    if name not in SAMPLES:
        raise KeyError(f"unknown sample {name!r}; one of: {', '.join(SAMPLES)}")
    return SAMPLES[name](settings or preview_settings())
