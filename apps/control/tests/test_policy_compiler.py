import pytest

from fencepost_control.services.policy_compiler import (
    PolicyValidationError,
    blocked_categories,
    compile_policy,
)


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
