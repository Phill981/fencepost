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
