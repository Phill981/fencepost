from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from fencepost_cli import cli
from fencepost_cli.classify import Classifier
from fencepost_cli.parsers import iter_records, open_text
from fencepost_cli.report import FOOTER, JSON_SCHEMA, Analysis, render_text, to_json, use_color

PKG = Path(__file__).resolve().parents[1]


def _analyse(path: Path) -> Analysis:
    analysis = Analysis(Classifier())
    with open_text(str(path)) as fh:
        stats, records = iter_records(fh, path.name)
        analysis.add_source(stats, records)
    return analysis


@pytest.fixture
def mixed(fixtures) -> Analysis:
    return _analyse(fixtures / "mixed.log")


def test_report_numbers(mixed):
    data = to_json(mixed)
    t = data["totals"]
    assert t["lines"] == 41
    assert t["malformed"] == 2
    assert t["requests"] == 39
    assert t["ai_crawlers"] == 17  # Bingbot counts as a search engine
    assert t["search_engines"] == 7
    assert t["unverified_automation"] == 5
    assert t["human_or_unknown"] == 10
    assert t["automated"] == 29
    assert t["automated_pct"] == 74.4
    assert t["ai_crawlers_pct"] == 43.6
    assert t["impersonator_requests"] == 5
    assert t["impersonator_ips"] == 2

    fams = {f["id"]: f for f in data["families"]}
    gpt = fams["openai:gptbot"]
    assert (gpt["requests"], gpt["verified"], gpt["impersonator"]) == (8, 5, 3)
    assert gpt["top_paths"][0] == {"path": "/blog/a", "requests": 3}  # query string folded
    assert gpt["purpose"] == "training"
    goog = fams["google:googlebot"]
    assert (goog["requests"], goog["verified"], goog["impersonator"]) == (5, 3, 2)
    claude = fams["anthropic:claudebot"]
    assert (claude["verified"], claude["impersonator"], claude["unverifiable"]) == (0, 0, 4)
    assert fams["raw:curl"]["category"] == "automation"
    assert data["families"][0]["id"] == "openai:gptbot"  # ranked by requests

    imps = {(i["claims"], i["ip"]): i["requests"] for i in data["impersonators"]}
    assert imps == {("openai:gptbot", "203.0.113.7"): 3, ("google:googlebot", "198.51.100.23"): 2}


def test_bytes_only_when_log_has_them(mixed, fixtures):
    data = to_json(mixed)
    assert data["bytes"]["ai_crawlers"] == 78242
    assert "AI crawlers transferred 78.2 kB" in render_text(mixed)
    vercel = _analyse(fixtures / "vercel.jsonl")  # Vercel drains carry no byte counts
    assert to_json(vercel)["bytes"] is None
    assert "transferred" not in render_text(vercel)


def test_json_schema(mixed):
    data = json.loads(json.dumps(to_json(mixed)))
    assert data["schema"] == JSON_SCHEMA
    assert set(data) == {
        "schema", "generator", "bots_table_version", "sources", "totals", "bytes",
        "families", "human_or_unknown", "impersonators", "notes",
    }
    assert data["bots_table_version"].startswith("v")
    assert data["sources"] == [
        {"source": "mixed.log", "format": "combined", "lines": 41, "parsed": 39, "malformed": 2}
    ]
    fam_keys = {
        "id", "name", "operator", "category", "purpose", "requests", "share_pct",
        "verified", "impersonator", "unverifiable", "bytes", "top_paths",
    }
    assert all(set(f) == fam_keys for f in data["families"])
    assert all(
        set(i) == {"claims", "name", "ip", "requests", "user_agent", "top_paths"}
        for i in data["impersonators"]
    )
    assert any("reverse DNS" in note for note in data["notes"])
    assert len(to_json(mixed, top=2)["families"]) == 2


def test_text_report_sections(mixed):
    text = render_text(mixed, color=False)
    assert "\x1b[" not in text
    assert "5 IMPERSONATOR REQUESTS FROM 2 IPS" in text
    assert text.index("IMPERSONATOR REQUESTS") < text.index("WHO IS CRAWLING YOU")
    assert "203.0.113.7" in text and "198.51.100.23" in text
    assert "GPTBot (OpenAI)" in text and "AI training" in text
    assert "unverified automation" in text
    assert "No reverse DNS" in text
    assert text.rstrip().endswith(FOOTER)
    assert FOOTER not in render_text(mixed, footer=False)
    assert "… 2 more" in text  # default --top 10 of 12 families
    assert "… " not in render_text(mixed, top=50).split("WHO IS CRAWLING YOU")[1]


def test_color_always_emits_ansi(mixed):
    assert "\x1b[" in render_text(mixed, color=True)


def test_no_color_respected(monkeypatch):
    tty = io.StringIO()
    tty.isatty = lambda: True  # type: ignore[method-assign]
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert use_color("auto", tty) is True
    monkeypatch.setenv("NO_COLOR", "1")
    assert use_color("auto", tty) is False
    assert use_color("always", tty) is True  # explicit flag beats the env var
    assert use_color("never", tty) is False
    assert use_color("auto", io.StringIO()) is False  # not a terminal


def test_cli_no_color_env(monkeypatch, capsys, fixtures):
    monkeypatch.setenv("NO_COLOR", "1")
    assert cli.main([str(fixtures / "mixed.log"), "--quiet-footer"]) == 0
    out = capsys.readouterr().out
    assert "\x1b[" not in out
    assert FOOTER not in out


def test_cli_json_multiple_files(capsys, fixtures):
    code = cli.main([str(fixtures / "vercel.jsonl"), str(fixtures / "caddy.jsonl"), "--json"])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert [s["format"] for s in data["sources"]] == ["json", "caddy"]
    assert data["totals"]["requests"] == 6
    assert data["totals"]["impersonator_ips"] == 2


def test_cli_missing_file(capsys):
    assert cli.main(["/nonexistent/access.log"]) == 2
    assert "nonexistent" in capsys.readouterr().err


def test_cli_stdin_subprocess(fixtures):
    proc = subprocess.run(
        [sys.executable, "-m", "fencepost_cli", "-", "--json"],
        input=(fixtures / "mixed.log").read_bytes(),
        capture_output=True,
        check=True,
    )
    assert json.loads(proc.stdout)["totals"]["requests"] == 39


def test_bots_copy_has_not_drifted():
    source = PKG.parent / "bots" / "bots.json"
    if not source.exists():
        pytest.skip("not inside the Fencepost monorepo")
    copy = PKG / "src" / "fencepost_cli" / "data" / "bots.json"
    assert copy.read_bytes() == source.read_bytes(), (
        "src/fencepost_cli/data/bots.json drifted from packages/bots/bots.json; "
        "run `uv run python scripts/sync_bots.py`"
    )


def test_log_derived_text_cannot_reach_the_terminal_raw():
    from fencepost_cli.parsers import ParseStats, Record

    analysis = Analysis(Classifier())
    evil_path = "/x\x1b[2J\x1b]0;pwned\x07‮"
    records = [
        Record(ip="203.0.113.9\x1b[31m", ua="Mozilla/5.0 (compatible; GPTBot/1.1)", path=evil_path),
        Record(ip="198.51.100.1", ua="curl/8.0", path=evil_path),
    ]
    analysis.add_source(ParseStats(source="evil\x1b[1m.log", format="combined"), records)
    for color in (False, True):
        text = render_text(analysis, color=color)
        plain = text.replace("\x1b[", "<CSI>") if not color else text
        # Our own styling may use CSI sequences; nothing else may.
        for bad in ("\x1b[2J", "\x1b]0;", "\x07", "‮", "\x1b[31m\n"):
            assert bad not in plain
        assert "\\x1b[2J" in text
        assert "\\u202e" in text
        assert "\\x1b[1m.log" in text
