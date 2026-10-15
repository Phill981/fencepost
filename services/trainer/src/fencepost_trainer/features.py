"""Feature schema v1, mirrored from services/decide/internal/model/features.go.

Go is the source of truth. tests/test_schema.py compares this list with
`go run ./cmd/model-check -schema` (when go is installed) and with the
pinned FNV-64a schema hash, so the two copies cannot drift silently.
"""

from __future__ import annotations

FEATURE_VERSION = 1

FEATURE_NAMES: tuple[str, ...] = (
    "rule_score",
    "id_none",
    "id_search_verified",
    "id_search_unverified",
    "id_family_verified",
    "id_family_unverified",
    "id_spoofed",
    "verified",
    "wba_status",
    "layer2_ran",
    "ua_raw_tool",
    "ip_datacenter",
    "hdr_no_accept",
    "hdr_no_accept_language",
    "hdr_no_referer",
    "hdr_count",
    "rate_pm",
    "rate_bucket",
    "late_ran",
    "bh_honeypot",
    "bh_honeypot_offender",
    "bh_no_assets",
    "bh_metronomic",
    "ja4_present",
    "ja4_ua_rotation",
    "ja4_raw_tool_shape",
    "rep_ip_band",
    "rep_ja4_band",
    "challenge_enabled",
    "challenge_token_present",
    "challenge_passed",
)

NUM_FEATURES = len(FEATURE_NAMES)
INDEX: dict[str, int] = {n: i for i, n in enumerate(FEATURE_NAMES)}

#: Pinned in Go too (internal/model/features_test.go).
SCHEMA_HASH = 0xE5A6FD50785BCF13


def schema_hash(version: int = FEATURE_VERSION, names: tuple[str, ...] = FEATURE_NAMES) -> int:
    """FNV-64a over (version byte, name, NUL, name, NUL, ...), same as Go's SchemaHash."""
    h = 0xCBF29CE484222325
    data = bytes([version]) + b"".join(n.encode() + b"\x00" for n in names)
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h
