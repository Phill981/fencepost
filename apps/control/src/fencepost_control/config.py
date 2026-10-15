"""Application settings (env-prefixed FENCEPOST_)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET_KEY = "dev-secret-change-me"
DEV_INTERNAL_TOKEN = "dev-internal-token"
# Environments that may run with the shipped dev secrets (the lab included).
DEV_ENVIRONMENTS = frozenset({"dev", "test"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FENCEPOST_", env_file=".env", extra="ignore")

    environment: str = "dev"
    base_url: str = "http://localhost:8000"
    dashboard_url: str = "http://localhost:5173"

    database_url: str = "sqlite+aiosqlite:///./dev.db"
    auto_create_db: bool = True  # create tables at startup (dev/sqlite convenience)

    secret_key: str = DEV_SECRET_KEY
    session_cookie: str = "fp_session"
    session_max_age: int = 60 * 60 * 24 * 14  # 14 days
    magic_link_max_age: int = 60 * 15  # 15 minutes

    internal_token: str = DEV_INTERNAL_TOKEN

    resend_api_key: str | None = None
    email_from: str = "Fencepost <login@fencepost.dev>"
    # Low-confidence notifications. Real sending needs BOTH resend_api_key and
    # alert_from to be set; while either stays empty ("" is the shipped default
    # everywhere), alert emails go through the console-logging email path.
    alert_from: str = ""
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
    # Public website (Impressum / privacy links in emails). Empty → dashboard_url,
    # which serves the marketing pages too.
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

    github_client_id: str | None = None
    github_client_secret: str | None = None

    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None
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

    # Dashboard-compat API (/api/v1 as the SvelteKit dashboard calls it)
    open_dashboard: bool = False  # 1 → no auth; resolve to the first active site (lab mode)
    cors_origins: str = "http://localhost:5173,http://localhost:8080"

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
    trial_days: int = 14
    grace_days: int = 7
    key_rotation_overlap_hours: int = 24


@lru_cache
def get_settings() -> Settings:
    return Settings()
