"""Updater behaviour: parsing, diffing, version bumps, dry-run. No network."""

import datetime as dt
import json
from pathlib import Path

import httpx
import pytest

from fencepost_bots.loader import load
from fencepost_bots.updater import bump_version, parse_ranges, update

BOTS_JSON = Path(__file__).resolve().parents[1] / "bots.json"
TODAY = dt.date(2026, 10, 15)


@pytest.fixture()
def bots_path(tmp_path: Path) -> Path:
    """A copy of the repo bots.json normalised to a fixed version with empty
    ranges, so tests stay independent of the live (hydrated) data."""
    target = tmp_path / "bots.json"
    data = json.loads(BOTS_JSON.read_text())
    data["version"] = "v2026.10.14.1"
    for section in ("families", "search_engines"):
        for entry in data[section]:
            entry["ip_ranges"] = []
    target.write_text(json.dumps(data))
    return target


def mock_client(responses: dict[str, object], fail: set[str] | None = None) -> httpx.Client:
    """An httpx client whose transport serves canned payloads by URL."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if fail and url in fail:
            return httpx.Response(500)
        if url in responses:
            return httpx.Response(200, json=responses[url])
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


# --- parse_ranges ---------------------------------------------------------


def test_parse_ranges_prefix_format():
    payload = {
        "prefixes": [
            {"ipv4Prefix": "203.0.113.0/24"},
            {"ipv6Prefix": "2001:db8::/32"},
            {"unknownKey": "ignored"},
        ]
    }
    assert parse_ranges(payload) == sorted(["203.0.113.0/24", "2001:db8::/32"])


def test_parse_ranges_plain_list_and_dedup():
    assert parse_ranges(["198.51.100.0/24", "198.51.100.0/24"]) == ["198.51.100.0/24"]


def test_parse_ranges_skips_invalid():
    assert parse_ranges({"prefixes": [{"ipv4Prefix": "not-an-ip"}]}) == []


# --- bump_version ---------------------------------------------------------


def test_bump_version_new_day_resets_sequence():
    assert bump_version("v2026.10.14.3", TODAY) == "v2026.10.15.1"


def test_bump_version_same_day_increments():
    assert bump_version("v2026.10.15.1", TODAY) == "v2026.10.15.2"


def test_bump_version_rejects_garbage():
    with pytest.raises(ValueError):
        bump_version("banana", TODAY)


# --- update ---------------------------------------------------------------


def test_update_writes_new_ranges_version_and_changelog(bots_path: Path):
    client = mock_client(
        {"https://openai.com/gptbot.json": {"prefixes": [{"ipv4Prefix": "203.0.113.0/24"}]}}
    )
    result = update(bots_path, client=client, today=TODAY)

    assert result.changed
    assert result.old_version == "v2026.10.14.1"
    assert result.new_version == "v2026.10.15.1"
    assert [diff.id for diff in result.diffs] == ["openai:gptbot"]
    assert result.diffs[0].added == ["203.0.113.0/24"]

    written = load(bots_path)
    assert written.version == "v2026.10.15.1"
    gptbot = next(family for family in written.families if family.id == "openai:gptbot")
    assert gptbot.ip_ranges == ["203.0.113.0/24"]

    changelog = (bots_path.parent / "CHANGELOG.md").read_text()
    assert "v2026.10.15.1" in changelog
    assert "openai:gptbot" in changelog


def test_update_no_change_keeps_version_and_file(bots_path: Path):
    before = bots_path.read_text()
    # Every reachable URL 404s -> errors recorded, nothing diffed.
    result = update(bots_path, client=mock_client({}), today=TODAY)
    assert not result.changed
    assert result.new_version == result.old_version
    assert bots_path.read_text() == before
    assert not (bots_path.parent / "CHANGELOG.md").exists()


def test_update_identical_ranges_is_not_a_change(bots_path: Path):
    data = json.loads(bots_path.read_text())
    for family in data["families"]:
        if family["id"] == "openai:gptbot":
            family["ip_ranges"] = ["203.0.113.0/24"]
    bots_path.write_text(json.dumps(data))
    client = mock_client(
        {"https://openai.com/gptbot.json": {"prefixes": [{"ipv4Prefix": "203.0.113.0/24"}]}}
    )
    result = update(bots_path, client=client, today=TODAY)
    assert all(diff.id != "openai:gptbot" for diff in result.diffs)


def test_update_dry_run_reports_but_writes_nothing(bots_path: Path):
    before = bots_path.read_text()
    client = mock_client(
        {"https://openai.com/gptbot.json": {"prefixes": [{"ipv4Prefix": "203.0.113.0/24"}]}}
    )
    result = update(bots_path, client=client, dry_run=True, today=TODAY)
    assert result.changed
    assert result.new_version == "v2026.10.15.1"
    assert bots_path.read_text() == before
    assert not (bots_path.parent / "CHANGELOG.md").exists()


def test_update_fetch_error_is_isolated(bots_path: Path):
    client = mock_client(
        {"https://openai.com/gptbot.json": {"prefixes": [{"ipv4Prefix": "203.0.113.0/24"}]}},
        fail={"https://www.bing.com/toolbox/bingbot.json"},
    )
    result = update(bots_path, client=client, today=TODAY)
    assert result.changed  # gptbot still updated
    assert "microsoft:bingbot" in result.errors
    assert "openai:gptbot" not in result.errors


def test_update_search_engine_ranges_also_refresh(bots_path: Path):
    url = "https://developers.google.com/static/search/apis/ipranges/googlebot.json"
    client = mock_client({url: {"prefixes": [{"ipv6Prefix": "2001:db8:1::/48"}]}})
    result = update(bots_path, client=client, today=TODAY)
    ids = {diff.id for diff in result.diffs}
    # googlebot.json feeds both the GoogleOther family and the Googlebot engine
    assert {"google:googleother", "google:googlebot"} <= ids
    written = load(bots_path)
    googlebot = next(se for se in written.search_engines if se.id == "google:googlebot")
    assert googlebot.ip_ranges == ["2001:db8:1::/48"]
