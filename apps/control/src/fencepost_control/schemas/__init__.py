"""Pydantic request/response schemas."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

Action = Literal["allow", "limit", "cache", "tarpit", "block"]
#: Policy actions: the five verdicts plus pay-per-crawl (beta) "charge".
PolicyAction = Literal["allow", "limit", "cache", "tarpit", "block", "charge"]
Mode = Literal["monitor", "enforce"]
Plan = Literal["free", "starter", "growth", "agency"]
Role = Literal["owner", "admin", "member"]
AllowlistKind = Literal["ip", "asn", "ua", "agent_key"]
AlertKind = Literal["new_family", "spike", "block_rate"]


# --- auth ---
class MagicLinkRequest(BaseModel):
    email: EmailStr
    # Dashboard path to land on after sign-in; anything but a same-origin
    # relative path is replaced by the default (services/accounts.safe_next).
    next: str | None = Field(default=None, max_length=2000)
    # The dashboard's language, for the email to an address without an account.
    locale: str | None = Field(default=None, max_length=16)


class SignupRequest(BaseModel):
    """Sign-up step 1: the account. Nothing is stored until the link is opened."""

    email: str = Field(min_length=3, max_length=320)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    accept_terms: bool
    # Newsletter / product updates: optional, separate, off by default.
    marketing_opt_in: bool = False
    next: str | None = Field(default=None, max_length=2000)
    # The plan picked on the pricing page: stored on the first org as
    # ``intended_plan`` so the onboarding wizard can finish with its checkout.
    plan: Plan | None = None
    # The dashboard's language: the confirmation email and the new account use it.
    locale: str | None = Field(default=None, max_length=16)


JobRole = Literal["developer", "cto", "marketing", "agency", "founder", "other"]
CompanySize = Literal["1", "2-10", "11-50", "51-200", "200+"]
Goal = Literal["stop_ai_training", "cut_server_costs", "clean_analytics", "monetize", "exploring"]


class CompanyRequest(BaseModel):
    """Sign-up step 2: the company (after the address is proven).

    ``first_name``/``last_name`` and ``accept_terms`` are only required from
    accounts that do not have them yet (a sign-in link or GitHub created them).
    """

    company_name: str = Field(min_length=1, max_length=200)
    website: str = Field(min_length=1, max_length=255)
    country: str = Field(min_length=2, max_length=2)
    vat_id: str | None = Field(default=None, max_length=32)
    job_role: JobRole
    company_size: CompanySize
    primary_goals: list[Goal] = Field(default_factory=list, max_length=5)
    heard_about: str | None = Field(default=None, max_length=500)
    plan: Plan | None = None
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    accept_terms: bool | None = None
    marketing_opt_in: bool | None = None


class ProfileUpdate(BaseModel):
    """Settings → Profile. Omitted fields stay as they are."""

    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    job_role: JobRole | None = None
    heard_about: str | None = Field(default=None, max_length=500)
    marketing_opt_in: bool | None = None
    # Notification emails (alerts, digests): false = unsubscribed.
    notification_emails: bool | None = None
    # IANA zone name ("Europe/Vienna"); "" clears it (= follow the browser).
    timezone: str | None = Field(default=None, max_length=64)


class MeUpdate(BaseModel):
    """``PATCH /auth/me``. ``locale``: "en" | "de", null = follow the browser."""

    locale: Literal["en", "de"] | None = None


class UnsubscribeRequest(BaseModel):
    token: str = Field(min_length=1, max_length=2000)


class VerifyRequest(BaseModel):
    token: str = Field(min_length=1, max_length=4000)


class MeOut(BaseModel):
    id: str
    email: str
    name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    job_role: str | None = None
    heard_about: str | None = None
    email_verified_at: str | None = None
    marketing_opt_in: bool = False
    marketing_opt_in_at: str | None = None
    notification_emails: bool = True
    is_admin: bool = False
    # Sign-up step 2 is still open: no org yet (the dashboard stays on it).
    needs_company: bool = False
    # No terms/privacy acceptance on record (sign-in link or GitHub created
    # the account); step 2 asks for it.
    consent_missing: bool = False
    orgs: list[dict[str, Any]]
    mfa_enabled: bool = False
    # An org requires two-factor and its deadline has passed: only enrolment
    # works until TOTP is on (services/org_mfa.py). ``mfa_deadline`` is the
    # earliest such deadline while TOTP is off (null otherwise).
    mfa_restricted: bool = False
    mfa_deadline: str | None = None
    # The session's CSRF token, for a dashboard on another origin (middleware.py).
    csrf_token: str | None = None
    # When the dashboard tour was finished or dismissed; null = show it.
    tour_completed_at: str | None = None
    # "en" | "de"; null = the dashboard follows the browser (services/locale.py).
    locale: str | None = None
    # IANA zone for dates in the dashboard; null = the browser's zone.
    timezone: str | None = None
    # An email change waiting for its link: {"email", "expires_at"}.
    pending_email: dict[str, str | None] | None = None


class TourRequest(BaseModel):
    state: Literal["done", "dismissed"]


class MfaCode(BaseModel):
    """A 6-digit TOTP code, or a recovery code (``xxxxx-xxxxx``) where allowed."""

    code: str = Field(min_length=6, max_length=32)


# --- orgs / members ---
class OrgCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    region: str = "eu"


class OrgUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    region: str | None = None
    # The onboarding wizard's plan step lets the user change their mind.
    intended_plan: Plan | None = None
    # Settings → Company (validated like sign-up step 2; "" clears vat_id).
    website: str | None = Field(default=None, max_length=255)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    vat_id: str | None = Field(default=None, max_length=32)
    company_size: CompanySize | None = None
    primary_goals: list[Goal] | None = Field(default=None, max_length=5)


class OrgOut(BaseModel):
    id: str
    name: str
    plan: str
    intended_plan: str | None = None
    region: str
    country: str | None = None
    vat_id: str | None = None
    website: str | None = None
    company_size: str | None = None
    primary_goals: list[str] | None = None
    trial_ends_at: datetime | None
    grace_until: datetime | None
    spend_cap_cents: int | None
    created_at: datetime

    model_config = {"from_attributes": True}


class MemberInvite(BaseModel):
    email: EmailStr
    role: Role = "member"
    # The inviter's language, for an invitee without an account.
    locale: str | None = Field(default=None, max_length=16)


class MemberRoleUpdate(BaseModel):
    role: Role


class MemberOut(BaseModel):
    user_id: str
    email: str
    role: str


class MgmtTokenCreate(BaseModel):
    """``expires_at`` (future datetime, or ``"never"``) or ``expires_in_days``.

    Neither given → FENCEPOST_MGMT_TOKEN_DEFAULT_DAYS (90). ``"never"`` must be
    asked for explicitly.
    """

    name: str = Field(min_length=1, max_length=200)
    expires_at: datetime | Literal["never"] | None = None
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class MgmtTokenOut(BaseModel):
    id: str
    name: str
    prefix: str
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None = None

    model_config = {"from_attributes": True}


# --- sites ---
class SiteCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    domains: list[str] = Field(default_factory=list)
    default_mode: Mode = "monitor"
    # None → the org's default region. Fixed once the site stores anything
    # (services/regions.py).
    data_region: str | None = None


class SiteUpdate(BaseModel):
    name: str | None = None
    domains: list[str] | None = None
    default_mode: Mode | None = None
    # Not writable: a site's status follows billing (grace, suspension) and the
    # admin panel; the API refuses the field instead of ignoring it.
    status: Any = None
    # Accepted only while the site has stored nothing (services/regions.py).
    data_region: str | None = None


class SiteOut(BaseModel):
    id: str
    org_id: str
    name: str
    domains: list[str]
    default_mode: str
    data_region: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


# --- api keys ---
class ApiKeyCreate(BaseModel):
    type: Literal["live", "test"] = "live"


class ApiKeyOut(BaseModel):
    id: str
    site_id: str
    prefix: str
    type: str
    rotated_from: str | None
    expires_at: datetime | None
    last_seen_at: datetime | None
    last_seen_host: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ApiKeyWithSecret(ApiKeyOut):
    secret: str  # returned exactly once, at creation/rotation


# --- policies ---
class RouteRuleIn(BaseModel):
    pattern: str = Field(min_length=1, max_length=500)
    mode: Mode | None = None
    actions: dict[str, PolicyAction] = Field(default_factory=dict)
    # Pay-per-crawl prices (USD/request) per group; validated by the compiler.
    prices: dict[str, float] | None = None


class ChargeIn(BaseModel):
    """Pay-per-crawl (beta) pricing; see services/policy_compiler.py."""

    default_price_usd: float | None = None
    prices: dict[str, float] = Field(default_factory=dict)
    fallback: Action = "block"


class PolicyAllowlistIn(BaseModel):
    kind: AllowlistKind
    value: str


class PolicyDraft(BaseModel):
    default_mode: Mode = "monitor"
    default_actions: dict[str, PolicyAction] = Field(default_factory=dict)
    family_actions: dict[str, PolicyAction] = Field(default_factory=dict)
    routes: list[RouteRuleIn] = Field(default_factory=list)
    allowlist: list[PolicyAllowlistIn] = Field(default_factory=list)
    charge: ChargeIn | None = None


class PolicyOut(BaseModel):
    id: str
    site_id: str
    version: int
    compiled_json: dict[str, Any] | None
    created_by: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


# --- allowlist ---
class AllowlistCreate(BaseModel):
    kind: AllowlistKind
    value: str = Field(min_length=1, max_length=500)
    note: str | None = None
    expires_at: datetime | None = None


class AllowlistOut(BaseModel):
    id: str
    site_id: str
    kind: str
    value: str
    note: str | None
    expires_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


# --- bot families ---
class BotFamilyOut(BaseModel):
    id: str
    operator: str
    purpose: str
    ua_tokens: list[str]
    ip_ranges: list[str]
    verify_method: str
    doc_url: str | None
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- usage ---
class UsageRowOut(BaseModel):
    site_id: str
    hour: datetime
    decisions: int
    fastpath: int
    blocked: int
    limited: int
    cached: int

    model_config = {"from_attributes": True}


class UsageCounterIn(BaseModel):
    site_id: str
    hour: datetime
    decisions: int = 0
    fastpath: int = 0
    blocked: int = 0
    limited: int = 0
    cached: int = 0


class HeartbeatIn(BaseModel):
    site_id: str = Field(max_length=40)
    seen_at: datetime


class HeartbeatsIn(BaseModel):
    sites: list[HeartbeatIn] = Field(max_length=10_000)


# --- alerts ---
class AlertRuleCreate(BaseModel):
    kind: AlertKind
    threshold: float | None = None
    destinations: list[dict[str, Any]] = Field(default_factory=list)
    enabled: bool = True


class AlertRuleUpdate(BaseModel):
    threshold: float | None = None
    destinations: list[dict[str, Any]] | None = None
    enabled: bool | None = None


class AlertRuleOut(BaseModel):
    id: str
    site_id: str
    kind: str
    threshold: float | None
    destinations: list[dict[str, Any]]
    enabled: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AlertEventOut(BaseModel):
    id: str
    rule_id: str
    site_id: str
    kind: str
    message: str
    payload: dict[str, Any]
    fired_at: datetime

    model_config = {"from_attributes": True}


# --- billing ---
class CheckoutRequest(BaseModel):
    plan: Literal["starter", "growth", "agency"]
    # Where "← Back" in Checkout lands: the Billing screen or the onboarding
    # wizard's plan step. Success always returns to /billing?status=success.
    return_to: Literal["billing", "onboarding"] = "billing"


class SpendCapRequest(BaseModel):
    spend_cap_cents: int | None = Field(default=None, ge=0)


class PortalRequest(BaseModel):
    """Open the Customer Portal; ``plan`` deep-links to confirming that plan change."""

    plan: Literal["starter", "growth", "agency"] | None = None


class DashSpendCapRequest(BaseModel):
    spendCapCents: int | None = Field(default=None, ge=0, le=100_000_000)


class FakeCardIn(BaseModel):
    number: str = Field(default="", max_length=32)
    exp_month: int | str = ""
    exp_year: int | str = ""
    cvc: str = Field(default="", max_length=8)


class FakeCheckoutPayIn(BaseModel):
    email: str = Field(default="", max_length=320)
    name: str = Field(default="", max_length=200)
    country: str = Field(default="", max_length=2)
    vat_id: str = Field(default="", max_length=20)
    card: FakeCardIn = Field(default_factory=FakeCardIn)


class FakeCardUpdateIn(BaseModel):
    card: FakeCardIn = Field(default_factory=FakeCardIn)


class FakeAuthenticateIn(BaseModel):
    approve: bool


class FakePlanIn(BaseModel):
    plan: Literal["starter", "growth", "agency"]
