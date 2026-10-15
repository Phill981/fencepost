from __future__ import annotations

import ipaddress

from fencepost_cli.classify import (
    AI,
    AUTOMATION,
    HUMAN,
    IMPERSONATOR,
    SEARCH,
    UNVERIFIABLE,
    VERIFIED,
    load_table,
)

GPTBOT_UA = "Mozilla/5.0 (compatible; GPTBot/1.2; +https://openai.com/gptbot)"
GOOGLEBOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
CHROME_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
)


def _entry(section: str, entry_id: str) -> dict:
    return next(e for e in load_table()[section] if e["id"] == entry_id)


def _first_host(cidr: str) -> str:
    net = ipaddress.ip_network(cidr, strict=False)
    return str(next(net.hosts()) if net.num_addresses > 1 else net.network_address)


def test_gptbot_from_real_openai_cidr_is_verified(classifier):
    cidr = _entry("families", "openai:gptbot")["ip_ranges"][0]
    result = classifier.classify(GPTBOT_UA, _first_host(cidr))
    assert result.id == "openai:gptbot"
    assert result.category == AI
    assert result.purpose == "training"
    assert result.operator == "OpenAI"
    assert result.status == VERIFIED


def test_gptbot_from_outside_ip_is_impersonator(classifier):
    result = classifier.classify(GPTBOT_UA, "203.0.113.7")
    assert result.id == "openai:gptbot"
    assert result.status == IMPERSONATOR


def test_googlebot_verified_and_impersonator(classifier):
    cidr = _entry("search_engines", "google:googlebot")["ip_ranges"][0]
    ok = classifier.classify(GOOGLEBOT_UA, _first_host(cidr))
    assert (ok.id, ok.category, ok.status) == ("google:googlebot", SEARCH, VERIFIED)
    assert classifier.classify(GOOGLEBOT_UA, "66.249.66.1").status == VERIFIED
    fake = classifier.classify(GOOGLEBOT_UA, "198.51.100.23")
    assert (fake.id, fake.status) == ("google:googlebot", IMPERSONATOR)


def test_googlebot_ipv6_range(classifier):
    v6 = next(c for c in _entry("search_engines", "google:googlebot")["ip_ranges"] if ":" in c)
    assert classifier.classify(GOOGLEBOT_UA, _first_host(v6)).status == VERIFIED


def test_family_without_ranges_is_unverifiable(classifier):
    assert _entry("families", "anthropic:claudebot")["ip_ranges"] == []
    result = classifier.classify("Mozilla/5.0 (compatible; ClaudeBot/1.0)", "203.0.113.7")
    assert (result.id, result.category, result.status) == (
        "anthropic:claudebot",
        AI,
        UNVERIFIABLE,
    )


def test_unparseable_ip_is_unverifiable_not_impersonator(classifier):
    assert classifier.classify(GPTBOT_UA, "not-an-ip").status == UNVERIFIABLE


def test_raw_tools_are_unverified_automation(classifier):
    for ua, tool in (
        ("curl/8.4.0", "raw:curl"),
        ("python-requests/2.32.3", "raw:python-requests"),
        ("Go-http-client/1.1", "raw:go-http-client"),
        ("Scrapy/2.11.0 (+https://scrapy.org)", "raw:scrapy"),
    ):
        result = classifier.classify(ua, "192.0.2.1")
        assert (result.id, result.category, result.status) == (tool, AUTOMATION, None)


def test_human_browser_and_empty_ua(classifier):
    for ua in (CHROME_UA, ""):
        result = classifier.classify(ua, "81.2.69.160")
        assert result.category == HUMAN and not result.automated


def test_longest_token_wins(classifier):
    ua = "Mozilla/5.0 (compatible; Applebot-Extended/0.1)"
    assert classifier.classify(ua, "1.1.1.1").id == "apple:applebot-extended"
    ua = "Mozilla/5.0 (compatible; Perplexity-User/1.0)"
    assert classifier.classify(ua, "1.1.1.1").id == "perplexity:perplexity-user"


def test_case_insensitive_and_named_crawler_beats_raw_tool(classifier):
    # A crawler that happens to be built on curl/requests is still the crawler.
    ua = "gptbot/1.0 python-requests/2.31"
    assert classifier.classify(ua, "203.0.113.7").id == "openai:gptbot"
