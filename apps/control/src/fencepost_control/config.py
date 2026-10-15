"""Application settings (env-prefixed FENCEPOST_)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FENCEPOST_", env_file=".env", extra="ignore")

    environment: str = "dev"
    base_url: str = "http://localhost:8000"
    dashboard_url: str = "http://localhost:5173"

    database_url: str = "sqlite+aiosqlite:///./dev.db"
    auto_create_db: bool = True  # create tables at startup (dev/sqlite convenience)

    secret_key: str = "dev-secret-change-me"
    session_cookie: str = "fp_session"
    session_max_age: int = 60 * 60 * 24 * 14  # 14 days
    magic_link_max_age: int = 60 * 15  # 15 minutes

    internal_token: str = "dev-internal-token"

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

    github_client_id: str | None = None
    github_client_secret: str | None = None

    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None

    clickhouse_url: str | None = None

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
