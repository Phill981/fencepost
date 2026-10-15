"""Schema validation for bots.json."""

import json
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from fencepost_bots.loader import BotsFile, load

BOTS_JSON = Path(__file__).resolve().parents[1] / "bots.json"


def _minimal(**overrides) -> dict:
    data = {
        "version": "v2026.10.14.1",
        "families": [
            {
                "id": "openai:gptbot",
                "operator": "OpenAI",
                "name": "GPTBot",
                "ua_tokens": ["GPTBot"],
                "purpose": "training",
                "verify": ["ip", "wba"],
                "ip_ranges": [],
                "ip_ranges_url": None,
                "doc_url": None,
            }
        ],
        "search_engines": [],
        "raw_tools": [],
    }
    data.update(overrides)
    return data


def test_repo_bots_json_is_valid():
    bots = load(BOTS_JSON)
    assert re.fullmatch(r"v\d{4}\.\d{1,2}\.\d{1,2}\.\d+", bots.version)
    assert len(bots.families) >= 30
    assert len(bots.search_engines) >= 6
    assert len(bots.raw_tools) == 8


def test_repo_bots_json_has_expected_entries():
    bots = load(BOTS_JSON)
    family_ids = {family.id for family in bots.families}
    assert {"openai:gptbot", "anthropic:claudebot", "perplexity:perplexity-user"} <= family_ids
    purposes = {family.id: family.purpose for family in bots.families}
    assert purposes["openai:chatgpt-user"] == "agent"
    assert purposes["openai:oai-searchbot"] == "search"
    assert purposes["amazon:amazonbot"] == "search"
    tool_tokens = {token for tool in bots.raw_tools for token in tool.ua_tokens}
    assert {"curl", "Scrapy", "python-requests"} <= tool_tokens


def test_bad_purpose_rejected():
    data = _minimal()
    data["families"][0]["purpose"] = "surveillance"
    with pytest.raises(ValidationError):
        BotsFile.model_validate(data)


def test_bad_verify_rejected():
    data = _minimal()
    data["families"][0]["verify"] = ["carrier-pigeon"]
    with pytest.raises(ValidationError):
        BotsFile.model_validate(data)


def test_bad_version_rejected():
    with pytest.raises(ValidationError):
        BotsFile.model_validate(_minimal(version="2026-10-14"))


def test_bad_cidr_rejected():
    data = _minimal()
    data["families"][0]["ip_ranges"] = ["999.0.0.0/8"]
    with pytest.raises(ValidationError):
        BotsFile.model_validate(data)


def test_duplicate_id_rejected():
    data = _minimal()
    data["families"].append(json.loads(json.dumps(data["families"][0])))
    with pytest.raises(ValidationError):
        BotsFile.model_validate(data)


def test_unknown_field_rejected():
    data = _minimal()
    data["families"][0]["evilness"] = 11
    with pytest.raises(ValidationError):
        BotsFile.model_validate(data)


def test_empty_ua_token_rejected():
    data = _minimal()
    data["families"][0]["ua_tokens"] = ["  "]
    with pytest.raises(ValidationError):
        BotsFile.model_validate(data)


def test_wba_origins_optional_and_validated():
    data = _minimal()
    assert BotsFile.model_validate(data).families[0].wba_origins is None
    data["families"][0]["wba_origins"] = ["https://chatgpt.com"]
    assert BotsFile.model_validate(data).families[0].wba_origins == ["https://chatgpt.com"]
    for bad in (
        [],
        ["http://chatgpt.com"],
        ["https://chatgpt.com/"],
        ["https://chatgpt.com/.well-known/http-message-signatures-directory"],
        ["https://Chatgpt.com"],
        ["https://user@chatgpt.com"],
    ):
        data["families"][0]["wba_origins"] = bad
        with pytest.raises(ValidationError):
            BotsFile.model_validate(data)


def test_repo_bots_json_wba_origins():
    bots = load(BOTS_JSON)
    origins = {family.id: family.wba_origins for family in bots.families}
    # Verified 2026-10-15 against OpenAI's help center and the live directory.
    assert origins["openai:chatgpt-user"] == ["https://chatgpt.com"]
    for family in bots.families:
        if family.wba_origins:
            assert "wba" in family.verify, family.id


def test_dump_omits_unset_wba_origins(tmp_path):
    from fencepost_bots.loader import dump

    data = _minimal()
    data["families"].append(
        {**data["families"][0], "id": "openai:chatgpt-user", "wba_origins": ["https://chatgpt.com"]}
    )
    out = tmp_path / "bots.json"
    dump(BotsFile.model_validate(data), out)
    written = json.loads(out.read_text())
    assert "wba_origins" not in written["families"][0]
    assert written["families"][1]["wba_origins"] == ["https://chatgpt.com"]
    assert load(out) == BotsFile.model_validate(data)
