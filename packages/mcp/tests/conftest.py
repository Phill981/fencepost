"""A fake control plane on httpx.MockTransport — no network, records every request."""

import copy
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from fencepost_mcp.config import Config
from fencepost_mcp.server import build_server

NOW = datetime.now(UTC).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.replace(tzinfo=None).isoformat() + "Z"


POLICY = {
    "site": "site_demo",
    "version": 3,
    "default_mode": "monitor",
    "default_actions": {
        "search_engine": "allow",
        "ai_training": "block",
        "ai_search": "limit",
        "ai_agent": "allow",
        "unverified_automation": "limit",
        "unknown": "allow",
    },
    "family_actions": {"perplexity:perplexitybot": "allow"},
    "routes": [{"pattern": "/blog/*", "mode": "enforce", "actions": {"ai_training": "block"}}],
    "allowlist": [{"kind": "ip", "value": "203.0.113.7"}],
}

CATALOG = [
    {
        "id": "gptbot",
        "operator": "OpenAI",
        "purpose": "ai_training",
        "ua_tokens": ["GPTBot"],
        "ip_ranges": ["20.15.240.64/28", "20.15.240.80/28"],
        "verify_method": "ip_range",
        "doc_url": "https://platform.openai.com/docs/bots",
        "updated_at": "2026-10-01T00:00:00",
    },
    {
        "id": "perplexitybot",
        "operator": "Perplexity",
        "purpose": "ai_search",
        "ua_tokens": ["PerplexityBot"],
        "ip_ranges": [],
        "verify_method": "ip_range",
        "doc_url": None,
        "updated_at": "2026-10-01T00:00:00",
    },
    {
        "id": "googlebot",
        "operator": "Google",
        "purpose": "search_engine",
        "ua_tokens": ["Googlebot"],
        "ip_ranges": [],
        "verify_method": "rdns",
        "doc_url": None,
        "updated_at": "2026-10-01T00:00:00",
    },
]


def _fam(fid, name, op, group, vpct, reqs, days_ago):
    return {
        "id": fid,
        "name": name,
        "operator": op,
        "purpose": "training",
        "group": group,
        "verified": vpct > 50,
        "verifiedPct": vpct,
        "docsUrl": "",
        "requests": reqs,
        "trend": [1, 2, 3],
        "action": "allow",
        "firstSeen": iso(NOW - timedelta(days=days_ago)),
    }


FAMILIES = [
    _fam("fam_googlebot", "Googlebot", "Google", "search_engine", 99.6, 96_000, 400),
    _fam("fam_gptbot", "GPTBot", "OpenAI", "ai_training", 98.2, 41_200, 200),
    _fam("fam_perplexitybot", "PerplexityBot", "Perplexity", "ai_search", 96.1, 17_800, 100),
    _fam("fam_newbot", "NewBot", "Newco", "ai_agent", 90.0, 120, 0.2),
]

BLOCKED = {
    "range": "24h",
    "families": [
        {
            "id": "openai:gptbot",
            "operator": "OpenAI",
            "name": "GPTBot",
            "group": "ai_training",
            "source": "route:/blog/*",
            "action": "block",
            "blockedCount": 38_400,
            "limitedCount": 0,
            "lastSeen": iso(NOW),
        },
        {
            "id": "spoofed:openai:gptbot",
            "operator": "OpenAI",
            "name": "GPTBot",
            "group": "unverified_automation",
            "source": "default",
            "action": "limit",
            "blockedCount": 1_900,
            "limitedCount": 50,
            "lastSeen": iso(NOW),
        },
    ],
    "allowlist": [{"kind": "ip", "value": "203.0.113.7"}],
}

OVERVIEW = {
    "requests": 100_000,
    "automatedPct": 38.0,
    "blocked": 11_780,
    "verifiedPct": 66.0,
    "previous": {"requests": 90_000, "automatedPct": 37.5, "blocked": 9_000, "verifiedPct": 66.0},
    "deltas": {"requests": 11.1, "automatedPct": 1.3, "blocked": 30.9, "verifiedPct": 0.0},
}


def _req(i, family, verdict, route, action="block"):
    return {
        "id": f"req_{i}",
        "ts": iso(NOW - timedelta(minutes=i)),
        "family": family,
        "verdict": verdict,
        "route": route,
        "asn": "AS1 X",
        "country": "US",
        "score": 0.9,
        "action": action,
        "monitor": False,
        "sparkline": [1] * 16,
        "signals": [{"name": "user_agent", "value": family, "weight": 0.4}],
        "policyFired": f'Rule "/blog/*": ai_training → {action}',
    }


TRAFFIC = (
    [_req(i, "GPTBot", "verified_ai_crawler", "/blog/post-1") for i in range(30)]
    + [_req(30 + i, "Googlebot", "verified_search", "/docs/a", "allow") for i in range(20)]
    + [_req(50 + i, "human", "human", "/pricing", "allow") for i in range(10)]
)

ROUTES = [
    {"pattern": "/docs/*", "requestsPerDay": 21_000, "lastSeen": iso(NOW)},
    {"pattern": "/blog/*", "requestsPerDay": 42_000, "lastSeen": iso(NOW)},
    {"pattern": "/pricing", "requestsPerDay": 8_000, "lastSeen": iso(NOW)},
]


class FakeControlPlane:
    """Routes ``(METHOD, path)`` to canned JSON; override per test via ``routes``."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.policy = copy.deepcopy(POLICY)
        self.routes: dict[tuple[str, str], Any] = {
            ("GET", "/api/v1/stats/overview"): OVERVIEW,
            ("GET", "/api/v1/families"): FAMILIES,
            ("GET", "/api/v1/blocked"): BLOCKED,
            ("GET", "/api/v1/traffic"): TRAFFIC,
            ("GET", "/api/v1/policy"): lambda req: self.policy,
            ("GET", "/api/v1/routes/observed"): ROUTES,
            ("GET", "/api/v1/bot-families"): CATALOG,
            ("GET", "/api/v1/sites"): [{"id": "site_demo", "name": "demo", "domain": "demo.dev"}],
            ("POST", "/api/v1/blocked/action"): self._action,
        }

    def _action(self, req: httpx.Request) -> Any:
        body = json.loads(req.content)
        fa = dict(self.policy["family_actions"])
        if body["action"] == "clear":
            fa.pop(body["family"], None)
        else:
            fa[body["family"]] = body["action"]
        self.policy = {**self.policy, "family_actions": fa, "version": self.policy["version"] + 1}
        return {
            "ok": True,
            "family": body["family"],
            "action": body["action"],
            "version": self.policy["version"],
            "familyActions": fa,
        }

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        route = self.routes.get((req.method, req.url.path))
        if route is None:
            return httpx.Response(404, json={"detail": "Not Found"})
        if isinstance(route, httpx.Response):
            return route
        body = route(req) if callable(route) else route
        if isinstance(body, httpx.Response):
            return body
        return httpx.Response(200, json=body)

    def paths(self, method: str = "GET") -> list[str]:
        return [r.url.path for r in self.requests if r.method == method]

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


@pytest.fixture
def cp() -> FakeControlPlane:
    return FakeControlPlane()


@pytest.fixture
def make_server(cp):
    def make(**config):
        return build_server(Config(**config), transport=cp.transport)

    return make


@pytest.fixture
def server(make_server):
    # Writes are off by default; the write-tool tests turn them on.
    return make_server(read_only=False)


async def call(server, name: str, **args) -> dict:
    result = await server.call_tool(name, args)
    assert not result.is_error, result.content[0].text
    return json.loads(result.content[0].text)
