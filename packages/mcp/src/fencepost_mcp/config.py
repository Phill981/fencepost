"""Environment configuration for the Fencepost MCP server."""

import ipaddress
import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

DEFAULT_API_URL = "http://localhost:8000"
_TRUTHY = {"1", "true", "yes", "on"}
_FALSY = {"0", "false", "no", "off"}


def _is_local_host(host: str) -> bool:
    host = host.strip("[]").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True)
class Config:
    api_url: str = DEFAULT_API_URL
    token: str | None = None
    site: str | None = None
    #: Read-only unless the operator turns writes on (FENCEPOST_MCP_READ_ONLY=0):
    #: the model decides when to pass confirm=true, so only the operator can
    #: decide that writes exist at all.
    read_only: bool = True
    timeout: float = 10.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        try:
            timeout = float(env.get("FENCEPOST_TIMEOUT", "") or 10.0)
        except ValueError:
            timeout = 10.0
        read_only = (env.get("FENCEPOST_MCP_READ_ONLY") or "1").strip().lower() not in _FALSY
        return cls(
            api_url=(env.get("FENCEPOST_API_URL") or DEFAULT_API_URL).rstrip("/"),
            token=(env.get("FENCEPOST_TOKEN") or "").strip() or None,
            site=(env.get("FENCEPOST_SITE") or "").strip() or None,
            read_only=read_only,
            timeout=timeout,
        )

    def insecure_reason(self) -> str | None:
        """Why the token must not be sent to ``api_url``, or None.

        The management token acts with admin rights in its org: it goes only
        over https, or plain http to this machine (localhost, loopback).
        """
        if not self.token:
            return None
        parts = urlsplit(self.api_url)
        scheme = parts.scheme.lower()
        if scheme == "https":
            return None
        if scheme == "http" and _is_local_host(parts.hostname or ""):
            return None
        return (
            f"Refusing to send FENCEPOST_TOKEN to {self.api_url}: use https:// "
            "(plain http only to localhost / 127.0.0.1)."
        )
