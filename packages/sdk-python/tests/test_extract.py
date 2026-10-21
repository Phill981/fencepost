from fencepost.extract import extract


def _scope(headers: list[tuple[bytes, bytes]], client=("10.0.0.1", 1234)) -> dict:
    return {
        "type": "http",
        "method": "POST",
        "path": "/blog/x",
        "headers": headers,
        "client": client,
    }


def test_xff_is_ignored_without_trusted_proxies():
    scope = _scope([(b"x-forwarded-for", b"198.51.100.7, 10.0.0.2 , 10.0.0.3")])
    assert extract(scope).ip == "10.0.0.1"
    assert extract(_scope(scope["headers"], client=None)).ip == ""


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


# --------------------------------------------------------------------------
# Web Bot Auth forwarding
# --------------------------------------------------------------------------

SIGNED_HEADERS = [
    (b"host", b"example.com"),
    (b"user-agent", b"Mozilla/5.0 ChatGPT-User/1.0"),
    (b"signature-agent", b'"https://chatgpt.com"'),
    (b"signature-input", b'sig1=("@authority" "signature-agent");created=1;keyid="k"'),
    (b"signature", b"sig1=:AAAA:"),
]


def _signed_scope(headers, query=b""):
    return {
        "type": "http",
        "method": "GET",
        "path": "/search",
        "query_string": query,
        "headers": headers,
        "client": ("203.0.113.9", 1234),
    }


def test_signature_headers_are_forwarded_verbatim():
    from fencepost.extract import extract

    got = extract(_signed_scope(SIGNED_HEADERS))
    names = [name for name, _ in got.headers]
    assert names == ["signature-agent", "signature-input", "signature"]
    assert dict(got.headers)["signature"] == "sig1=:AAAA:"


def test_host_and_query_sent_only_for_signed_requests():
    from fencepost.extract import extract

    signed = extract(_signed_scope(SIGNED_HEADERS, b"q=x"))
    assert signed.authority == "example.com"
    assert signed.query == "q=x"
    assert signed.path == "/search"  # the routing path never carries the query

    plain = extract(_signed_scope([(b"host", b"example.com")], b"q=x"))
    # Ordinary traffic keeps the data-minimised shape.
    assert plain.authority is None
    assert plain.query is None


def test_forwarded_host_fallback():
    from fencepost.extract import extract

    headers = [h for h in SIGNED_HEADERS if h[0] != b"host"] + [
        (b"x-forwarded-host", b"public.example")
    ]
    assert extract(_signed_scope(headers)).authority == "public.example"


async def test_signed_request_sends_full_path_and_authority(api):
    from conftest import call, middleware

    async with middleware(api, mode="enforce") as app:
        await call(
            app,
            "/search",
            headers=[(k.decode(), v.decode()) for k, v in SIGNED_HEADERS if k != b"user-agent"],
        )
    body = api.decide_bodies[-1]
    assert body["authority"] == "example.com"
    assert body["path"] == "/search"  # no query in this call
