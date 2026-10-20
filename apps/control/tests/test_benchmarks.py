"""Benchmarks vs similar sites + policy recommendations (services/benchmarks.py).

Covers: consent gating both ways (a non-consenting org neither sees nor
contributes), k-anonymity on sites AND orgs (and only sites with traffic count
for benchmarks), self/own-org exclusion, sample-weighted aggregates against the
raw-row ClickHouse emulator, percentile math, plan-tier narrowing, the
recommendation precedence (family override > group default, routes ignored),
the 70% threshold, the search-engine guard, applying through the existing
blocked-action path, the consent endpoints, the lab seed and the migration.
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base
from fencepost_control.main import create_app
from fencepost_control.models import AuditLog, Org, Policy, Site
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services import benchmarks as svc
from fencepost_control.services.alerts import RecordingNotifier
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.policy_compiler import compile_policy

from .chfake import EventStore, event

NOW = datetime(2026, 10, 14, 12, 0, 0)
RECENT = NOW - timedelta(hours=2)
CH_URL = "http://fencepost:fencepost@ch:8123/?database=fp"


@pytest.fixture(autouse=True)
def frozen_now(monkeypatch):
    monkeypatch.setattr(svc, "utcnow", lambda: NOW)


def _settings(open_dashboard: bool = True) -> Settings:
    return Settings(
        _env_file=None, environment="test", database_url="sqlite+aiosqlite://",
        secret_key="test-secret", internal_token="dev-internal-token",
        auto_create_db=False, enable_scheduler=False, resend_api_key=None,
        github_client_id=None, github_client_secret=None, stripe_secret_key=None,
        clickhouse_url=None, open_dashboard=open_dashboard,
    )


class World:
    """An app (lab mode) whose first active site is ``mine`` in org ``me``."""

    def __init__(self, app):
        self.app = app
        self.store: EventStore | None = None
        self.ch_client: httpx.AsyncClient | None = None
        self.events: list[dict] = []
        self.n = 0

    async def org(self, name: str, consent: bool = True, plan: str = "growth") -> str:
        async with self.app.state.sessionmaker() as s:
            org = Org(name=name, plan=plan, share_benchmarks=consent)
            s.add(org)
            await s.commit()
            return org.id

    async def site(self, org_id: str, name: str, draft: dict | None = None,
                   policy: bool = True) -> str:
        self.n += 1
        async with self.app.state.sessionmaker() as s:
            site = Site(org_id=org_id, name=name, domains=[f"{name.lower()}.example"],
                        created_at=NOW - timedelta(days=100 - self.n))
            s.add(site)
            await s.flush()
            if policy:
                compiled = compile_policy(site.id, 1, {"default_mode": "enforce", **(draft or {})})
                s.add(Policy(site_id=site.id, version=1, compiled_json=compiled))
            await s.commit()
            return site.id

    def traffic(self, site_id: str, automated_pct: float, blocked_pct: float = 0.0,
                unverified_pct: float = 0.0) -> None:
        """10,000 real requests: humans + verified GPTBot (some blocked) + unverified scrapy."""
        def n(pct: float) -> int:
            return round(pct * 100)

        human = n(100 - automated_pct)
        verified = n(automated_pct - unverified_pct)
        blocked = n(blocked_pct)
        rows = (
            ({"family": "", "score": 5}, human),
            ({"family": "openai:gptbot", "verified": 1, "score": 80}, verified - blocked),
            ({"family": "openai:gptbot", "verified": 1, "score": 80, "verdict": "block"},
             blocked),
            ({"family": "raw:scrapy", "score": 95, "verdict": "limit"}, n(unverified_pct)),
        )
        for fields, weight in rows:
            if weight > 0:
                self.events.append(event(RECENT, site_id=site_id, sample_rate=weight, **fields))

    def connect(self) -> EventStore:
        self.store = EventStore(self.events)
        self.app.state.settings.clickhouse_url = CH_URL
        self.ch_client = httpx.AsyncClient(transport=httpx.MockTransport(self.store))
        self.app.state.clickhouse_client = self.ch_client
        return self.store

    async def get(self, path: str, **params) -> dict:
        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            resp = await c.get(path, params=params)
        assert resp.status_code == 200, resp.text
        return resp.json()

    async def post(self, path: str, body: dict, method: str = "POST") -> httpx.Response:
        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            return await c.request(method, path, json=body)


@pytest.fixture
async def world():
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app(settings=_settings(), engine=engine)
    app.state.emailer = ConsoleEmailer()
    app.state.stripe = FakeStripe()
    app.state.notifier = RecordingNotifier()
    async with app.state.sessionmaker() as s:
        await seed_bot_families(s)
        await s.commit()
    w = World(app)
    w.me = await w.org("Me")
    w.mine = await w.site(w.me, "Mine", {"default_actions": {"unverified_automation": "allow"}})
    yield w
    if w.ch_client is not None:
        await w.ch_client.aclose()
    await engine.dispose()


async def _cohort(w: World, values=(10, 20, 30, 40, 50), orgs: int = 3, **kw) -> list[str]:
    """Foreign consenting sites with the given automated shares, spread over `orgs`."""
    org_ids = [await w.org(f"Org {i}") for i in range(orgs)]
    ids = []
    for i, pct in enumerate(values):
        sid = await w.site(org_ids[i % orgs], f"Peer{i}", kw.get("draft"))
        w.traffic(sid, pct)
        ids.append(sid)
    return ids


# --------------------------------------------------------------------------
# Percentile math (pure)
# --------------------------------------------------------------------------

def test_quantile_interpolates_linearly():
    assert svc.quantile([10, 20, 30, 40, 50], 0.5) == 30
    assert svc.quantile([50, 10, 40, 20, 30], 0.25) == 20  # order-insensitive
    assert svc.quantile([1, 2, 3, 4], 0.5) == 2.5
    assert svc.quantile([1, 2, 3, 4], 0.75) == pytest.approx(3.25)
    with pytest.raises(ValueError):
        svc.quantile([], 0.5)


def test_percentile_rank_counts_ties_half():
    cohort = [10, 20, 30, 40, 50]
    assert svc.percentile_rank(38, cohort) == 60.0
    assert svc.percentile_rank(30, cohort) == 50.0
    assert svc.percentile_rank(5, cohort) == 0.0
    assert svc.percentile_rank(99, cohort) == 100.0


def test_k_requires_sites_and_orgs():
    s = [svc.CohortSite(f"s{i}", f"o{i % 3}", "growth") for i in range(5)]
    assert svc.meets_k(s)
    assert not svc.meets_k(s[:4])
    two_orgs = [svc.CohortSite(f"s{i}", f"o{i % 2}", "growth") for i in range(8)]
    assert not svc.meets_k(two_orgs)
    assert svc.shortfall_reason(two_orgs) == "Not enough consenting organizations yet (2/3)"
    assert svc.shortfall_reason(s[:2]) == "Not enough consenting sites yet (2/5)"


# --------------------------------------------------------------------------
# Benchmarks: consent + k-anonymity
# --------------------------------------------------------------------------

async def test_non_consenting_org_cannot_see_benchmarks(world):
    await _cohort(world)
    async with world.app.state.sessionmaker() as s:
        (await s.get(Org, world.me)).share_benchmarks = False
        await s.commit()
    store = world.connect()
    body = await world.get("/api/v1/benchmarks", range="7d")
    assert body == {
        "available": False,
        "consent": False,
        "reason": svc.NO_CONSENT_REASON,
        "reasonCode": "no_consent",
    }
    rec = await world.get("/api/v1/recommendations")
    assert rec["available"] is False and rec["consent"] is False
    assert store.queries == []  # nothing about anyone was even read


async def test_non_consenting_org_never_contributes(world):
    peers = await _cohort(world)
    outsider = await world.org("Outsider", consent=False)
    secret = await world.site(outsider, "Secret")
    world.traffic(secret, 99)
    store = world.connect()
    body = await world.get("/api/v1/benchmarks", range="7d")
    assert body["available"] is True
    sent = store.queries[0]
    assert secret not in sent
    auto = next(m for m in body["metrics"] if m["key"] == "automated")
    assert auto["median"] == 30.0 and auto["p75"] == 40.0  # 99% outsider ignored
    assert all(p not in json.dumps(body) for p in [*peers, secret, "Org 0", "Peer0"])


async def test_below_k_sites_is_unavailable(world):
    await _cohort(world, values=(10, 20, 30, 40))
    world.connect()
    body = await world.get("/api/v1/benchmarks", range="7d")
    assert body["available"] is False
    assert body["reason"] == "Not enough consenting sites yet (4/5)"
    assert "metrics" not in body


async def test_below_k_orgs_is_unavailable(world):
    await _cohort(world, values=(10, 20, 30, 40, 50, 60), orgs=2)
    world.connect()
    body = await world.get("/api/v1/benchmarks", range="7d")
    assert body["available"] is False
    assert body["reason"] == "Not enough consenting organizations yet (2/3)"


async def test_only_sites_with_traffic_count_towards_k(world):
    ids = await _cohort(world)
    world.events[:] = [e for e in world.events if e["site_id"] != ids[0]]
    world.connect()
    body = await world.get("/api/v1/benchmarks", range="7d")
    assert body["available"] is False
    assert body["reason"] == "Not enough consenting sites yet (4/5)"


async def test_own_site_and_sibling_sites_are_excluded(world):
    world.traffic(world.mine, 38)
    for i in range(5):  # consenting, but the requester's own org
        world.traffic(await world.site(world.me, f"Sibling{i}"), 90)
    await _cohort(world, values=(10, 20, 30, 40))
    world.connect()
    body = await world.get("/api/v1/benchmarks", range="7d")
    assert body["reason"] == "Not enough consenting sites yet (4/5)"


async def test_no_clickhouse_is_honest_not_demo(world):
    await _cohort(world)
    body = await world.get("/api/v1/benchmarks", range="30d")
    assert body == {
        "available": False,
        "consent": True,
        "reason": svc.NO_CLICKHOUSE_REASON,
        "reasonCode": "no_clickhouse",
    }


# --------------------------------------------------------------------------
# Benchmarks: numbers
# --------------------------------------------------------------------------

async def test_benchmarks_site_vs_cohort(world):
    world.traffic(world.mine, 38, blocked_pct=5, unverified_pct=8)
    await _cohort(world)
    store = world.connect()
    body = await world.get("/api/v1/benchmarks", range="7d")
    assert body["available"] is True and body["range"] == "7d"
    assert body["cohort"] == {"label": "Consenting sites on the Growth plan", "tier": "growth",
                              "size": "5–9 sites", "sizeRange": "5–9"}
    by_key = {m["key"]: m for m in body["metrics"]}
    assert list(by_key) == ["automated", "verifiedAi", "unverified", "blocked"]
    assert by_key["automated"] == {
        "key": "automated", "label": "Automated share", "means": "of requests are automated",
        "site": 38.0, "median": 30.0, "p25": 20.0, "p75": 40.0, "percentile": 60.0,
    }
    assert by_key["verifiedAi"]["site"] == 30.0
    assert by_key["unverified"]["site"] == 8.0
    assert by_key["blocked"]["site"] == 5.0
    assert by_key["blocked"]["median"] == 0.0
    # ONE grouped query over the cohort (+ the optional referral query).
    grouped = [q for q in store.queries if "referer_host" not in q]
    assert len(grouped) == 1 and "GROUP BY site_id" in grouped[0]


async def test_aggregates_are_sample_weighted(world):
    # 1 row standing for 90 human requests vs 10 rows of 1 bot request each:
    # weighted = 10% automated; counting rows would say 10/11 = 90.9%.
    world.events.append(event(RECENT, site_id=world.mine, family="", score=5, sample_rate=90))
    for _ in range(10):
        world.events.append(event(RECENT, site_id=world.mine, family="raw:scrapy", score=95,
                                  verdict="limit"))
    await _cohort(world)
    store = world.connect()
    body = await world.get("/api/v1/benchmarks", range="7d")
    auto = next(m for m in body["metrics"] if m["key"] == "automated")
    assert auto["site"] == 10.0
    assert all("count()" not in q for q in store.queries)
    assert "sum(sample_rate)" in store.queries[0]


async def test_cohort_numbers_round_to_one_decimal(world):
    world.traffic(world.mine, 33.33)
    await _cohort(world, values=(10.04, 20.06, 30.07, 40.01, 50.02))
    world.connect()
    body = await world.get("/api/v1/benchmarks", range="7d")
    auto = next(m for m in body["metrics"] if m["key"] == "automated")
    assert auto["median"] == 30.1 and auto["p25"] == 20.1 and auto["site"] == 33.3


async def test_plan_tier_narrows_only_when_it_passes_k(world):
    await _cohort(world)  # 5 growth sites
    agencies = [await world.org(f"Agency {i}", plan="agency") for i in range(3)]
    for i, oid in enumerate(agencies):
        world.traffic(await world.site(oid, f"Agency{i}"), 90)
    world.connect()
    body = await world.get("/api/v1/benchmarks", range="7d")
    assert body["cohort"]["tier"] == "growth"  # the 3 agency sites are left out
    assert next(m for m in body["metrics"] if m["key"] == "automated")["median"] == 30.0

    async with world.app.state.sessionmaker() as s:
        (await s.get(Org, world.me)).plan = "agency"
        await s.commit()
    body = await world.get("/api/v1/benchmarks", range="7d")
    assert body["cohort"] == {
        "label": "All consenting sites", "tier": None, "size": "5–9 sites", "sizeRange": "5–9"
    }


# --------------------------------------------------------------------------
# Recommendations
# --------------------------------------------------------------------------

def _seen(w: World, family: str, verified: int = 0, rows: int = 3) -> None:
    for _ in range(rows):
        w.events.append(event(RECENT, site_id=w.mine, family=family, verified=verified,
                              score=90))


async def _policy_cohort(w: World, drafts: list[dict]) -> list[str]:
    orgs = [await w.org(f"Pol {i}") for i in range(3)]
    return [await w.site(orgs[i % 3], f"Pol{i}", d) for i, d in enumerate(drafts)]


BLOCK_BYTESPIDER = {"family_actions": {"bytedance:bytespider": "block"}}


async def test_recommends_at_seventy_percent_with_text_and_apply(world):
    _seen(world, "bytedance:bytespider")
    await _policy_cohort(world, [BLOCK_BYTESPIDER] * 4 + [{}])
    world.connect()
    body = await world.get("/api/v1/recommendations")
    assert body["available"] is True and body["threshold"] == 0.7
    [rec] = body["recommendations"]
    assert rec["text"] == "80% of similar sites block Bytespider (you: allow)"
    assert rec["current"] == "allow" and rec["suggested"] == "block"
    assert rec["direction"] == "stricter" and rec["sharePct"] == 80.0
    assert rec["apply"] == {"family": "bytedance:bytespider", "action": "block"}


async def test_below_seventy_percent_no_recommendation(world):
    _seen(world, "bytedance:bytespider")
    await _policy_cohort(world, [BLOCK_BYTESPIDER] * 3 + [{}] * 2)  # 60%
    world.connect()
    body = await world.get("/api/v1/recommendations")
    assert body["available"] is True and body["recommendations"] == []


async def test_precedence_override_beats_default_and_routes_are_ignored(world):
    _seen(world, "bytedance:bytespider")
    block_default = {"default_actions": {"unverified_automation": "block"}}
    await _policy_cohort(world, [
        BLOCK_BYTESPIDER,
        BLOCK_BYTESPIDER,
        block_default,  # group default → block
        # default block, but the family override wins → allow
        {**block_default, "family_actions": {"bytedance:bytespider": "allow"}},
        # a /blog/* route rule blocks, site-wide default allows → allow
        {"default_actions": {"unverified_automation": "allow"},
         "routes": [{"pattern": "/blog/*", "actions": {"unverified_automation": "block"}}]},
    ])
    world.connect()
    body = await world.get("/api/v1/recommendations")
    assert body["recommendations"] == []  # 3/5 = 60% block, not 100%

    # flip the route-only site to a family override → 4/5 = 80%
    svc_body = svc.build_recommendations(
        [{"family": "bytedance:bytespider", "v": 0, "c": 3}],
        compile_policy("x", 1, {"default_actions": {"unverified_automation": "allow"}}),
        [compile_policy("p", 1, d) for d in (BLOCK_BYTESPIDER, BLOCK_BYTESPIDER,
                                             block_default, BLOCK_BYTESPIDER, {})],
        {"bytedance:bytespider": "bytedance:bytespider"},
        {},
    )
    assert [r["sharePct"] for r in svc_body] == [80.0]


async def test_never_recommends_blocking_a_search_engine(world):
    _seen(world, "google:googlebot", verified=1)
    _seen(world, "bytedance:bytespider")
    both = {"family_actions": {"google:googlebot": "block", "bytedance:bytespider": "block"}}
    await _policy_cohort(world, [both] * 5)
    world.connect()
    recs = (await world.get("/api/v1/recommendations"))["recommendations"]
    assert [r["family"] for r in recs] == ["bytedance:bytespider"]


async def test_looser_recommendation_and_no_rec_when_matching(world):
    _seen(world, "openai:gptbot", verified=1)  # ai_training: baseline block at mine
    _seen(world, "bytedance:bytespider")  # mine allows unverified; cohort too
    allow_training = {"default_actions": {"ai_training": "allow",
                                          "unverified_automation": "allow"}}
    await _policy_cohort(world, [allow_training] * 5)
    world.connect()
    [rec] = (await world.get("/api/v1/recommendations"))["recommendations"]
    assert rec["family"] == "openai:gptbot"
    assert rec["direction"] == "looser"
    assert rec["text"] == "100% of similar sites allow GPTBot (you: block)"


async def test_recommendations_k_counts_sites_with_a_policy(world):
    _seen(world, "bytedance:bytespider")
    orgs = [await world.org(f"Pol {i}") for i in range(3)]
    for i in range(5):
        await world.site(orgs[i % 3], f"Pol{i}", BLOCK_BYTESPIDER, policy=i < 4)
    world.connect()
    body = await world.get("/api/v1/recommendations")
    assert body["available"] is False
    assert body["reason"] == "Not enough consenting sites yet (4/5)"


async def test_apply_goes_through_the_blocked_action_path(world):
    _seen(world, "bytedance:bytespider")
    await _policy_cohort(world, [BLOCK_BYTESPIDER] * 5)
    world.connect()
    [rec] = (await world.get("/api/v1/recommendations"))["recommendations"]
    resp = await world.post("/api/v1/blocked/action", rec["apply"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["familyActions"] == {"bytedance:bytespider": "block"}
    async with world.app.state.sessionmaker() as s:
        audits = (await s.scalars(select(AuditLog).where(
            AuditLog.action == "policy.family_override"))).all()
    assert [a.diff_json["via"] for a in audits] == ["dashboard-blocked"]
    # applied → the cohort now agrees with us, the card disappears
    assert (await world.get("/api/v1/recommendations"))["recommendations"] == []


# --------------------------------------------------------------------------
# Consent endpoints
# --------------------------------------------------------------------------

async def test_consent_toggle_round_trip_and_audit(world):
    async with world.app.state.sessionmaker() as s:
        (await s.get(Org, world.me)).share_benchmarks = False
        await s.commit()
    body = await world.get("/api/v1/benchmarks/consent")
    assert body["shareBenchmarks"] is False
    assert body["minSites"] == 5 and body["minOrgs"] == 3
    assert any("Routes" in x for x in body["neverShared"])
    resp = await world.post("/api/v1/benchmarks/consent", {"shareBenchmarks": True}, "PUT")
    assert resp.status_code == 200 and resp.json()["shareBenchmarks"] is True
    assert (await world.get("/api/v1/benchmarks/consent"))["shareBenchmarks"] is True
    async with world.app.state.sessionmaker() as s:
        log = await s.scalar(select(AuditLog).where(AuditLog.action == "org.share_benchmarks"))
    assert log.diff_json == {"from": False, "to": True}


async def test_new_orgs_default_to_not_sharing(client, session_user):
    resp = await client.post(f"/api/v1/orgs/{session_user['org_id']}/sites",
                             json={"name": "S", "domains": ["s.example"]})
    assert resp.status_code == 201
    body = (await client.get("/api/v1/benchmarks/consent")).json()
    assert body["shareBenchmarks"] is False
    bench = (await client.get("/api/v1/benchmarks")).json()
    assert bench["consent"] is False


async def test_consent_requires_auth_outside_lab(client):
    resp = await client.put("/api/v1/benchmarks/consent", json={"shareBenchmarks": True})
    assert resp.status_code == 401


# --------------------------------------------------------------------------
# Lab seed + migration
# --------------------------------------------------------------------------

async def test_seed_demo_cohort_is_idempotent_and_passes_k(world):
    async with world.app.state.sessionmaker() as s:
        await seed_demo(s)
        await s.commit()
        first = await svc.seed_demo_cohort(s)
        await s.commit()
        again = await svc.seed_demo_cohort(s)
        await s.commit()
        demo_org = await s.get(Org, first["demoOrg"])
        assert demo_org.share_benchmarks is True
        cohort = await svc.consenting_cohort(s, demo_org.id)
    assert len(first["sites"]) == 6 and len(first["orgs"]) == 3
    assert again["sites"] == [] and again["orgs"] == []
    assert again["cohortSites"] == first["cohortSites"]
    assert svc.meets_k([c for c in cohort if c.id in first["cohortSites"]])


async def test_seeded_cohort_benchmarks_end_to_end(world):
    async with world.app.state.sessionmaker() as s:
        seeded = await svc.seed_demo_cohort(s, consent_demo_org=False)
        await s.commit()
    for row in svc.demo_cohort_events(seeded["cohortSites"], now=NOW):
        world.events.append({**row, "ts": datetime.strptime(row["ts"], "%Y-%m-%d %H:%M:%S")})
    world.traffic(world.mine, 38)
    _seen(world, "bytedance:bytespider")
    world.connect()
    bench = await world.get("/api/v1/benchmarks", range="7d")
    assert bench["available"] is True
    assert bench["cohort"]["tier"] is None  # 4 growth sites < k → all consenting
    recs = (await world.get("/api/v1/recommendations"))["recommendations"]
    assert recs and recs[0]["family"] == "bytedance:bytespider"


def test_migration_is_drift_free_and_defaults_off(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    db = tmp_path / "m.db"
    env = {**os.environ, "FENCEPOST_DATABASE_URL": f"sqlite+aiosqlite:///{db}"}
    for args in (["upgrade", "head"], ["check"]):
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=root, env=env, capture_output=True, text=True, timeout=120,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
    import sqlite3

    con = sqlite3.connect(db)
    con.execute("INSERT INTO orgs (id, name, plan, region, created_at) "
                "VALUES ('org_x', 'X', 'free', 'eu', '2026-01-01')")
    assert con.execute("SELECT share_benchmarks FROM orgs").fetchone() == (0,)
    con.close()
