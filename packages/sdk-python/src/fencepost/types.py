"""Shared dataclasses and type aliases for the Fencepost SDK."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from fencepost.paycrawl import is_charge_response, safe_decide_body, safe_decide_headers

Verdict = Literal["allow", "limit", "cache", "tarpit", "block"]
#: ``mode`` config values. "monitor"/"enforce" are only the default for
#: decisions that carry no mode of their own; a mode the decision API returns
#: always wins. "off" is the local kill switch: the SDK does nothing at all.
Mode = Literal["enforce", "monitor", "off"]
MODES: tuple[str, ...] = ("enforce", "monitor", "off")
OnError = Literal["allow", "allow-flagged"]

#: Where a decision came from (for events / debugging, never for control flow
#: other than "error decisions are not cached").
DecisionSource = Literal["api", "cache", "error"]


@dataclass(slots=True)
class Extracted:
    """The request facts the SDK extracts and sends to the decision API."""

    ip: str
    ua: str
    headers: list[list[str]]  # ordered [name, value] pairs of selected headers
    #: The normalised path (packages/testdata/paths.json), no query.
    path: str
    method: str
    #: Solved challenge token from the cookie or header, when present.
    tok: str | None = None
    #: Host and query string — set only for Web Bot Auth signed requests.
    authority: str | None = None
    query: str | None = None
    #: The path exactly as received — set only for Web Bot Auth signed requests.
    raw_path: str | None = None
    #: Host of a cross-site Referer only (lowercased, no scheme/port/path/query,
    #: leading "www." stripped); "" when absent, same-site or malformed.
    referer_host: str = ""


@dataclass(slots=True)
class Decision:
    """A verdict from the decision API (or a local fail-open substitute)."""

    verdict: str = "allow"
    score: float | None = None
    family: str | None = None
    verified: bool | None = None
    ttl: int = 0
    reason: str | None = None
    status: int | None = None
    mode: str | None = None
    flagged: bool = False
    source: str = "api"
    #: Opt-in client challenge handed down by the decision API.
    challenge_required: bool = False
    challenge: str | None = None
    challenge_difficulty: int = 16
    #: Pay-per-crawl (beta): allowlisted response headers from decide
    #: (``crawler-price``, ``crawler-charged``, ``crawler-error``).
    headers: dict[str, str] = field(default_factory=dict)
    #: Pay-per-crawl (beta): decide's 402 body, already length-checked.
    body: str | None = None
    #: Pay-per-crawl (beta): None unless this was a charge decision; True for
    #: a charged allow.
    charged: bool | None = None
    #: Pay-per-crawl (beta): a charge decision is never cached.
    is_charge: bool = False

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Decision:
        """Tolerantly parse an API response; bad fields fall back to safe values."""

        def _int(value: Any, default: int = 0) -> int:
            try:
                return int(value)
            except (TypeError, ValueError):
                return default

        def _float(value: Any) -> float | None:
            try:
                return float(value)
            except (TypeError, ValueError):
                return None

        status = data.get("status")
        is_charge = is_charge_response(data)
        charged_raw = data.get("charged")
        charged = charged_raw is True if is_charge or isinstance(charged_raw, bool) else None
        return cls(
            verdict=str(data.get("verdict") or "allow"),
            score=_float(data.get("score")),
            family=data.get("family") if isinstance(data.get("family"), str) else None,
            verified=bool(data["verified"]) if "verified" in data else None,
            ttl=max(0, _int(data.get("ttl"))),
            reason=data.get("reason") if isinstance(data.get("reason"), str) else None,
            status=_int(status) if status is not None else None,
            mode=data.get("mode") if isinstance(data.get("mode"), str) else None,
            challenge_required=bool(data.get("challenge_required")),
            challenge=data.get("challenge") if isinstance(data.get("challenge"), str) else None,
            challenge_difficulty=_int(data.get("challenge_difficulty"), 16),
            headers=safe_decide_headers(data.get("headers")),
            body=safe_decide_body(data.get("body")),
            charged=charged,
            is_charge=is_charge,
        )


@dataclass(slots=True)
class Config:
    """Middleware configuration. Only ``key`` is required."""

    key: str
    api_url: str = "https://decide.fencepost.dev"
    site: str | None = None
    mode: str = "monitor"
    on_error: str = "allow"
    routes: list[str] | None = None
    decide_timeout: float = 0.025  # hard 25 ms budget for /v1/decide
    tarpit_seconds: float = 2.0  # capped at TARPIT_MAX_SECONDS at enforcement time
    cache_max: int = 10_000
    allow_sample_rate: int = 10  # report 1 in N allow verdicts
    flush_interval: float = 5.0
    flush_batch: int = 50
    license_refresh_interval: float = 6 * 3600.0
    #: First retry delay while no license was obtained yet (doubles up to 5 min).
    license_retry: float = 5.0
    #: Budget of one license fetch.
    license_timeout: float = 5.0
    #: Idle keep-alive (README "Keep-alive"): None = on, except in a serverless
    #: function (AWS Lambda, Cloud Functions); True forces it on, False off.
    keepalive: bool | None = None
    #: Seconds between keep-alives (only sent when nothing else reached decide).
    keepalive_interval: float = 300.0
    #: Proxies whose X-Forwarded-For entries are believed: CIDRs, addresses,
    #: "loopback", "private", or a platform ("cloudflare", "vercel", "fly",
    #: "netlify"; counted only without a socket peer, from the platform's
    #: published ranges or through a trusted proxy). None: the socket peer
    #: only, no header is read (warned once when X-Forwarded-For is present).
    #: README "Client IP and proxies".
    trusted_proxies: list[str] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.mode = normalize_mode(self.mode)


def normalize_mode(value: Any) -> str:
    """``"enforce"``, ``"monitor"`` or ``"off"``; anything else is ``"monitor"``."""
    mode = value.strip().lower() if isinstance(value, str) else ""
    return mode if mode in MODES else "monitor"


#: Hard ceiling on tarpit delay, whatever the configuration says.
TARPIT_MAX_SECONDS = 5.0
