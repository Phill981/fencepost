"""Row parsing: tolerant of garbage, strict on the two anchor fields."""

from conftest import encode, make_row

from fencepost_scorer.consumer import parse_row


def test_valid_row_parses():
    row = make_row()
    parsed = parse_row(encode(row))
    assert parsed == row


def test_valid_row_parses_from_str():
    row = make_row()
    assert parse_row(encode(row).decode()) == row


def test_malformed_json_returns_none():
    assert parse_row(b'{"site_id": "sim", ') is None
    assert parse_row(b"not json at all") is None


def test_non_object_json_returns_none():
    assert parse_row(b"[1, 2, 3]") is None
    assert parse_row(b"42") is None
    assert parse_row(b'"a string"') is None


def test_missing_or_empty_required_fields_returns_none():
    row = make_row()
    del row["site_id"]
    assert parse_row(encode(row)) is None
    assert parse_row(encode(make_row(ts=""))) is None
    assert parse_row(encode(make_row(ts=123))) is None


def test_invalid_utf8_returns_none():
    assert parse_row(b"\xff\xfe{}") is None


def test_row_without_referer_fields_is_untouched():
    """Old producers (pre referer_host / sample_rate) must keep working."""
    row = make_row()
    row.pop("referer_host", None)
    row.pop("sample_rate", None)
    parsed = parse_row(encode(row))
    assert parsed == row
    assert "referer_host" not in parsed and "sample_rate" not in parsed  # CH DEFAULTs apply


def test_row_with_referer_fields_passes_through():
    row = make_row(referer_host="chatgpt.com", sample_rate=10)
    parsed = parse_row(encode(row))
    assert parsed["referer_host"] == "chatgpt.com"
    assert parsed["sample_rate"] == 10


def test_mistyped_referer_fields_are_repaired_not_dropped():
    parsed = parse_row(encode(make_row(referer_host=None, sample_rate="10")))
    assert parsed["referer_host"] == ""
    assert parsed["sample_rate"] == 1
    assert parse_row(encode(make_row(sample_rate=0)))["sample_rate"] == 1
    assert parse_row(encode(make_row(sample_rate=10**9)))["sample_rate"] == 1000
    assert parse_row(encode(make_row(sample_rate=True)))["sample_rate"] == 1
    assert parse_row(encode(make_row(sample_rate=10.0)))["sample_rate"] == 10


def test_charged_passes_through_and_stays_absent_when_not_sent():
    """decide maps the SDK `charged` flag to 0/1; the scorer forwards it verbatim.

    Rows without it (older producers, the simulator) stay without it, so the
    ClickHouse DEFAULT 0 from infra/clickhouse/005_charged.sql applies.
    """
    assert parse_row(encode(make_row(charged=1)))["charged"] == 1
    assert parse_row(encode(make_row(charged=0)))["charged"] == 0
    assert "charged" not in parse_row(encode(make_row()))
