"""SQLAlchemy 2.0 typed models.

Designed for Postgres but portable to SQLite (JSON columns instead of arrays,
naive-UTC datetimes, string enums as plain strings with app-level validation).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from fencepost_control.db import Base, new_id, utcnow

PLAN_NAMES = ("free", "starter", "growth", "agency")
ROLES = ("owner", "admin", "member")
SITE_MODES = ("monitor", "enforce")
SITE_STATUSES = ("active", "suspended")
KEY_TYPES = ("live", "test")
ALLOWLIST_KINDS = ("ip", "asn", "ua", "agent_key")
ALERT_KINDS = (
    "new_family",
    "spike",
    "block_rate",
    "low_confidence",
    "weekly_digest",
    "anomaly",
    "content_theft",
)
#: Kinds evaluate_alerts checks against usage counters and delivers to the
#: rule's destinations. The other kinds are fired by their own scheduled scans
#: (one rule per site, owner email); there ``enabled`` pauses the scan.
EVALUATED_ALERT_KINDS = ("new_family", "spike", "block_rate")
ALERT_DESTINATION_KINDS = ("email", "slack", "webhook")
# Sign-up step 2 (services/signup.py validates against these).
COMPANY_SIZES = ("1", "2-10", "11-50", "51-200", "200+")
JOB_ROLES = ("developer", "cto", "marketing", "agency", "founder", "other")
PRIMARY_GOALS = ("stop_ai_training", "cut_server_costs", "clean_analytics", "monetize", "exploring")


class Org(Base):
    __tablename__ = "orgs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("org"))
    name: Mapped[str] = mapped_column(String(200))
    plan: Mapped[str] = mapped_column(String(20), default="free")
    stripe_customer_id: Mapped[str | None] = mapped_column(String(100))
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(100))
    region: Mapped[str] = mapped_column(String(20), default="eu")
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime())
    grace_until: Mapped[datetime | None] = mapped_column(DateTime())
    spend_cap_cents: Mapped[int | None] = mapped_column(Integer())
    # Mirror of the Stripe subscription, kept current by the webhook
    # (services/jobs.apply_stripe_event) so the Billing screen needs no Stripe call.
    subscription_status: Mapped[str | None] = mapped_column(String(30))
    cancel_at_period_end: Mapped[bool] = mapped_column(default=False, server_default=false())
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime())
    # Opt-in (default OFF) to benchmarks + policy recommendations: give-to-get —
    # only consenting orgs' sites feed the k-anonymous cohort aggregates, and
    # only consenting orgs can read them (services/benchmarks.py).
    share_benchmarks: Mapped[bool] = mapped_column(default=False, server_default=false())
    # The plan chosen on the pricing page before sign-up (services/accounts.py),
    # shown by the onboarding wizard's plan step; never the billed plan.
    intended_plan: Mapped[str | None] = mapped_column(String(20))
    # Company details from sign-up step 2 (editable in Settings → Company).
    # Billing address and tax details are collected at checkout, not here.
    country: Mapped[str | None] = mapped_column(String(2))  # ISO 3166-1 alpha-2
    vat_id: Mapped[str | None] = mapped_column(String(20))  # normalised, pattern-checked only
    website: Mapped[str | None] = mapped_column(String(255))  # bare domain
    company_size: Mapped[str | None] = mapped_column(String(10))  # COMPANY_SIZES
    primary_goals: Mapped[list[str] | None] = mapped_column(JSON)  # PRIMARY_GOALS
    # Admin panel (admin/): suspended by an operator (sites suspended too, the
    # org's API refused); the plan was set by an operator, not by Stripe.
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime())
    plan_override_at: Mapped[datetime | None] = mapped_column(DateTime())
    # Org-wide "require two-factor" (services/org_mfa.py): set by an owner who
    # has TOTP; members without it are limited to enrolment once
    # ``mfa_required_at + mfa_grace_days`` has passed.
    mfa_required_at: Mapped[datetime | None] = mapped_column(DateTime())
    mfa_grace_days: Mapped[int] = mapped_column(Integer(), default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    sites: Mapped[list["Site"]] = relationship(back_populates="org")
    memberships: Mapped[list["Membership"]] = relationship(back_populates="org")


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("usr"))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    # Display name, kept as "first last" for everything that predates the split.
    name: Mapped[str | None] = mapped_column(String(200))
    first_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    job_role: Mapped[str | None] = mapped_column(String(20))  # JOB_ROLES
    heard_about: Mapped[str | None] = mapped_column(Text())
    # Set when the address was proven (a sign-in link opened, GitHub's verified email).
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime())
    # Newsletter / product updates: separate from the terms, off by default.
    marketing_opt_in: Mapped[bool] = mapped_column(default=False, server_default=false())
    marketing_opt_in_at: Mapped[datetime | None] = mapped_column(DateTime())
    # Operator access (the admin host); granted from FENCEPOST_ADMIN_EMAILS.
    is_admin: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    # TOTP (services/mfa.py): the secret is Fernet-encrypted with a key derived
    # from FENCEPOST_SECRET_KEY. Set but not enabled = enrollment in progress.
    totp_secret: Mapped[str | None] = mapped_column(String(500))
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime())
    # Last accepted 30-second step: a code is never accepted twice.
    totp_last_step: Mapped[int | None] = mapped_column(Integer())
    # The dashboard's first-login tour was finished or dismissed (POST /auth/tour);
    # null = the dashboard shows it on the next sign-in.
    tour_completed_at: Mapped[datetime | None] = mapped_column(DateTime())
    # Suspended by an operator (admin panel): no sign-in, no session resolves.
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime())
    # Language of the app and of every email to this user ("en" | "de");
    # null = follow the browser, emails in English (services/locale.py).
    locale: Mapped[str | None] = mapped_column(String(5))
    # IANA zone name (Settings → Language and region); null = the browser's zone.
    timezone: Mapped[str | None] = mapped_column(String(64))

    memberships: Mapped[list["Membership"]] = relationship(back_populates="user")


class EmailSuppression(Base):
    """An address that unsubscribed from notification emails (one-click or Settings)."""

    __tablename__ = "email_suppressions"

    email: Mapped[str] = mapped_column(String(320), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)


#: Notification emails a user can turn off one by one (Settings → Notifications).
#: Sign-in, security and billing mail (payment failed, invoice paid) is never
#: optional. The one-click List-Unsubscribe (email_suppressions) turns all off.
NOTIFICATION_KINDS = (
    "new_family",
    "spike",
    "block_rate",
    "low_confidence",
    "anomaly",
    "content_theft",
    "weekly_digest",
    "trial_ending",
)


class NotificationPreference(Base):
    """One switched notification kind of a user; no row = the kind is on."""

    __tablename__ = "notification_preferences"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), primary_key=True)  # NOTIFICATION_KINDS
    enabled: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)


class PendingEmailChange(Base):
    """A requested change of a user's address, waiting for the link sent to the new one.

    Only the sha256 of the link token is stored; the link works once
    (``used_at``) until ``expires_at``. A new request replaces the old one.
    """

    __tablename__ = "pending_email_changes"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("eml"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    new_email: Mapped[str] = mapped_column(String(320))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime())
    used_at: Mapped[datetime | None] = mapped_column(DateTime())
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime())


class UserSession(Base):
    """A server-side dashboard session; the cookie only carries its signed id.

    Only the sha256 of the id is stored. Logout sets ``revoked_at``, so a copied
    cookie stops working at once; every request checks revocation and expiry.
    """

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("ses"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_agent: Mapped[str | None] = mapped_column(String(200))
    # The /24 or /48 network the session was created from (services/signup.ip_prefix).
    ip_prefix: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime())
    # When this session last passed the TOTP step (sign-in or the admin
    # panel's step-up); the admin API needs it fresh (admin_session_max_age).
    mfa_verified_at: Mapped[datetime | None] = mapped_column(DateTime())


class MfaRecoveryCode(Base):
    """One-time TOTP recovery code (sha256 only, like API keys)."""

    __tablename__ = "mfa_recovery_codes"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("mrc"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    used_at: Mapped[datetime | None] = mapped_column(DateTime())


class MagicLinkRedemption(Base):
    """A redeemed sign-in link's nonce: a link works exactly once.

    Rows only matter while the link could still verify (magic_link_max_age);
    older ones are pruned on the next redemption.
    """

    __tablename__ = "magic_link_redemptions"

    nonce: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320))
    used_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, index=True)


class Membership(Base):
    __tablename__ = "memberships"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), default="member")

    user: Mapped[User] = relationship(back_populates="memberships")
    org: Mapped[Org] = relationship(back_populates="memberships")


class Site(Base):
    __tablename__ = "sites"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("site"))
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    domains: Mapped[list[str]] = mapped_column(JSON, default=list)
    default_mode: Mapped[str] = mapped_column(String(20), default="monitor")
    data_region: Mapped[str] = mapped_column(String(20), default="eu")
    status: Mapped[str] = mapped_column(String(20), default="active")
    # Editable parts of the managed llms.txt (title/summary/sections); see services/llms_txt.
    llms_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # Last authenticated SDK call (decide, events, tables) as reported by
    # decide's heartbeat flush; see services/heartbeat.py.
    sdk_last_seen_at: Mapped[datetime | None] = mapped_column(DateTime())
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    org: Mapped[Org] = relationship(back_populates="sites")
    api_keys: Mapped[list["ApiKey"]] = relationship(back_populates="site")


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("key"))
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    prefix: Mapped[str] = mapped_column(String(12))
    hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    type: Mapped[str] = mapped_column(String(10), default="live")
    rotated_from: Mapped[str | None] = mapped_column(String(40))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime())
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime())
    last_seen_host: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    site: Mapped[Site] = relationship(back_populates="api_keys")


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("pol"))
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    version: Mapped[int] = mapped_column(Integer(), default=0)
    is_draft: Mapped[bool] = mapped_column(default=False)
    compiled_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_by: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    route_rules: Mapped[list["RouteRule"]] = relationship(back_populates="policy")


class RouteRule(Base):
    __tablename__ = "route_rules"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("rr"))
    policy_id: Mapped[str] = mapped_column(ForeignKey("policies.id"), index=True)
    pattern: Mapped[str] = mapped_column(String(500))
    order: Mapped[int] = mapped_column(Integer(), default=0)
    actions_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    mode: Mapped[str] = mapped_column(String(20), default="monitor")

    policy: Mapped[Policy] = relationship(back_populates="route_rules")


class AllowlistEntry(Base):
    __tablename__ = "allowlist"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("al"))
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    value: Mapped[str] = mapped_column(String(500))
    note: Mapped[str | None] = mapped_column(Text())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime())
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)


class BotFamily(Base):
    __tablename__ = "bot_families"

    id: Mapped[str] = mapped_column(String(60), primary_key=True)  # slug, e.g. "gptbot"
    operator: Mapped[str] = mapped_column(String(120))
    purpose: Mapped[str] = mapped_column(String(40))  # search_engine/ai_training/ai_search/ai_agent
    ua_tokens: Mapped[list[str]] = mapped_column(JSON, default=list)
    ip_ranges: Mapped[list[str]] = mapped_column(JSON, default=list)
    verify_method: Mapped[str] = mapped_column(String(40), default="ua")
    doc_url: Mapped[str | None] = mapped_column(String(500))
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)


class UsageHourly(Base):
    __tablename__ = "usage_hourly"

    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), primary_key=True)
    hour: Mapped[datetime] = mapped_column(DateTime(), primary_key=True)
    decisions: Mapped[int] = mapped_column(Integer(), default=0)
    fastpath: Mapped[int] = mapped_column(Integer(), default=0)
    blocked: Mapped[int] = mapped_column(Integer(), default=0)
    limited: Mapped[int] = mapped_column(Integer(), default=0)
    cached: Mapped[int] = mapped_column(Integer(), default=0)

    __table_args__ = (Index("ix_usage_hourly_hour", "hour"),)


class AlertRule(Base):
    __tablename__ = "alert_rules"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("alr"))
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # one of ALERT_KINDS
    threshold: Mapped[float | None] = mapped_column()  # multiplier / rate, kind-dependent
    destinations: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)


class AlertEvent(Base):
    __tablename__ = "alert_events"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("ale"))
    rule_id: Mapped[str] = mapped_column(ForeignKey("alert_rules.id"), index=True)
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text())
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    fired_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("aud"))
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    actor: Mapped[str] = mapped_column(String(320))  # user id/email or "system"/"mgmt-token"
    action: Mapped[str] = mapped_column(String(100))
    target: Mapped[str] = mapped_column(String(200))
    diff_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)


class MgmtToken(Base):
    __tablename__ = "mgmt_tokens"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("mgt"))
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    name: Mapped[str] = mapped_column(String(200), default="token")
    prefix: Mapped[str] = mapped_column(String(12))
    hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime())
    # NULL = never expires (only when asked for explicitly at creation).
    expires_at: Mapped[datetime | None] = mapped_column(DateTime())

    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_mgmt_tokens_org_name"),)


class OrgInvite(Base):
    """A pending invitation of an email address into an org (services/team.py).

    Only the sha256 of the link token is stored. Resending mints a new token
    (the old link stops working) and extends ``expires_at``.
    """

    __tablename__ = "org_invites"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("inv"))
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[str] = mapped_column(String(20), default="member")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    invited_by: Mapped[str] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    sent_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime())
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime())
    accepted_by: Mapped[str | None] = mapped_column(String(40))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime())


class AlertDestination(Base):
    """Where a site's alerts can go: an email address, a Slack incoming webhook
    or a generic HTTPS webhook (services/webhooks.py).

    Rules reference destinations as ``{"destination_id": ...}`` entries in
    ``AlertRule.destinations`` (services/alert_destinations.py); inline
    ``{"type": ..., "to"/"url": ...}`` entries from the management API keep working.
    """

    __tablename__ = "alert_destinations"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("dst"))
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    target: Mapped[str] = mapped_column(String(500))
    label: Mapped[str | None] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    # Webhooks only: the signing secret, Fernet-encrypted under a key derived
    # from FENCEPOST_SECRET_KEY. After a rotation the previous secret keeps
    # signing too (a second ``v1=``) until ``previous_secret_until``.
    secret_enc: Mapped[str | None] = mapped_column(String(300))
    previous_secret_enc: Mapped[str | None] = mapped_column(String(300))
    previous_secret_until: Mapped[datetime | None] = mapped_column(DateTime())
    secret_rotated_at: Mapped[datetime | None] = mapped_column(DateTime())


class WebhookDelivery(Base):
    """One attempt to POST an alert to a webhook destination (the delivery log).

    Only the last ``webhooks.LOG_KEEP`` attempts per destination are kept.
    """

    __tablename__ = "webhook_deliveries"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("whd"))
    destination_id: Mapped[str] = mapped_column(ForeignKey("alert_destinations.id"), index=True)
    event_id: Mapped[str] = mapped_column(String(40))  # the payload's id, same on every retry
    event_type: Mapped[str] = mapped_column(String(30))  # alert.fired | alert.test
    alert_kind: Mapped[str] = mapped_column(String(20))
    attempt: Mapped[int] = mapped_column(Integer(), default=1)
    ok: Mapped[bool] = mapped_column(default=False)
    status_code: Mapped[int | None] = mapped_column(Integer())
    error: Mapped[str | None] = mapped_column(String(300))
    duration_ms: Mapped[int] = mapped_column(Integer(), default=0)
    at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)


class WebhookOutbox(Base):
    """One alert waiting to reach one webhook destination (the durable delivery queue).

    Written in the transaction that fires the alert; the worker in the
    scheduler (services/webhook_queue.py) claims due rows, sends one attempt
    each, logs it as a ``webhook_deliveries`` row and reschedules or closes
    the row. ``status``: pending (no attempt yet), retrying (next attempt at
    ``next_attempt_at``), sending (claimed until ``lease_until``), done, failed.
    """

    __tablename__ = "webhook_outbox"
    __table_args__ = (
        UniqueConstraint("destination_id", "event_id", name="uq_webhook_outbox_event"),
        Index("ix_webhook_outbox_status_next", "status", "next_attempt_at"),
        Index("ix_webhook_outbox_status_finished", "status", "finished_at"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("who"))
    destination_id: Mapped[str] = mapped_column(ForeignKey("alert_destinations.id"), index=True)
    event_id: Mapped[str] = mapped_column(String(40))  # X-Fencepost-Delivery, same on retries
    event_type: Mapped[str] = mapped_column(String(30))
    alert_kind: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    attempts: Mapped[int] = mapped_column(Integer(), default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime())
    lease_token: Mapped[str | None] = mapped_column(String(40))
    last_error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime())


class ReportShare(Base):
    """An opt-in public bot report link for one site (see services/report.py).

    Only the sha256 of the link token is stored, like API keys. At most one
    share per site is active (``revoked_at IS NULL``); creating a new one
    revokes the previous one.
    """

    __tablename__ = "report_shares"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("rsh"))
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    prefix: Mapped[str] = mapped_column(String(12))
    range: Mapped[str] = mapped_column(String(8), default="7d")  # "7d" | "30d"
    show_name: Mapped[bool] = mapped_column(default=True)
    created_by: Mapped[str | None] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime())


class OrgBranding(Base):
    """White-label branding for an agency's client reports (services/whitelabel.py).

    One row per org; absent = Fencepost defaults. Values are validated by the
    service (https-only logo URL, hex accent with a contrast floor on white,
    footer <= 140 chars); ``hide_badge`` is only honoured on the agency plan,
    both when saving and again when rendering (a downgrade brings it back).
    """

    __tablename__ = "org_branding"

    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(String(80))
    logo_url: Mapped[str | None] = mapped_column(String(500))
    accent_color: Mapped[str | None] = mapped_column(String(7))  # "#rrggbb"
    footer_text: Mapped[str | None] = mapped_column(String(140))
    hide_badge: Mapped[bool] = mapped_column(default=False, server_default=false())
    updated_by: Mapped[str | None] = mapped_column(String(320))
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)


class SavedFilter(Base):
    """A named Traffic-screen filter set ("saved view") of one site.

    ``query`` is the canonical query string (only known filter keys, values
    validated; services/saved_filters.py). Names are unique per site.
    """

    __tablename__ = "saved_filters"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("svf"))
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    query: Mapped[str] = mapped_column(String(2000), default="")
    created_by: Mapped[str | None] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    __table_args__ = (UniqueConstraint("site_id", "name", name="uq_saved_filters_site_name"),)


class FakeStripeObject(Base):
    """One object of the offline FakeStripe gateway (services/fake_stripe.py).

    Only written while no FENCEPOST_STRIPE_SECRET_KEY is set. ``data`` is the
    object as Stripe's API would return it (customer, checkout.session,
    subscription, invoice, billing_portal.session, event, meter_event), so the
    webhook events built from it have Stripe's exact shapes.
    """

    __tablename__ = "fake_stripe_objects"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    object: Mapped[str] = mapped_column(String(40))
    customer: Mapped[str | None] = mapped_column(String(80))
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)

    __table_args__ = (Index("ix_fake_stripe_objects_object_customer", "object", "customer"),)


LEGAL_DOCUMENTS = ("imprint", "terms", "privacy")
#: Documents a user accepts (a material change asks for re-acceptance).
CONSENT_DOCUMENTS = ("terms", "privacy")
LEGAL_LOCALES = ("de", "en")
#: The ``version`` of the one editable draft per (document, locale).
DRAFT_VERSION = "draft"


class LegalDocument(Base):
    """One version of a legal text in one language (admin panel, services/legal.py).

    ``body`` is the dashboard's structured ``LegalDoc`` (title, lead, sections
    of typed blocks; apps/dashboard/src/lib/legal/types.ts) with ``{{key}}``
    placeholders for the company profile. A publish writes one ``published``
    row per locale under the same version; the draft row (version
    ``"draft"``) is edited in place. ``published_by`` is a user id without a
    foreign key, so deleting that user never deletes legal history.
    """

    __tablename__ = "legal_documents"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("lgd"))
    document: Mapped[str] = mapped_column(String(20))
    locale: Mapped[str] = mapped_column(String(5))
    version: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    body: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    summary_of_changes: Mapped[str | None] = mapped_column(Text())
    material_change: Mapped[bool] = mapped_column(default=False, server_default=false())
    effective_at: Mapped[datetime | None] = mapped_column(DateTime())
    published_at: Mapped[datetime | None] = mapped_column(DateTime())
    published_by: Mapped[str | None] = mapped_column(String(40))
    updated_by: Mapped[str | None] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint("document", "locale", "version", name="uq_legal_documents_version"),
        Index("ix_legal_documents_document_status", "document", "status"),
    )


class CompanyProfile(Base):
    """The operator's details (Impressum, email footer, trust section); one row ``default``.

    ``data`` uses the keys of apps/dashboard/src/lib/legal/company.ts; a key
    left out falls back to that file (website) or FENCEPOST_COMPANY_* (emails).
    """

    __tablename__ = "company_profile"

    id: Mapped[str] = mapped_column(String(20), primary_key=True, default="default")
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_by: Mapped[str | None] = mapped_column(String(320))
    updated_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, onupdate=utcnow)


class LegalConsent(Base):
    """A user accepted a version of the terms or the privacy policy.

    Shape agreed with the registration work (auth-pro): ``ip_prefix`` is the
    /24 (IPv4) or /48 (IPv6), never the address; ``source`` is ``signup``,
    ``reaccept`` or ``github``.
    """

    __tablename__ = "legal_consents"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("lgc"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    document: Mapped[str] = mapped_column(String(20))
    version: Mapped[str] = mapped_column(String(40))
    accepted_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    ip_prefix: Mapped[str | None] = mapped_column(String(64))
    user_agent_hash: Mapped[str | None] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(20), default="signup")


class LegalBroadcast(Base):
    """The informational email about a material change, to every chosen recipient.

    Recipients are snapshotted when it is queued (services/broadcast.py);
    ``status``: queued → running → done (or ``paused`` by an operator).
    """

    __tablename__ = "legal_broadcasts"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("lbc"))
    document: Mapped[str] = mapped_column(String(20))
    version: Mapped[str] = mapped_column(String(40))
    audience: Mapped[str] = mapped_column(String(20))  # "all" | "owners"
    status: Mapped[str] = mapped_column(String(20), default="queued")
    total: Mapped[int] = mapped_column(Integer(), default=0)
    created_by: Mapped[str | None] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime())


class LegalBroadcastRecipient(Base):
    """One recipient of a broadcast. At most one row per (user, document, version):
    a user is never told twice about the same version, whatever the broadcast."""

    __tablename__ = "legal_broadcast_recipients"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("lbr"))
    broadcast_id: Mapped[str] = mapped_column(ForeignKey("legal_broadcasts.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    locale: Mapped[str] = mapped_column(String(5), default="both")
    document: Mapped[str] = mapped_column(String(20))
    version: Mapped[str] = mapped_column(String(40))
    # pending → sending → sent | failed (sending left over by a crash: failed,
    # never re-sent automatically — it may have gone out).
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempts: Mapped[int] = mapped_column(Integer(), default=0)
    error: Mapped[str | None] = mapped_column(String(500))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime())

    __table_args__ = (
        UniqueConstraint(
            "user_id", "document", "version", name="uq_legal_broadcast_recipients_user_version"
        ),
    )


class AdminAudit(Base):
    """Every write through the admin API: who, what, before/after (admin/audit.py).

    Not ``audit_log``: that one is org-scoped (its org_id is required) and
    cascades with the org; operator actions must outlive what they touched.
    """

    __tablename__ = "admin_audit"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("adm"))
    actor_id: Mapped[str] = mapped_column(String(40))
    actor_email: Mapped[str] = mapped_column(String(320))
    action: Mapped[str] = mapped_column(String(100))
    target_type: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[str] = mapped_column(String(80))
    before_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    after_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    note: Mapped[str | None] = mapped_column(Text())
    at: Mapped[datetime] = mapped_column(DateTime(), default=utcnow, index=True)

    __table_args__ = (Index("ix_admin_audit_target", "target_type", "target_id"),)


__all__ = [
    "AdminAudit",
    "CONSENT_DOCUMENTS",
    "CompanyProfile",
    "EmailSuppression",
    "DRAFT_VERSION",
    "LEGAL_DOCUMENTS",
    "LEGAL_LOCALES",
    "LegalBroadcast",
    "LegalBroadcastRecipient",
    "LegalConsent",
    "LegalDocument",
    "ALERT_DESTINATION_KINDS",
    "ALERT_KINDS",
    "ALLOWLIST_KINDS",
    "KEY_TYPES",
    "PLAN_NAMES",
    "ROLES",
    "SITE_MODES",
    "SITE_STATUSES",
    "AlertEvent",
    "AlertRule",
    "AlertDestination",
    "AllowlistEntry",
    "ApiKey",
    "AuditLog",
    "BotFamily",
    "EVALUATED_ALERT_KINDS",
    "FakeStripeObject",
    "MagicLinkRedemption",
    "Membership",
    "NOTIFICATION_KINDS",
    "NotificationPreference",
    "PendingEmailChange",
    "MfaRecoveryCode",
    "MgmtToken",
    "Org",
    "OrgBranding",
    "OrgInvite",
    "Policy",
    "ReportShare",
    "RouteRule",
    "SavedFilter",
    "Site",
    "UsageHourly",
    "User",
    "UserSession",
    "WebhookDelivery",
    "WebhookOutbox",
]
