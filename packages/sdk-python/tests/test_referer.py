"""Data-minimised referer: only a cross-site Referer HOST ever reaches events."""

from fencepost.extract import extract, referer_host


def test_full_url_reduces_to_lowercased_host():
    assert referer_host("https://ChatGPT.com/c/abc-123?q=secret#frag") == "chatgpt.com"


def test_www_port_and_userinfo_are_stripped():
    assert referer_host("https://www.Perplexity.ai:8443/search/x") == "perplexity.ai"
    assert referer_host("http://user:pw@news.ycombinator.com/item?id=1") == "news.ycombinator.com"


def test_never_keeps_path_or_query():
    host = referer_host("https://claude.ai/chat/1234?token=abc&email=a@b.c")
    assert host == "claude.ai"
    assert "/" not in host and "?" not in host and "token" not in host


def test_same_site_is_empty():
    assert referer_host("https://example.com/blog", "example.com") == ""
    assert referer_host("https://www.example.com/blog", "example.com:443") == ""
    assert referer_host("https://example.com/", "WWW.Example.com") == ""
    assert referer_host("https://example.com/", "example.com, proxy.internal") == ""


def test_absent_malformed_or_non_http_is_empty():
    for bad in (None, "", "not a url", "/relative/path", "android-app://com.google.android.gm/",
                "javascript:alert(1)", "https://" + "a" * 5000 + ".com/", "https:///nohost",
                "http://bad host.com/"):
        assert referer_host(bad) == "", bad


def test_cross_site_kept_when_request_host_differs():
    assert referer_host("https://gemini.google.com/app/1", "example.com") == "gemini.google.com"


def _scope(headers):
    return {"type": "http", "method": "GET", "path": "/a", "headers": headers,
            "client": ("10.0.0.1", 1)}


def test_extract_compares_against_host_header():
    same = extract(_scope([(b"host", b"shop.test"), (b"referer", b"https://shop.test/cart?id=9")]))
    assert same.referer_host == ""
    cross = extract(_scope([(b"host", b"shop.test"),
                            (b"referer", b"https://www.chatgpt.com/c/42?x=1")]))
    assert cross.referer_host == "chatgpt.com"
    assert extract(_scope([(b"host", b"shop.test")])).referer_host == ""
