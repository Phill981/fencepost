from fencepost.extract import extract


def _scope(headers: list[tuple[bytes, bytes]], client=("10.0.0.1", 1234)) -> dict:
    return {
        "type": "http",
        "method": "POST",
        "path": "/blog/x",
        "headers": headers,
        "client": client,
    }


def test_leftmost_xff_wins():
    scope = _scope([(b"x-forwarded-for", b"198.51.100.7, 10.0.0.2 , 10.0.0.3")])
    assert extract(scope).ip == "198.51.100.7"


def test_client_fallback_without_xff():
    assert extract(_scope([])).ip == "10.0.0.1"


def test_missing_client_gives_empty_ip():
    assert extract(_scope([], client=None)).ip == ""


def test_selected_headers_filtered_and_ordered():
    scope = _scope(
        [
            (b"accept", b"text/html"),
            (b"cookie", b"secret=1"),
            (b"sec-fetch-mode", b"navigate"),
            (b"accept-language", b"en-US"),
            (b"sec-fetch-dest", b"document"),
            (b"authorization", b"Bearer nope"),
            (b"referer", b"https://example.com/"),
        ]
    )
    extracted = extract(scope)
    assert extracted.headers == [
        ["accept", "text/html"],
        ["sec-fetch-mode", "navigate"],
        ["accept-language", "en-US"],
        ["sec-fetch-dest", "document"],
        ["referer", "https://example.com/"],
    ]


def test_ua_path_method():
    scope = _scope([(b"user-agent", b"GPTBot/1.0")])
    extracted = extract(scope)
    assert extracted.ua == "GPTBot/1.0"
    assert extracted.path == "/blog/x"
    assert extracted.method == "POST"


def test_missing_ua_is_empty_string():
    assert extract(_scope([])).ua == ""
