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
