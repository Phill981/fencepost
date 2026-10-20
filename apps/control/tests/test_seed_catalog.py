"""The bot catalog is seeded from packages/bots/bots.json."""

import json

from fencepost_control import seed
from fencepost_control.seed import BOT_FAMILIES, bot_catalog, catalog_from_bots_json

TABLE = {
    "families": [
        {"id": "openai:gptbot", "operator": "OpenAI", "ua_tokens": ["GPTBot"],
         "purpose": "training", "verify": ["ip", "wba"], "ip_ranges": ["20.171.206.0/24"]},
        {"id": "anthropic:claude-user", "operator": "Anthropic", "ua_tokens": ["Claude-User"],
         "purpose": "agent", "verify": ["none"], "ip_ranges": []},
        {"id": "microsoft:bingbot", "operator": "Microsoft", "ua_tokens": ["bingbot"],
         "purpose": "search", "verify": ["ip"], "ip_ranges": ["13.66.139.0/24"]},
    ],
    "search_engines": [
        {"id": "microsoft:bingbot", "operator": "Microsoft", "ua_tokens": ["bingbot"],
         "verify": ["rdns", "ip"], "ip_ranges": ["13.66.139.0/24"]},
    ],
}


def by_id(rows):
    return {r["id"]: r for r in rows}


def test_slugs_drop_the_operator_prefix():
    rows = by_id(catalog_from_bots_json(TABLE))
    assert set(rows) == {"gptbot", "claude-user", "bingbot"}


def test_purposes_map_to_policy_groups():
    rows = by_id(catalog_from_bots_json(TABLE))
    assert rows["gptbot"]["purpose"] == "ai_training"
    assert rows["claude-user"]["purpose"] == "ai_agent"


def test_search_engine_wins_a_shared_slug():
    # Listed as AI search family and as search engine: it must be seeded as a
    # search engine so the default policy allows it.
    assert by_id(catalog_from_bots_json(TABLE))["bingbot"]["purpose"] == "search_engine"


def test_verify_method_prefers_the_strongest_signal():
    rows = by_id(catalog_from_bots_json(TABLE))
    assert rows["gptbot"]["verify_method"] == "web_bot_auth"
    assert rows["bingbot"]["verify_method"] == "published_ips"
    assert rows["claude-user"]["verify_method"] == "ua"


def test_falls_back_to_built_in_list_without_a_table(monkeypatch):
    monkeypatch.setattr(seed, "_bots_file", lambda: None)
    assert bot_catalog() is BOT_FAMILIES


def test_falls_back_on_an_unreadable_table(monkeypatch, tmp_path):
    broken = tmp_path / "bots.json"
    broken.write_text("{not json")
    monkeypatch.setattr(seed, "_bots_file", lambda: broken)
    assert bot_catalog() is BOT_FAMILIES


def test_env_override_is_used(monkeypatch, tmp_path):
    path = tmp_path / "bots.json"
    path.write_text(json.dumps(TABLE))
    monkeypatch.setenv("FENCEPOST_BOTS_FILE", str(path))
    assert {r["id"] for r in bot_catalog()} == {"gptbot", "claude-user", "bingbot"}


def test_repo_table_seeds_the_full_catalog(monkeypatch):
    monkeypatch.delenv("FENCEPOST_BOTS_FILE", raising=False)
    rows = by_id(bot_catalog())
    # The real table is far richer than the 12-entry fallback.
    assert len(rows) > len(BOT_FAMILIES)
    for slug in ("duckassistbot", "claude-user", "perplexity-user", "applebot"):
        assert slug in rows, slug


def test_shallow_install_path_does_not_crash(monkeypatch):
    # A container copy lives at /app/src/fencepost_control/seed.py: fewer
    # than five parents, which once raised IndexError and killed the seed.
    monkeypatch.setattr(seed, "__file__", "/app/src/fencepost_control/seed.py")
    monkeypatch.delenv("FENCEPOST_BOTS_FILE", raising=False)
    assert seed._bots_file() is None


async def test_seed_main_never_creates_tables_when_alembic_owns_the_schema(monkeypatch):
    # create_all outside Alembic left tables unrecorded; the next upgrade then
    # failed with DuplicateTable and newer migrations never ran.
    from types import SimpleNamespace

    calls = []

    class FakeConn:
        async def run_sync(self, fn):
            calls.append(fn)

    class FakeBegin:
        async def __aenter__(self):
            return FakeConn()

        async def __aexit__(self, *_exc):
            return False

    class FakeEngine:
        def begin(self):
            return FakeBegin()

        async def dispose(self):
            pass

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

        async def commit(self):
            pass

    async def no_families(_session):
        return 0

    async def no_demo(_session, _owner=None):
        return {"skipped": True}

    async def no_admins(_session, _emails):
        return []

    monkeypatch.setattr(seed, "make_engine", lambda _url: FakeEngine())
    monkeypatch.setattr(seed, "make_sessionmaker", lambda _engine: FakeSession)
    monkeypatch.setattr(seed, "seed_bot_families", no_families)
    monkeypatch.setattr(seed, "seed_demo", no_demo)
    monkeypatch.setattr(seed, "seed_admins", no_admins)

    monkeypatch.setattr(
        seed,
        "get_settings",
        lambda: SimpleNamespace(database_url="x", auto_create_db=False, environment="dev"),
    )
    await seed.main()
    assert calls == [], "seed must not create tables when auto_create_db is off"

    monkeypatch.setattr(
        seed,
        "get_settings",
        lambda: SimpleNamespace(database_url="x", auto_create_db=True, environment="dev"),
    )
    await seed.main()
    assert len(calls) == 1, "SQLite dev still gets its tables"


def test_demo_seed_only_in_dev_or_test_unless_asked():
    from fencepost_control.config import Settings
    from fencepost_control.seed import demo_wanted, parse_args

    assert demo_wanted(Settings(environment="dev"), None)
    assert demo_wanted(Settings(environment="test"), None)
    assert not demo_wanted(Settings(environment="production"), None)
    assert not demo_wanted(Settings(environment="staging"), None)
    # The flags win over the environment in both directions.
    assert demo_wanted(Settings(environment="production"), parse_args(["--demo"]).demo)
    assert not demo_wanted(Settings(environment="dev"), parse_args(["--no-demo"]).demo)
    assert parse_args([]).demo is None
