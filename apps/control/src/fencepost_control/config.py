"""Application settings (env-prefixed FENCEPOST_).

Values come from the environment, then from ``.env`` in the working directory
(``apps/control/.env`` for ``uv run``/``pnpm dev:split``; Docker Compose passes
the same file through ``env_file``). ``FENCEPOST_ENV_FILE`` points elsewhere;
an empty value reads no file at all (the test suites do that).
"""

import os
from functools import lru_cache

from pydantic import ValidationInfo, field_validator
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

DEV_SECRET_KEY = "dev-secret-change-me"
DEV_INTERNAL_TOKEN = "dev-internal-token"
# Environments that may run with the shipped dev secrets (the lab included).
DEV_ENVIRONMENTS = frozenset({"dev", "test"})


class _DotEnvWithoutBlanks(DotEnvSettingsSource):
    """``FOO=`` in the .env file means "not set" (the .env.example ships them
    blank); an empty value in the real environment still counts."""

    def _load_env_vars(self):
        return {k: v for k, v in super()._load_env_vars().items() if v not in (None, "")}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FENCEPOST_", env_file=".env", extra="ignore")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        dotenv = _DotEnvWithoutBlanks(
            settings_cls,
            env_file=getattr(dotenv_settings, "env_file", None),
            env_file_encoding=getattr(dotenv_settings, "env_file_encoding", None),
        )
        return init_settings, env_settings, dotenv, file_secret_settings

    @field_validator("*", mode="before")
    @classmethod
    def _blank_number_or_flag_is_default(cls, value, info: ValidationInfo):
        # Compose's env_file turns `FOO=` into an empty variable; for a flag
        # or a number that can only mean "not set".
        field = cls.model_fields.get(info.field_name or "")
        if value == "" and field is not None and field.annotation in (bool, int, float):
            return field.default
        return value

    # Fail closed: anything but an explicit dev/test runs with production
    # rules (no dev secrets, no dev_link sign-in links, Secure cookies, no
    # test fixtures). Local runs set FENCEPOST_ENVIRONMENT=dev
    # (scripts/dev-split.sh, the sim lab, apps/control/.env), tests use test.
    environment: str = "production"
    base_url: str = "http://localhost:8000"
    # The product's origin (app.<domain>): sign-in links, invites, Checkout
    # returns and every email link into the dashboard. The website's origin is
    # site_url below; one origin serving both is the default.
    dashboard_url: str = "http://localhost:5173"
    # The admin panel's origin (admin.<domain>): a CORS/CSRF origin and the
    # target of admin sign-in links. Empty → the admin panel lives at /admin
    # on the product's origin.
    admin_url: str = ""
    # Comma-separated addresses that are admins (bootstrap; users.is_admin
    # is the stored flag). Real addresses go into the owner's .env only.
    admin_emails: str = ""
    # The admin API needs a TOTP check on the session no older than this.
    admin_session_max_age: int = 60 * 60 * 8

    @property
    def admin_email_list(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}

    @property
    def admin_origin(self) -> str:
        """Where the admin panel is served (the product origin without an admin host)."""
        return (self.admin_url or self.dashboard_url).rstrip("/")

    database_url: str = "sqlite+aiosqlite:///./dev.db"
    auto_create_db: bool = True  # create tables at startup (dev/sqlite convenience)

    secret_key: str = DEV_SECRET_KEY
    session_cookie: str = "fp_session"
    session_max_age: int = 60 * 60 * 24 * 14  # 14 days
    magic_link_max_age: int = 60 * 15  # 15 minutes
    # Second login step for users with TOTP enabled (signed, HttpOnly cookie).
    mfa_challenge_max_age: int = 60 * 5

    internal_token: str = DEV_INTERNAL_TOKEN

    # Management tokens created without an explicit expiry get this lifetime;
    # "never" must be asked for explicitly in the create body.
    mgmt_token_default_days: int = 90

    # Rate limits (services/ratelimit.py). Redis when FENCEPOST_REDIS_URL is
    # set (shared across replicas), in-process memory otherwise.
    redis_url: str = ""
    rate_limit_enabled: bool = True
    # Requests to the session/management API per token or session per minute.
    rate_limit_api_per_minute: int = 600
    # Sign-in (magic link, OAuth start, MFA step) per client IP per 10 minutes.
    rate_limit_login_per_ip: int = 30
    # Magic links per email address per 15 minutes.
    rate_limit_login_per_email: int = 5
    # Public website endpoints (api/public.py): Scraper Radar scans per client
    # IP per 10 minutes, agency inquiries per client IP per hour.
    rate_limit_radar_per_ip: int = 20
    rate_limit_inquiry_per_ip: int = 5
    # Where the website's agency inquiry form is delivered (console emailer
    # until sending is switched on). Empty → company_email.
    agency_inquiry_to: str = ""
    # Proxies in front of the control plane that append to X-Forwarded-For.
    # 0 = use the socket peer address (never trust the header).
    trusted_proxy_hops: int = 0

    @property
    def secure_cookies(self) -> bool:
        """Secure + ``__Host-`` cookies everywhere but an explicit dev/test."""
        return self.environment not in DEV_ENVIRONMENTS

    @property
    def session_cookie_name(self) -> str:
        # __Host- needs Secure, Path=/ and no Domain: only possible over https.
        return f"__Host-{self.session_cookie}" if self.secure_cookies else self.session_cookie

    @property
    def csrf_cookie_name(self) -> str:
        return "__Host-fp_csrf" if self.secure_cookies else "fp_csrf"

    @property
    def mfa_cookie_name(self) -> str:
        return "__Host-fp_mfa" if self.secure_cookies else "fp_mfa"

    @property
    def trusted_origins(self) -> set[str]:
        """Origins allowed to send cookie-authenticated state-changing requests."""
        origins = {*self.cors_allowed_origins, self.base_url}
        return {o.rstrip("/").lower() for o in origins if o}

    @property
    def cors_allowed_origins(self) -> list[str]:
        """Browser origins for CORS: the configured list plus the app and the website."""
        found: list[str] = []
        for origin in (*self.cors_origin_list, self.dashboard_url, self.site_url, self.admin_url):
            origin = origin.rstrip("/")
            if origin and origin not in found:
                found.append(origin)
        return found

    @property
    def public_site_url(self) -> str:
        """The website's origin (Impressum links, public report URLs)."""
        return (self.site_url or self.dashboard_url).rstrip("/")

    # Email (services/emailer.py). Without a Resend key every message goes to
    # the console emailer. With a key, FENCEPOST_EMAIL_FROM is required (sign-in
    # links, invites, billing), e.g. "Fencepost <login@mail.example.com>" on a
    # domain verified in Resend.
    resend_api_key: str | None = None
    email_from: str = ""
    # Without a Resend key, outside dev/test the console emailer logs only
    # recipient and subject. 1 = log the whole message (sign-in links included)
    # as in dev: the first-account bootstrap without Resend ("Weg B" in the
    # Coolify guide). Whoever reads the logs can then sign in as anyone.
    console_emailer_unsafe: bool = False
    # Notifications (alerts, low-confidence, digest). Real sending needs BOTH
    # resend_api_key and alert_from; while either stays empty, notifications
    # go through the console-logging email path.
    alert_from: str = ""
    # Optional Reply-To on every message (a monitored inbox).
    email_reply_to: str = ""
    resend_api_url: str = "https://api.resend.com"
    email_timeout_seconds: float = 10.0
    email_max_attempts: int = 3
    # Minimum unsure-band (score 20–60) events per family×route per hour on
    # enforced traffic before a low-confidence email is composed.
    lowconf_min: int = 50
    # Weekly "Your week in bots" digest: the weekday it goes out, as an English
    # day name, case-insensitive ("monday"). Empty string disables the digest.
    # Delivery uses the same gated alert emailer as the low-confidence flow.
    digest_weekday: str = "monday"
    # The console emailer saves each email's HTML part here and logs the path.
    # Empty → <system temp dir>/fencepost-emails.
    email_outbox_dir: str = ""

    # Operator details for the email footer (Impressum, § 5 ECG / § 14 UGB).
    # Placeholders until the operator fills them; keep them in sync with
    # apps/dashboard/src/lib/legal/company.ts (the website's Impressum).
    company_name: str = "[Firmenname]"
    company_legal_form: str = "[Rechtsform, z. B. GmbH]"
    company_address: str = "[Straße Hausnummer], [PLZ] [Ort], Österreich"
    company_register: str = "[Firmenbuchnummer], [Firmenbuchgericht]"
    company_vat_id: str = "[UID-Nummer]"
    company_email: str = "[Kontakt-E-Mail]"
    # Public website (fencepost.dev): Impressum / privacy links in emails and
    # the public report share URLs (/r/<token>). Empty → dashboard_url, for a
    # deployment that serves website and product from one origin.
    site_url: str = ""

    # Slack alerts. Incoming-webhook destinations always work (Block/Allow are
    # signed URL buttons). Setting the signing secret of a Slack App with
    # interactivity enabled turns on POST /slack/interactions and makes alert
    # buttons interactive (per destination: {"interactive": false} opts out).
    # Empty (the default) → the interactions endpoint answers 503. Never logged.
    slack_signing_secret: str = ""
    # Hosts a Slack response_url may point at (comma-separated); anything else
    # is refused so a signed-but-odd payload cannot make us POST elsewhere.
    slack_response_hosts: str = "hooks.slack.com"

    @property
    def slack_response_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.slack_response_hosts.split(",") if h.strip()]

    # Generic webhook destinations (services/webhooks.py) only ever reach public
    # HTTPS addresses. Test fixture only: true also allows http:// and private,
    # loopback and link-local targets (the e2e suite's local receiver); the app
    # refuses to start with it outside dev/test.
    webhook_allow_private: bool = False
    # Durable alert-webhook queue (services/webhook_queue.py): every replica
    # runs a worker that polls the outbox this often; off → rows wait.
    webhook_worker: bool = True
    webhook_queue_interval: float = 5.0

    # Refuse sign-ups from throwaway-mail domains (services/signup.py).
    block_disposable_emails: bool = True

    github_client_id: str | None = None
    github_client_secret: str | None = None

    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None
    # Outside dev/test, running without Stripe keys must be asked for: FakeStripe
    # then sells nothing and POST /webhooks/stripe refuses every event.
    billing_offline: bool = False
    # Live only: let Stripe Tax compute VAT in Checkout (needs Stripe Tax set up
    # with an Austrian registration). Off → prices are charged as configured.
    stripe_automatic_tax: bool = False

    # Analytics stores per data region (services/regions.py). A site's stats are
    # read ONLY from its own region's store. FENCEPOST_CLICKHOUSE_URL is the eu
    # store (pre-region deployments keep working unchanged);
    # FENCEPOST_CLICKHOUSE_URL_EU overrides it, FENCEPOST_CLICKHOUSE_URL_US
    # enables the us region. Unset us → us sites get no live stats (never eu's).
    clickhouse_url: str | None = None
    clickhouse_url_eu: str | None = None
    clickhouse_url_us: str | None = None

    def insecure_defaults(self) -> list[str]:
        """Secrets still at their shipped dev value (refused outside dev/test)."""
        defaults = {
            "FENCEPOST_SECRET_KEY": (self.secret_key, DEV_SECRET_KEY),
            "FENCEPOST_INTERNAL_TOKEN": (self.internal_token, DEV_INTERNAL_TOKEN),
        }
        return [name for name, (value, dev) in defaults.items() if not value or value == dev]

    def clickhouse_urls(self) -> dict[str, str]:
        """region → ClickHouse URL for every configured region."""
        urls = {"eu": self.clickhouse_url_eu or self.clickhouse_url, "us": self.clickhouse_url_us}
        return {region: url for region, url in urls.items() if url}

    # Sim lab only: `python -m fencepost_control.seed` also creates this
    # management token for the demo org (hashed like any other), so the
    # install testbed can read the policy and the traffic API without a
    # browser session. Only ever seeded together with the demo org (dev/test
    # by default, `--demo` explicitly).
    seed_mgmt_token: str = ""

    # Test fixture only: the dashboard-compat API without a session, resolving
    # to the first active site. The pytest suites use it to exercise those
    # endpoints without sign-in plumbing; the app refuses to start with it
    # outside dev/test, and no lab or deployment sets it any more.
    open_dashboard: bool = False
    # Extra credentialed browser origins besides dashboard/admin URL (rare).
    cors_origins: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    # Prometheus-compatible /metrics. Enabled by default because the endpoint
    # only exposes counters this deployment already owns; set a token when it
    # is reachable from outside the private network.
    metrics_enabled: bool = True
    metrics_token: str = ""

    # OpenTelemetry traces. Empty endpoint = instrumentation never initialises.
    otel_endpoint: str = ""
    otel_sample_ratio: float = 1.0

    enable_scheduler: bool = False
    # Legal-update broadcasts (services/broadcast.py): sent by an in-process
    # worker at this pace (Resend allows 2 requests/s by default), resumed at
    # startup. Off → nothing is sent until a worker runs (tests drive it).
    broadcast_worker: bool = True
    broadcast_per_second: float = 2.0
    broadcast_batch_size: int = 50
    # Decision API health for the admin panel's System view; empty = not shown.
    decide_url: str = ""
    # Table publisher (services/table_publisher.py): versioned bot tables +
    # site policies to every decide via S3-compatible object storage and a
    # Redis notification (FENCEPOST_REDIS_URL). Empty bucket = off; decide
    # then reads bots.json from disk and pulls policies per site.
    tables_s3_endpoint: str = ""
    tables_s3_bucket: str = ""
    tables_s3_region: str = "us-east-1"
    tables_s3_access_key: str = ""
    tables_s3_secret_key: str = ""
    tables_s3_prefix: str = "fencepost/tables/"
    tables_s3_path_style: bool = True
    # Base64 Ed25519 private key (32-byte seed) the manifest is signed with;
    # decide verifies with TABLES_PUBLIC_KEY. `fencepost-control tables keygen`.
    tables_signing_key: str = ""
    tables_channel: str = "fencepost:tables"
    # Periodic publish (picks up bots.json updates; unchanged content is not
    # re-published). Policy and plan changes publish within seconds anyway.
    tables_publish_interval: int = 300
    trial_days: int = 14
    grace_days: int = 7
    key_rotation_overlap_hours: int = 24


def env_file() -> str | None:
    return os.environ.get("FENCEPOST_ENV_FILE", ".env") or None


@lru_cache
def get_settings() -> Settings:
    return Settings(_env_file=env_file())
