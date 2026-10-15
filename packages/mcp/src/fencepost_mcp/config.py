"""Environment configuration for the Fencepost MCP server."""

import os
from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_API_URL = "http://localhost:8000"
_TRUTHY = {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    api_url: str = DEFAULT_API_URL
    token: str | None = None
    site: str | None = None
    read_only: bool = False
    timeout: float = 10.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        try:
            timeout = float(env.get("FENCEPOST_TIMEOUT", "") or 10.0)
        except ValueError:
            timeout = 10.0
        return cls(
            api_url=(env.get("FENCEPOST_API_URL") or DEFAULT_API_URL).rstrip("/"),
            token=(env.get("FENCEPOST_TOKEN") or "").strip() or None,
            site=(env.get("FENCEPOST_SITE") or "").strip() or None,
            read_only=(env.get("FENCEPOST_MCP_READ_ONLY") or "0").strip().lower() in _TRUTHY,
            timeout=timeout,
        )
