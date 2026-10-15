from __future__ import annotations

import gzip
import json

import pytest

from fencepost_cli.parsers import (
    detect_format,
    iter_records,
    open_text,
    parse_caddy,
    parse_combined,
    parse_json,
)

COMBINED = (
    '20.171.206.10 - - [15/Oct/2026:08:00:12 +0000] "GET /blog/a?x=1 HTTP/1.1" 200 5120 '
    '"https://example.com/" "Mozilla/5.0 (compatible; GPTBot/1.2; +https://openai.com/gptbot)"'
)


def test_combined_line():
    rec = parse_combined(COMBINED)
    assert rec is not None
    assert rec.ip == "20.171.206.10"
    assert rec.path == "/blog/a?x=1"
    assert rec.status == 200
    assert rec.bytes == 5120
    assert "GPTBot" in rec.ua
    assert rec.ts == "15/Oct/2026:08:00:12 +0000"


def test_combined_dash_bytes_escaped_quote_and_docker_prefix():
    line = (
        '2026-10-15T08:00:12.123456789Z 1.2.3.4 - - [15/Oct/2026:08:00:12 +0000] '
        '"GET / HTTP/1.1" 304 - "-" "weird \\"quoted\\" agent"'
    )
    rec = parse_combined(line)
    assert rec is not None
    assert rec.ip == "1.2.3.4"
    assert rec.bytes is None
    assert rec.ua == 'weird "quoted" agent'


def test_common_log_format_without_ua():
    rec = parse_combined('1.2.3.4 - frank [15/Oct/2026:08:00:12 +0000] "GET /x HTTP/1.0" 200 12')
    assert rec is not None and rec.ua == "" and rec.path == "/x"


@pytest.mark.parametrize(
    "line",
    ["", "garbage", '1.2.3.4 - - [ts] "GET / HTTP/1.1" 200', '{"ip": "1.2.3.4"}'],
)
def test_combined_malformed(line):
    assert parse_combined(line) is None


def test_json_flat_keys():
    line = json.dumps(
        {
            "remote_addr": "1.2.3.4",
            "http_user_agent": "curl/8.4.0",
            "request_uri": "/api",
            "status": "404",
            "body_bytes_sent": 17,
            "time": "2026-10-15T08:00:00Z",
        }
    )
    rec = parse_json(line)
    assert rec is not None
    assert (rec.ip, rec.ua, rec.path, rec.status, rec.bytes) == (
        "1.2.3.4",
        "curl/8.4.0",
        "/api",
        404,
        17,
    )
    assert rec.ts == "2026-10-15T08:00:00Z"


def test_json_vercel_drain_nested_proxy(fixtures):
    first = (fixtures / "vercel.jsonl").read_text().splitlines()[0]
    rec = parse_json(first)
    assert rec is not None
    assert rec.ip == "20.171.206.10"
    assert "GPTBot" in rec.ua  # userAgent is a list in Vercel drains
    assert rec.path == "/blog/a"


def test_json_cloudflare_style_and_full_url():
    line = json.dumps(
        {
            "ClientIP": "1.2.3.4",
            "ClientRequestUserAgent": "Scrapy/2.11",
            "ClientRequestURI": "https://example.com/a/b?q=1",
            "EdgeResponseStatus": 200,
            "EdgeResponseBytes": 99,
        }
    )
    rec = parse_json(line)
    assert rec is not None
    assert rec.path == "/a/b?q=1" and rec.bytes == 99 and rec.ua == "Scrapy/2.11"


@pytest.mark.parametrize("line", ['{"id": "broken"', "[1, 2]", '{"msg": "no request here"}', "x"])
def test_json_malformed(line):
    assert parse_json(line) is None


def test_caddy(fixtures):
    lines = (fixtures / "caddy.jsonl").read_text().splitlines()
    assert parse_caddy(lines[0]) is None  # a non-request Caddy log line
    rec = parse_caddy(lines[1])
    assert rec is not None
    assert rec.ip == "66.249.66.1"
    assert "Googlebot" in rec.ua
    assert rec.bytes == 1200 and rec.status == 200 and rec.path == "/"


def test_detect_format(fixtures):
    assert detect_format((fixtures / "mixed.log").read_text().splitlines()) == "combined"
    assert detect_format((fixtures / "vercel.jsonl").read_text().splitlines()) == "json"
    assert detect_format((fixtures / "caddy.jsonl").read_text().splitlines()) == "caddy"
    assert detect_format([]) == "combined"


def test_iter_records_counts_malformed(fixtures):
    with open_text(str(fixtures / "mixed.log")) as fh:
        stats, records = iter_records(fh, "mixed.log")
        parsed = list(records)
    assert stats.format == "combined"
    assert stats.lines == 41
    assert stats.malformed == 2
    assert stats.parsed == len(parsed) == 39


def test_format_override_counts_everything_malformed(fixtures):
    with open_text(str(fixtures / "mixed.log")) as fh:
        stats, records = iter_records(fh, "mixed.log", "caddy")
        assert list(records) == []
    assert stats.malformed == stats.lines == 41


def test_gzip_transparent(tmp_path, fixtures):
    gz = tmp_path / "access.log.gz"
    gz.write_bytes(gzip.compress((fixtures / "mixed.log").read_bytes()))
    with open_text(str(gz)) as fh:
        stats, records = iter_records(fh, gz.name)
        assert len(list(records)) == 39
    # also detected by magic bytes when the extension lies
    renamed = tmp_path / "rotated.1"
    renamed.write_bytes(gz.read_bytes())
    with open_text(str(renamed)) as fh:
        assert len(list(iter_records(fh, "r")[1])) == 39
