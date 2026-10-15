"""Pay-per-crawl (beta): compiler validation for `charge`, and the ledger view.

Covers: charge accepted for AI groups with a price (defaults, routes, family
overrides), rejected for search engines and unbillable groups, price bounds
(0 < price <= 1, numbers only), unpriced charges, fallback validation; the
GET /monetize ledger (sample-weighted counts and revenue in micro-dollars,
per-family pivot, pricing summary from the policy, parameterized SQL), the
demo fallback (flagged demo, never 500, missing-table note), and the
dashboard PUT /policy keeping pricing when an editor omits it.
"""

import re
from collections import defaultdict
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import crawl_ledger as ledger
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.policy_compiler import (
    PolicyValidationError,
    compile_policy,
    family_alias_map,
    family_purpose_map,
)

CATALOG = [
    SimpleNamespace(id="gptbot", operator="OpenAI", ua_tokens=["GPTBot"], purpose="ai_training"),
    SimpleNamespace(
        id="googlebot", operator="Google", ua_tokens=["Googlebot"], purpose="search_engine"
    ),
    SimpleNamespace(
        id="perplexitybot", operator="Perplexity", ua_tokens=["PerplexityBot"],
        purpose="ai_search",
    ),
]
PRICED = {"default_price_usd": 0.002}


def _errors(draft, **kw) -> list[str]:
    with pytest.raises(PolicyValidationError) as exc:
        compile_policy("site_x", 1, draft, **kw)
    return exc.value.errors


# --------------------------------------------------------------------------
# Compiler
# --------------------------------------------------------------------------

def test_charge_compiles_for_ai_groups_with_prices():
    compiled = compile_policy("site_x", 2, {
        "default_actions": {"ai_training": "charge"},
        "routes": [{"pattern": "/premium/*", "actions": {"ai_search": "charge"},
                    "prices": {"ai_search": 0.01}}],
        "family_actions": {"gptbot": "charge"},
        "charge": {"default_price_usd": 0.002, "prices": {"ai_agent": 0.005}},
    }, valid_families=family_alias_map(CATALOG), family_purposes=family_purpose_map(CATALOG))
    assert compiled["default_actions"]["ai_training"] == "charge"
    assert compiled["routes"][0]["prices"] == {"ai_search": 0.01}
    assert compiled["family_actions"] == {"openai:gptbot": "charge"}
    assert compiled["charge"] == {
        "default_price_usd": 0.002, "prices": {"ai_agent": 0.005}, "fallback": "block",
    }


def test_route_price_alone_is_enough():
    compiled = compile_policy("site_x", 1, {"routes": [
        {"pattern": "/p/*", "actions": {"ai_training": "charge"}, "prices": {"ai_training": 1}},
    ]})
    assert compiled["routes"][0]["actions"] == {"ai_training": "charge"}
    assert "charge" not in compiled  # no site-level block was sent


def test_policy_without_charge_is_unchanged():
    compiled = compile_policy("site_x", 1, {"routes": [{"pattern": "/a", "actions": {}}]})
    assert "charge" not in compiled
    assert compiled["routes"][0] == {"pattern": "/a", "mode": "monitor", "actions": {}}


def test_search_engines_can_never_be_charged():
    errs = _errors({"default_actions": {"search_engine": "charge"}, "charge": PRICED})
    assert any("search engines can never be charged" in e for e in errs)
    errs = _errors({"routes": [{"pattern": "/x", "actions": {"search_engine": "charge"}}],
                    "charge": PRICED})
    assert any("search engines can never be charged" in e for e in errs)
    errs = _errors(
        {"family_actions": {"googlebot": "charge"}, "charge": PRICED},
        valid_families=family_alias_map(CATALOG), family_purposes=family_purpose_map(CATALOG),
    )
    assert any("family_actions[googlebot]" in e and "never be charged" in e for e in errs)
    errs = _errors({"charge": {"prices": {"search_engine": 0.01}}})
    assert any("non-chargeable" in e for e in errs)


@pytest.mark.parametrize("group", ["unverified_automation", "unknown"])
def test_unbillable_groups_rejected(group):
    errs = _errors({"default_actions": {group: "charge"}, "charge": PRICED})
    assert any("only verified crawlers can be billed" in e for e in errs)


@pytest.mark.parametrize("price", [0, -0.01, 1.01, 5, "0.01", True, None])
def test_price_bounds(price):
    errs = _errors({"default_actions": {"ai_training": "charge"},
                    "charge": {"default_price_usd": price} if price is not None else {
                        "prices": {"ai_training": None}}})
    assert any("price" in e or "charge" in e for e in errs)


def test_price_upper_bound_inclusive():
    compiled = compile_policy("s", 1, {"default_actions": {"ai_agent": "charge"},
                                       "charge": {"default_price_usd": 1}})
    assert compiled["charge"]["default_price_usd"] == 1.0


def test_unpriced_charge_rejected():
    errs = _errors({"default_actions": {"ai_training": "charge"}})
    assert any("no price is set" in e for e in errs)
    errs = _errors({"routes": [{"pattern": "/x", "actions": {"ai_agent": "charge"},
                                "prices": {"ai_search": 0.1}}]})
    assert any("routes[0].actions[ai_agent] is charge but no price" in e for e in errs)
    # A group price covers its group only.
    errs = _errors({"default_actions": {"ai_agent": "charge"},
                    "charge": {"prices": {"ai_training": 0.01}}})
    assert any("default_actions[ai_agent]" in e for e in errs)


def test_fallback_must_be_a_plain_action():
    errs = _errors({"default_actions": {"ai_training": "charge"},
                    "charge": {"default_price_usd": 0.01, "fallback": "charge"}})
    assert any("charge.fallback" in e for e in errs)
    compiled = compile_policy("s", 1, {"default_actions": {"ai_training": "charge"},
                                       "charge": {"default_price_usd": 0.01, "fallback": "tarpit"}})
    assert compiled["charge"]["fallback"] == "tarpit"


# --------------------------------------------------------------------------
# Pricing summary
# --------------------------------------------------------------------------

def test_pricing_from_policy_resolves_like_decide():
    doc = compile_policy("s", 3, {
        "default_mode": "enforce",
        "default_actions": {"ai_training": "charge"},
        "routes": [{"pattern": "/premium/*", "mode": "monitor",
                    "actions": {"ai_training": "charge", "ai_search": "charge"},
                    "prices": {"ai_training": 0.01}}],
        "charge": {"default_price_usd": 0.002, "prices": {"ai_search": 0.003}},
    })
    p = ledger.pricing_from_policy(doc)
    assert p["enabled"] is True and p["fallback"] == "block" and p["defaultPriceUsd"] == 0.002
    by = {(r["scope"], r["target"], r["group"]): (r["priceUsd"], r["mode"]) for r in p["rules"]}
    assert by[("default", "ai_training", "ai_training")] == (0.002, "enforce")
    assert by[("route", "/premium/*", "ai_training")] == (0.01, "monitor")
    assert by[("route", "/premium/*", "ai_search")] == (0.003, "monitor")
    assert ledger.pricing_from_policy(None)["enabled"] is False


# --------------------------------------------------------------------------
# Ledger API
# --------------------------------------------------------------------------

def _row(family, outcome, price, sample_rate=1, group="ai_training"):
    return {"family": family, "outcome": outcome, "price_micros": price,
            "family_group": group, "sample_rate": sample_rate}


RAW = [
    *[_row("openai:gptbot", "charged", 2_000) for _ in range(3)],
    _row("openai:gptbot", "charged", 10_000, sample_rate=4),  # stands for 4 requests
    *[_row("openai:gptbot", "payment_required", 2_000) for _ in range(5)],
    _row("perplexity:perplexitybot", "would_charge", 3_000, sample_rate=2, group="ai_search"),
    _row("spoofed:openai:gptbot", "unverified", 2_000, group="unverified_automation"),
]


class FakeLedgerCH:
    """Groups RAW ledger rows like the service's SELECT, honouring the weight."""

    def __init__(self, rows=RAW, error: str | None = None):
        self.rows = rows
        self.error = error
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        sql = request.content.decode()
        if self.error:
            return httpx.Response(404, text=self.error)
        assert "FROM crawl_ledger" in sql
        m = re.search(r"sum\((\w+)\) AS requests", sql)
        assert m, sql
        weight = m[1]
        groups: dict[tuple, dict] = defaultdict(lambda: {"requests": 0})
        for r in self.rows:
            g = groups[(r["family"], r["outcome"], r["price_micros"])]
            g.update(family=r["family"], outcome=r["outcome"], price_micros=r["price_micros"],
                     family_group=r["family_group"])
            g["requests"] += 1 if weight == "1" else r[weight]
        return httpx.Response(200, json={"data": list(groups.values())})


@pytest.fixture
def open_settings() -> Settings:
    return Settings(
        _env_file=None, environment="test", database_url="sqlite+aiosqlite://",
        secret_key="test-secret", internal_token="dev-internal-token", auto_create_db=False,
        enable_scheduler=False, resend_api_key=None, github_client_id=None,
        github_client_secret=None, stripe_secret_key=None, clickhouse_url=None,
        open_dashboard=True,
    )


@pytest.fixture
async def open_app(open_settings):
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=open_settings, engine=engine)
    application.state.emailer = ConsoleEmailer()
    application.state.stripe = FakeStripe()
    application.state.notifier = RecordingNotifier()
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        await seed_demo(session)
        await session.commit()
    yield application
    await engine.dispose()


@pytest.fixture
async def client(open_app):
    transport = httpx.ASGITransport(app=open_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _with_ch(app, handler):
    app.state.settings.clickhouse_url = "http://fp:fp@ch:8123/?database=fp"
    app.state.clickhouse_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def _monetize(client, range_="24h") -> dict:
    resp = await client.get("/api/v1/monetize", params={"range": range_})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_live_ledger_is_weighted_and_pivoted(open_app, client):
    fake = FakeLedgerCH()
    _with_ch(open_app, fake)
    body = await _monetize(client)
    assert body["beta"] is True and body["settlement"] == "not_live" and "demo" not in body
    fams = {f["family"]: f for f in body["perFamily"]}
    gpt = fams["openai:gptbot"]
    # 3 rows at 1 + one row standing for 4 requests.
    assert gpt["charged"] == 7 and gpt["declined402"] == 5 and gpt["verified"] is True
    assert gpt["revenueUsd"] == pytest.approx(3 * 0.002 + 4 * 0.01)
    assert gpt["declinedUsd"] == pytest.approx(5 * 0.002)
    assert gpt["operator"] == "OpenAI" and gpt["name"] == "GPTBot"
    ppl = fams["perplexity:perplexitybot"]
    assert ppl["wouldCharge"] == 2 and ppl["revenueUsd"] == 0
    assert ppl["wouldRevenueUsd"] == pytest.approx(0.006)
    spoof = fams["spoofed:openai:gptbot"]
    assert spoof["verified"] is False and spoof["unverified"] == 1 and spoof["revenueUsd"] == 0
    t = body["totals"]
    assert (t["charged"], t["declined402"], t["wouldCharge"], t["unverified"]) == (7, 5, 2, 1)
    assert t["revenueUsd"] == pytest.approx(0.046) and t["families"] == 2
    assert t["acceptRate"] == pytest.approx(7 / 12, abs=1e-4)
    # Revenue leads the table.
    assert body["perFamily"][0]["family"] == "openai:gptbot"
    # Weighted and parameterized: no site id or timestamps spliced into SQL.
    sql = fake.requests[0].content.decode()
    assert "sum(sample_rate) AS requests" in sql
    assert "{site:String}" in sql and "param_site" in str(fake.requests[0].url)
    assert body["protocol"]["priceHeader"] == "crawler-price"


async def test_demo_fallback_without_clickhouse(client):
    body = await _monetize(client, "7d")
    assert body["demo"] is True and body["beta"] is True and body["range"] == "7d"
    assert body["perFamily"] and body["totals"]["revenueUsd"] > 0
    assert body == await _monetize(client, "7d")  # deterministic
    assert {"pricing", "protocol", "totals", "perFamily", "betaNote"} <= set(body)


async def test_clickhouse_error_degrades_to_demo(open_app, client):
    _with_ch(open_app, FakeLedgerCH(error="Code: 210. connection refused"))
    body = await _monetize(client)
    assert body["demo"] is True and "note" not in body


async def test_missing_ledger_table_says_so(open_app, client):
    _with_ch(open_app, FakeLedgerCH(
        error="Code: 60. DB::Exception: Unknown table expression identifier "
              "'crawl_ledger'. (UNKNOWN_TABLE)"))
    body = await _monetize(client)
    assert body["demo"] is True and "004_crawl_ledger.sql" in body["note"]


async def test_rejects_bad_range(client):
    resp = await client.get("/api/v1/monetize", params={"range": "1y"})
    assert resp.status_code == 422


async def test_dashboard_put_policy_with_charge_and_keeps_it(client):
    current = (await client.get("/api/v1/policy")).json()
    doc = {**current,
           "default_actions": {**current["default_actions"], "ai_training": "charge"},
           "charge": {"default_price_usd": 0.004, "fallback": "block"}}
    resp = await client.put("/api/v1/policy", json=doc)
    assert resp.status_code == 200, resp.text
    saved = resp.json()
    assert saved["charge"]["default_price_usd"] == 0.004

    # An editor that does not know about pricing must not wipe it.
    doc.pop("charge")
    resp = await client.put("/api/v1/policy", json=doc)
    assert resp.status_code == 200, resp.text
    assert resp.json()["charge"]["default_price_usd"] == 0.004

    body = await _monetize(client)
    assert body["pricing"]["enabled"] is True
    assert body["pricing"]["defaultPriceUsd"] == 0.004

    # Search engines: 422 with the reason.
    bad = {**doc, "default_actions": {**doc["default_actions"], "search_engine": "charge"}}
    resp = await client.put("/api/v1/policy", json=bad)
    assert resp.status_code == 422
    assert "never be charged" in str(resp.json())


def test_family_override_draft_keeps_pricing():
    from fencepost_control.services.overrides import _draft_from

    compiled = compile_policy("s", 1, {"default_actions": {"ai_training": "charge"},
                                       "charge": {"default_price_usd": 0.002}})
    draft = _draft_from(compiled, "monitor")
    draft["family_actions"] = {"openai:gptbot": "block"}
    again = compile_policy("s", 2, draft)  # would raise "no price" if pricing were dropped
    assert again["charge"]["default_price_usd"] == 0.002
