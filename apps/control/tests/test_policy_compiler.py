from types import SimpleNamespace

import pytest

from fencepost_control.services.policy_compiler import (
    PolicyValidationError,
    blocked_categories,
    compile_policy,
    family_alias_map,
)

CATALOG = [
    SimpleNamespace(id="gptbot", operator="OpenAI", ua_tokens=["GPTBot"]),
    SimpleNamespace(id="googlebot", operator="Google", ua_tokens=["Googlebot"]),
    SimpleNamespace(id="ccbot", operator="Common Crawl", ua_tokens=["CCBot"]),
]


def test_compile_minimal_draft_fills_defaults():
    compiled = compile_policy("site_abc", 1, {})
    assert compiled["site"] == "site_abc"
    assert compiled["version"] == 1
    assert compiled["default_mode"] == "monitor"
    assert compiled["default_actions"]["ai_training"] == "block"
    assert compiled["default_actions"]["search_engine"] == "allow"
    assert compiled["routes"] == []
    assert compiled["allowlist"] == []


def test_compile_full_draft_matches_contract_schema():
    draft = {
        "default_mode": "monitor",
        "default_actions": {"ai_search": "limit", "unknown": "allow"},
        "routes": [
            {"pattern": "/blog/*", "mode": "enforce", "actions": {"ai_training": "block"}}
        ],
        "allowlist": [{"kind": "ua", "value": "MyMonitor/1.0"}],
    }
    compiled = compile_policy("site_x", 4, draft)
    assert set(compiled) == {
        "site",
        "version",
        "default_mode",
        "default_actions",
        "family_actions",
        "routes",
        "allowlist",
    }
    assert compiled["routes"][0] == {
        "pattern": "/blog/*",
        "mode": "enforce",
        "actions": {"ai_training": "block"},
    }
    assert compiled["allowlist"] == [{"kind": "ua", "value": "MyMonitor/1.0"}]


def test_compile_rejects_invalid_action():
    with pytest.raises(PolicyValidationError) as exc:
        compile_policy("site_x", 1, {"default_actions": {"ai_training": "nuke"}})
    assert any("invalid action" in e for e in exc.value.errors)


def test_compile_rejects_unknown_category_and_bad_pattern():
    with pytest.raises(PolicyValidationError) as exc:
        compile_policy(
            "site_x",
            1,
            {
                "default_actions": {"martians": "block"},
                "routes": [{"pattern": "blog/*", "actions": {}}],
            },
        )
    errors = "\n".join(exc.value.errors)
    assert "unknown category" in errors
    assert "must be a path starting with '/'" in errors


def test_compile_rejects_bad_allowlist_kind():
    with pytest.raises(PolicyValidationError):
        compile_policy("site_x", 1, {"allowlist": [{"kind": "country", "value": "AT"}]})


# --- family_actions ---


def test_family_alias_map_builds_canonical_operator_ids():
    aliases = family_alias_map(CATALOG)
    assert aliases["gptbot"] == "openai:gptbot"
    assert aliases["openai:gptbot"] == "openai:gptbot"
    assert aliases["ccbot"] == "commoncrawl:ccbot"  # operator spaces stripped
    assert aliases["googlebot"] == "google:googlebot"


def test_compile_carries_family_actions_into_compiled_json():
    compiled = compile_policy(
        "site_x",
        2,
        {"family_actions": {"GPTBot": "allow", "googlebot": "block"}},
        valid_families=family_alias_map(CATALOG),
    )
    assert compiled["family_actions"] == {
        "openai:gptbot": "allow",
        "google:googlebot": "block",
    }


def test_compile_without_catalog_normalises_family_ids_only():
    compiled = compile_policy(
        "site_x", 2, {"family_actions": {"OpenAI:GPTBot": "limit"}}
    )
    assert compiled["family_actions"] == {"openai:gptbot": "limit"}


def test_compile_rejects_unknown_family_listing_valid_ids():
    with pytest.raises(PolicyValidationError) as exc:
        compile_policy(
            "site_x",
            1,
            {"family_actions": {"evilbot": "block"}},
            valid_families=family_alias_map(CATALOG),
        )
    errors = "\n".join(exc.value.errors)
    assert "unknown family" in errors and "'evilbot'" in errors
    # the error names the valid canonical ids
    for valid in ("openai:gptbot", "google:googlebot", "commoncrawl:ccbot"):
        assert valid in errors


def test_compile_rejects_invalid_family_action():
    with pytest.raises(PolicyValidationError) as exc:
        compile_policy(
            "site_x",
            1,
            {"family_actions": {"gptbot": "nuke"}},
            valid_families=family_alias_map(CATALOG),
        )
    assert any("invalid action for family" in e for e in exc.value.errors)


def test_compiled_doc_round_trips_as_draft():
    aliases = family_alias_map(CATALOG)
    first = compile_policy(
        "site_x", 1, {"family_actions": {"gptbot": "allow"}}, valid_families=aliases
    )
    second = compile_policy("site_x", 2, first, valid_families=aliases)
    assert second["family_actions"] == {"openai:gptbot": "allow"}
    assert second["version"] == 2


def test_blocked_categories_includes_route_blocks():
    compiled = compile_policy(
        "site_x",
        1,
        {
            "default_actions": {"ai_training": "limit"},
            "routes": [{"pattern": "/docs/*", "actions": {"ai_search": "block"}}],
        },
    )
    assert "ai_search" in blocked_categories(compiled)
    assert "ai_training" not in blocked_categories(compiled)
