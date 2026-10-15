"""Public shareable bot report: share links + the anonymized public endpoint.

Covers: token hashing at rest, one active share per site, revoke → 404 at once
(even with a warm cache), identical 404s for unknown/malformed tokens, admin-only
management (member 403, anonymous 401, admin OK, open-dashboard lab mode), the
anonymization contract (exact key set, forbidden fields absent, 2-sig-fig total,
"<1%" bucketing, impersonators not credited to the faked family), the hide-name
toggle, CORS/cache headers, parameterized SQL, and the no-demo rule: without
(or with a failing) ClickHouse a real token gets 503, never demo data.
"""

import json

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.models import ReportShare, Site
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import report as svc
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.security import sha256_hex

from .conftest import login

CH_URL = "http://fencepost:fencepost@ch:8123/?database=fp"

#: Leaky columns ride along on every row: the builder must drop all of them.
_LEAKY = {"route": "/blog/secret-draft", "asn": 14618, "country": "DE",
          "ja4": "t13d1516h2_8daaf6152771_02713d6af862", "ip_prefix": "203.0.113.0/24"}


def _row(family, verified, low_score, verdict, c):
    return {"family": family, "verified": verified, "low_score": low_score,
            "verdict": verdict, "c": c, **_LEAKY}


def report_rows() -> list[dict]:
    return [
        _row("", 0, 1, "allow", 6000),                     # human
        _row("", 0, 0, "allow", 500),                      # unknown
        _row("google:googlebot", 1, 0, "allow", 1500),     # verified search
        _row("openai:gptbot", 1, 0, "allow", 1200),        # verified AI crawler
        _row("openai:gptbot", 1, 0, "block", 300),
        _row("anthropic:claudebot", 1, 0, "allow", 400),
        _row("raw:scrapy", 0, 0, "block", 80),             # unverified automation
        _row("spoofed:openai:gptbot", 0, 0, "block", 60),  # impersonator
        _row("perplexity:perplexitybot", 1, 0, "allow", 5),
    ]  # total 10_045, automated 4_045, blocked 440


class FakeClickHouse:
    def __init__(self, status: int = 200):
        self.status = status
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, text="boom")
        return httpx.Response(200, json={"data": report_rows()})


def enable_ch(app, fake: FakeClickHouse) -> None:
    app.state.settings.clickhouse_url = CH_URL
    app.state.clickhouse_client = httpx.AsyncClient(transport=httpx.MockTransport(fake))


async def create_share(client, site_id: str, **body) -> dict:
    resp = await client.post(f"/api/v1/sites/{site_id}/report-share", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture
def fake_ch(app) -> FakeClickHouse:
    fake = FakeClickHouse()
    enable_ch(app, fake)
    return fake


# --------------------------------------------------------------------------
# Formatters
# --------------------------------------------------------------------------

def test_round_sig_and_share_helpers():
    assert svc.round_sig(0) == 0
    assert svc.round_sig(7) == 7
    assert svc.round_sig(987) == 990
    assert svc.round_sig(10_045) == 10_000
    assert svc.round_sig(1_234_567) == 1_200_000
    assert svc.share(0, 100) == {"pct": 0.0, "text": "0%"}
    assert svc.share(5, 0) == {"pct": 0.0, "text": "0%"}
    assert svc.share(9, 1000) == {"pct": None, "text": "<1%"}
    assert svc.share(10, 1000) == {"pct": 1.0, "text": "1%"}
    assert svc.share(4045, 10_045) == {"pct": 40.3, "text": "40.3%"}
    assert svc.site_label("Shop", ["shop.example"], True) == "shop.example"
    assert svc.site_label("Shop", [], True) == "Shop"
    assert svc.site_label("Shop", ["shop.example"], False) == svc.HIDDEN_SITE_LABEL


# --------------------------------------------------------------------------
# Share management
# --------------------------------------------------------------------------

async def test_token_is_random_and_stored_hashed(client, app, site):
    out = await create_share(client, site["id"], range="7d")
    token = out["token"]
    assert len(token) == 43 and svc.looks_like_token(token)
    assert out["url"].endswith(f"/r/{token}")
    assert out["share"]["range"] == "7d" and out["share"]["showName"] is True
    async with app.state.sessionmaker() as s:
        rows = (await s.scalars(select(ReportShare))).all()
    assert len(rows) == 1
    assert rows[0].token_hash == sha256_hex(token)
    assert token not in (rows[0].token_hash, rows[0].prefix)
    assert rows[0].prefix == token[:6]
    other = await create_share(client, site["id"])
    assert other["token"] != token


async def test_get_returns_active_share_without_the_token(client, site):
    resp = await client.get(f"/api/v1/sites/{site['id']}/report-share")
    assert resp.status_code == 200 and resp.json() == {"share": None}
    out = await create_share(client, site["id"], range="30d", showName=False)
    resp = await client.get(f"/api/v1/sites/{site['id']}/report-share")
    share = resp.json()["share"]
    assert share["id"] == out["share"]["id"]
    assert share["range"] == "30d" and share["showName"] is False
    assert out["token"] not in resp.text


async def test_one_active_share_per_site(client, app, site, fake_ch):
    first = await create_share(client, site["id"])
    second = await create_share(client, site["id"])
    assert (await client.get(f"/public/report/{first['token']}")).status_code == 404
    assert (await client.get(f"/public/report/{second['token']}")).status_code == 200
    async with app.state.sessionmaker() as s:
        active = (
            await s.scalars(select(ReportShare).where(ReportShare.revoked_at.is_(None)))
        ).all()
    assert [a.id for a in active] == [second["share"]["id"]]


async def test_revoke_is_immediate_even_with_warm_cache(client, site, fake_ch):
    out = await create_share(client, site["id"])
    url = f"/public/report/{out['token']}"
    assert (await client.get(url)).status_code == 200  # warms the 5-min cache
    resp = await client.delete(f"/api/v1/sites/{site['id']}/report-share")
    assert resp.status_code == 204
    gone = await client.get(url)
    assert gone.status_code == 404
    assert (await client.get(f"/api/v1/sites/{site['id']}/report-share")).json()["share"] is None
    assert (await client.delete(f"/api/v1/sites/{site['id']}/report-share")).status_code == 404


async def test_unknown_malformed_and_revoked_tokens_404_identically(client, site, fake_ch):
    out = await create_share(client, site["id"])
    await client.delete(f"/api/v1/sites/{site['id']}/report-share")
    bodies = set()
    for token in (out["token"], svc.new_share_token(), "short", "x" * 43 + "!", "../etc"):
        resp = await client.get(f"/public/report/{token}")
        assert resp.status_code == 404, token
        bodies.add(resp.text)
    assert bodies == {json.dumps({"detail": "Not Found"}, separators=(",", ":"))}


async def test_member_and_anonymous_cannot_manage(client, app, site, session_user):
    resp = await client.post(
        f"/api/v1/orgs/{session_user['org_id']}/members",
        json={"email": "member@example.com", "role": "member"},
    )
    assert resp.status_code == 201
    await login(client, app, "member@example.com")
    for method in ("GET", "POST", "PATCH", "DELETE"):
        resp = await client.request(
            method, f"/api/v1/sites/{site['id']}/report-share", json={"range": "7d"}
        )
        assert resp.status_code == 403, (method, resp.text)
    client.cookies.clear()
    resp = await client.post(f"/api/v1/sites/{site['id']}/report-share", json={})
    assert resp.status_code == 401


async def test_admin_can_manage(client, app, site, session_user):
    await client.post(
        f"/api/v1/orgs/{session_user['org_id']}/members",
        json={"email": "admin@example.com", "role": "admin"},
    )
    await login(client, app, "admin@example.com")
    out = await create_share(client, site["id"])
    assert out["share"]["id"].startswith("rsh_")


async def test_invalid_range_is_rejected(client, site):
    resp = await client.post(f"/api/v1/sites/{site['id']}/report-share", json={"range": "1h"})
    assert resp.status_code == 422
    resp = await client.patch(f"/api/v1/sites/{site['id']}/report-share", json={"range": "7d"})
    assert resp.status_code == 404  # nothing to update yet


# --------------------------------------------------------------------------
# Public report: anonymization contract
# --------------------------------------------------------------------------

async def test_report_contract_shape_and_values(client, site, fake_ch):
    out = await create_share(client, site["id"])
    resp = await client.get(f"/public/report/{out['token']}")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {
        "site", "siteNameHidden", "range", "from", "to", "generatedAt", "totalRequests",
        "automated", "classes", "families", "blocked", "impersonators",
    }
    assert body["site"] == "example.com" and body["siteNameHidden"] is False
    assert body["range"] == "7d"
    assert body["totalRequests"] == 10_000  # 10_045 → 2 significant figures
    assert body["automated"] == {"pct": 40.3, "text": "40.3%"}
    assert body["blocked"] == {"pct": 4.4, "text": "4.4%"}
    assert [c["class"] for c in body["classes"]] == [
        "human", "verified_search", "verified_ai_crawler", "unverified_automation", "unknown",
    ]
    by_class = {c["class"]: c["text"] for c in body["classes"]}
    assert by_class == {
        "human": "59.7%", "verified_search": "14.9%", "verified_ai_crawler": "19%",
        "unverified_automation": "1.4%", "unknown": "5%",
    }
    fams = body["families"]
    assert set(fams[0]) == {"name", "operator", "purpose", "pct", "text"}
    assert [f["name"] for f in fams] == [
        "GPTBot", "Googlebot", "ClaudeBot", "scrapy", "PerplexityBot",
    ]
    assert fams[0] == {"name": "GPTBot", "operator": "OpenAI", "purpose": "AI training",
                       "pct": 37.1, "text": "37.1%"}  # share of automated requests
    assert fams[3]["operator"] == "Unidentified" and fams[3]["purpose"] == "Raw tool"


async def test_forbidden_fields_never_leak(client, site, fake_ch):
    out = await create_share(client, site["id"])
    text = (await client.get(f"/public/report/{out['token']}")).text.lower()
    forbidden = [
        "route", "/blog", "secret-draft", "asn", "14618", "country", '"de"', "ja4",
        "t13d1516h2", "203.0.113", "ip_prefix", "policy", "verdict", site["id"].lower(),
        "openai:gptbot", "spoofed", out["token"].lower(),
        # exact counts must not survive anywhere
        "10045", "6000", "1500", "1200", "4045", "440",
    ]
    for needle in forbidden:
        assert needle not in text, needle


async def test_lt1_bucketing_and_impersonators(client, site, fake_ch):
    out = await create_share(client, site["id"])
    body = (await client.get(f"/public/report/{out['token']}")).json()
    perplexity = next(f for f in body["families"] if f["name"] == "PerplexityBot")
    assert perplexity == {"name": "PerplexityBot", "operator": "Perplexity",
                          "purpose": "AI search", "pct": None, "text": "<1%"}
    assert body["impersonators"] == {"pct": None, "text": "<1%"}  # 60 / 10_045
    gptbot = next(f for f in body["families"] if f["name"] == "GPTBot")
    assert gptbot["text"] == "37.1%"  # 1_500 / 4_045 — the 60 spoofed hits are not credited


async def test_hide_name_toggle(client, site, fake_ch):
    out = await create_share(client, site["id"])
    url = f"/public/report/{out['token']}"
    assert (await client.get(url)).json()["site"] == "example.com"
    resp = await client.patch(
        f"/api/v1/sites/{site['id']}/report-share", json={"showName": False}
    )
    assert resp.status_code == 200 and resp.json()["share"]["showName"] is False
    hidden = await client.get(url)  # same link keeps working, new settings apply at once
    assert hidden.json()["site"] == "A Fencepost site"
    assert hidden.json()["siteNameHidden"] is True
    assert "example.com" not in hidden.text and "Test Site" not in hidden.text


async def test_public_headers_are_cors_safe_and_cached(client, site, fake_ch):
    out = await create_share(client, site["id"])
    resp = await client.get(
        f"/public/report/{out['token']}", headers={"Origin": "https://news.example"}
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "*"
    assert resp.headers["cache-control"] == "public, max-age=300"
    assert "set-cookie" not in resp.headers
    missing = await client.get(f"/public/report/{svc.new_share_token()}")
    assert missing.headers["cache-control"] == "no-store"


async def test_sql_is_parameterized_and_cached(client, site, fake_ch):
    out = await create_share(client, site["id"], range="30d")
    for _ in range(3):
        assert (await client.get(f"/public/report/{out['token']}")).status_code == 200
    assert len(fake_ch.requests) == 1  # 5-minute in-process cache
    req = fake_ch.requests[0]
    assert site["id"] not in req.content.decode()
    assert req.url.params["param_site"] == site["id"]


async def test_suspended_site_report_404s(client, app, site, fake_ch):
    out = await create_share(client, site["id"])
    async with app.state.sessionmaker() as s:
        row = await s.get(Site, site["id"])
        row.status = "suspended"
        await s.commit()
    assert (await client.get(f"/public/report/{out['token']}")).status_code == 404


# --------------------------------------------------------------------------
# No demo data for real tokens
# --------------------------------------------------------------------------

async def test_no_clickhouse_returns_503_never_demo(client, site):
    out = await create_share(client, site["id"])
    resp = await client.get(f"/public/report/{out['token']}")
    assert resp.status_code == 503
    assert resp.json() == {"detail": "Report temporarily unavailable"}
    assert resp.headers["cache-control"] == "no-store"
    assert "demo" not in resp.text.lower()


async def test_clickhouse_error_returns_503(client, app, site):
    enable_ch(app, FakeClickHouse(status=500))
    out = await create_share(client, site["id"])
    resp = await client.get(f"/public/report/{out['token']}")
    assert resp.status_code == 503


# --------------------------------------------------------------------------
# Lab mode (FENCEPOST_OPEN_DASHBOARD=1)
# --------------------------------------------------------------------------

@pytest.fixture
async def open_client():
    settings = Settings(
        _env_file=None, environment="test", database_url="sqlite+aiosqlite://",
        secret_key="test-secret", auto_create_db=False, enable_scheduler=False,
        resend_api_key=None, github_client_id=None, github_client_secret=None,
        stripe_secret_key=None, clickhouse_url=None, open_dashboard=True,
    )
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=settings, engine=engine)
    application.state.emailer = ConsoleEmailer()
    application.state.stripe = FakeStripe()
    application.state.notifier = RecordingNotifier()
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        await seed_demo(session)
        await session.commit()
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c, application
    await engine.dispose()


async def test_open_dashboard_manages_without_auth_but_still_no_demo(open_client):
    client, application = open_client
    sites = (await client.get("/api/v1/sites")).json()
    site_id = sites[0]["id"]
    out = await create_share(client, site_id)
    assert out["url"].startswith("http://localhost:5173/r/")
    # Lab mode without ClickHouse still never serves demo data on the public route.
    assert (await client.get(f"/public/report/{out['token']}")).status_code == 503
    enable_ch(application, FakeClickHouse())
    body = (await client.get(f"/public/report/{out['token']}")).json()
    assert body["site"] == "demo.fencepost.dev"
    assert (await client.get("/api/v1/sites/site_nope/report-share")).status_code == 404
