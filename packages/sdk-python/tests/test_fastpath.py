from conftest import TABLES

from fencepost.fastpath import Tables, match_cidrs


def tables() -> Tables:
    return Tables(TABLES)


def test_family_token_match_case_insensitive():
    result = tables().classify("Mozilla/5.0 (compatible; gptbot/1.1)", "8.8.8.8")
    assert result.kind == "family"
    assert result.family_id == "openai:gptbot"
    assert result.purpose == "training"


def test_ip_verified_inside_published_range():
    result = tables().classify("GPTBot/1.1", "203.0.113.50")
    assert result.ip_verified is True


def test_ip_not_verified_outside_range():
    result = tables().classify("GPTBot/1.1", "198.51.100.1")
    assert result.ip_verified is False


def test_ipv6_cidr_match():
    result = tables().classify("GPTBot/1.1", "2001:db8::1234")
    assert result.ip_verified is True


def test_no_ranges_means_nothing_to_verify():
    result = tables().classify("Claude-User/1.0", "1.2.3.4")
    assert result.kind == "family"
    assert result.ip_verified is None


def test_search_engine_classification():
    result = tables().classify("Googlebot/2.1", "66.249.66.1")
    assert result.kind == "search_engine"
    assert result.family_id == "google:googlebot"
    assert result.ip_verified is True


def test_raw_tool_builtin_without_tables():
    result = Tables(None).classify("curl/8.4.0", "1.2.3.4")
    assert result.kind == "raw_tool"
    assert result.family_id == "raw:curl"
    assert result.is_raw_tool


def test_raw_tool_from_tables():
    result = tables().classify("fencepost-probe/0.1", "1.2.3.4")
    assert result.kind == "raw_tool"
    assert result.family_id == "raw:fencepost-probe"


def test_all_default_raw_tools_detected():
    for ua in (
        "Scrapy/2.11",
        "python-requests/2.32.0",
        "python-httpx/0.27.0",
        "Go-http-client/2.0",
        "Wget/1.21",
        "axios/1.7.2",
        "node-fetch/3.0",
    ):
        assert Tables(None).classify(ua, "1.2.3.4").kind == "raw_tool", ua


def test_unknown_ua_is_unclassified():
    result = tables().classify("Mozilla/5.0 (Macintosh)", "1.2.3.4")
    assert result.kind is None
    assert result.family_id is None


def test_empty_ua_is_unclassified():
    assert tables().classify("", "1.2.3.4").kind is None


def test_match_cidrs_v4_and_v6():
    assert match_cidrs("203.0.113.9", ["203.0.113.0/24"])
    assert match_cidrs("2001:db8:0:1::5", ["2001:db8::/32"])
    assert not match_cidrs("203.0.114.9", ["203.0.113.0/24"])


def test_match_cidrs_tolerates_garbage():
    assert not match_cidrs("not-an-ip", ["203.0.113.0/24"])
    assert not match_cidrs("203.0.113.9", ["bad-cidr"])
