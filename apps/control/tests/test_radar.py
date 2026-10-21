"""Scraper Radar: input fencing (SSRF), robots.txt evaluation, the public endpoint."""

import httpx
import pytest

from fencepost_control.services import radar
from fencepost_control.services.radar import (
    RadarError,
    evaluate_rules,
    evaluate_token,
    is_public_address,
    normalize_domain,
    parse_robots,
)

# ------------------------------------------------------------- input fencing


@pytest.mark.parametrize(
    ("raw", "host"),
    [
        ("example.com", "example.com"),
        ("  Example.COM.  ", "example.com"),
        ("https://www.example.com/path?q=1", "www.example.com"),
        ("example.com/robots.txt", "example.com"),
        ("example.com:443", "example.com"),
        ("user@example.com", "example.com"),
        ("münchen.de", "xn--mnchen-3ya.de"),
    ],
)
def test_normalize_domain_accepts_hostnames(raw, host):
    assert normalize_domain(raw) == host


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "localhost",
        "intranet",
        "127.0.0.1",
        "10.0.0.1",
        "[::1]",
        "::1",
        "http://169.254.169.254/latest/meta-data",
        "example.com:8080:1",
        "-bad.example.com",
        "exa mple.com",
        "ftp://x",
        "a" * 300 + ".com",
    ],
)
def test_normalize_domain_rejects_non_domains(raw):
    with pytest.raises(RadarError) as exc:
        normalize_domain(raw)
    assert exc.value.code == "invalid"


@pytest.mark.parametrize("addr", ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946", "8.8.8.8"])
def test_public_addresses(addr):
    assert is_public_address(addr)


@pytest.mark.parametrize(
    "addr",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "not-an-ip",
    ],
)
def test_non_public_addresses(addr):
    assert not is_public_address(addr)


# ------------------------------------------------------------- robots.txt


ROBOTS = """
# comment
User-agent: GPTBot
Disallow: /

User-agent: ClaudeBot
User-agent: Claude-User
Disallow: /private/
Allow: /public/

User-agent: PerplexityBot
Disallow:

User-agent: Bytespider
Disallow: /
Allow: /

User-agent: *
Disallow: /admin/
Sitemap: https://example.com/sitemap.xml
"""


def test_parse_robots_groups_user_agents_and_rules():
    groups = parse_robots(ROBOTS)
    assert [g.agents for g in groups] == [
        ["gptbot"],
        ["claudebot", "claude-user"],
        ["perplexitybot"],
        ["bytespider"],
        ["*"],
    ]
    assert groups[1].disallow == ["/private/"]
    assert groups[1].allow == ["/public/"]
    assert groups[2].disallow == [""]


def test_evaluate_rules():
    assert evaluate_rules([], []) == "allowed"
    assert evaluate_rules([], [""]) == "allowed"
    assert evaluate_rules([], ["/"]) == "blocked"
    assert evaluate_rules([], ["/*"]) == "blocked"
    assert evaluate_rules(["/"], ["/"]) == "allowed"
    assert evaluate_rules([], ["/private/"]) == "partial"


def test_evaluate_token_specific_group_beats_wildcard():
    groups = parse_robots(ROBOTS)
    assert evaluate_token(groups, ["GPTBot"]) == ("blocked", True)
    assert evaluate_token(groups, ["ClaudeBot"]) == ("partial", True)
    assert evaluate_token(groups, ["Claude-User"]) == ("partial", True)
    assert evaluate_token(groups, ["PerplexityBot"]) == ("allowed", True)
    assert evaluate_token(groups, ["Bytespider"]) == ("allowed", True)
    # Not mentioned: the * group applies (Disallow: /admin/ → partial).
    assert evaluate_token(groups, ["CCBot"]) == ("partial", False)


def test_evaluate_token_without_any_group_is_allowed():
    assert evaluate_token([], ["GPTBot"]) == ("allowed", False)


def test_parse_robots_ignores_rules_before_a_user_agent_and_versions():
    groups = parse_robots("Disallow: /\nUser-agent: GPTBot/1.0\nDisallow: /x\n")
    assert len(groups) == 1
    assert groups[0].agents == ["gptbot"]
    assert groups[0].disallow == ["/x"]


# ------------------------------------------------------------- the endpoint

PUBLIC_IP = "93.184.216.34"

SITES: dict[str, dict[str, httpx.Response | Exception]] = {
    "example.com": {
        "/robots.txt": httpx.Response(200, text=ROBOTS, headers={"content-type": "text/plain"}),
        "/llms.txt": httpx.Response(200, text="# Example\n\n> A site.\n"),
    },
    "norobots.example.com": {
        "/robots.txt": httpx.Response(404),
        "/llms.txt": httpx.Response(404),
    },
    "html.example.com": {
        "/robots.txt": httpx.Response(200, text="<!doctype html><html></html>"),
        "/llms.txt": httpx.Response(
            200, text="<html>spa</html>", headers={"content-type": "text/html"}
        ),
    },
    "big.example.com": {
        "/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /\n" + "#" * 300_000),
        "/llms.txt": httpx.Response(404),
    },
    "slow.example.com": {
        "/robots.txt": httpx.ConnectTimeout("slow"),
        "/llms.txt": httpx.ConnectTimeout("slow"),
    },
    "redirect.example.com": {
        "/robots.txt": httpx.Response(302, headers={"location": "http://10.0.0.5/robots.txt"}),
        "/llms.txt": httpx.Response(301, headers={"location": "https://example.com/llms.txt"}),
    },
}

ADDRESSES = {
    "example.com": [PUBLIC_IP],
    "norobots.example.com": [PUBLIC_IP],
    "html.example.com": [PUBLIC_IP],
    "big.example.com": [PUBLIC_IP],
    "slow.example.com": [PUBLIC_IP],
    "redirect.example.com": [PUBLIC_IP],
    "intranet.example.com": [PUBLIC_IP, "10.0.0.1"],
    "mapped.example.com": ["::ffff:127.0.0.1"],
    "nowhere.example.com": [],
}


class Recorder:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        # The connection is pinned to the resolved address; the site is named by Host.
        assert request.url.host == PUBLIC_IP, request.url
        assert request.extensions.get("sni_hostname") == request.headers["host"]
        site = SITES[request.headers["host"]]
        answer = site[request.url.path]
        if isinstance(answer, Exception):
            raise answer
        return answer


async def fake_resolver(host: str) -> list[str]:
    return ADDRESSES.get(host, [])


@pytest.fixture
async def radar_app(app):
    recorder = Recorder()
    app.state.radar_http = httpx.AsyncClient(transport=httpx.MockTransport(recorder))
    app.state.radar_resolver = fake_resolver
    app.state.recorder = recorder
    yield app
    await app.state.radar_http.aclose()


@pytest.fixture
async def radar_client(radar_app):
    transport = httpx.ASGITransport(app=radar_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def by_slug(body: dict, slug: str) -> dict:
    return next(f for f in body["families"] if f["slug"] == slug)


async def test_radar_evaluates_the_catalog_against_robots_txt(radar_client):
    res = await radar_client.get("/public/radar", params={"domain": "https://Example.com/"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["domain"] == "example.com"
    assert body["cached"] is False
    assert body["catalog_version"].startswith("v")
    assert body["robots"]["status"] == "ok"
    assert body["robots"]["groups"] == 5
    assert body["llms"]["status"] == "ok"
    assert by_slug(body, "gptbot")["status"] == "blocked"
    assert by_slug(body, "gptbot")["mentioned"] is True
    assert by_slug(body, "claudebot")["status"] == "partial"
    assert by_slug(body, "perplexitybot")["status"] == "allowed"
    assert by_slug(body, "ccbot") == {
        **by_slug(body, "ccbot"),
        "status": "partial",
        "mentioned": False,
        "purpose": "training",
        "operator": "Common Crawl",
    }
    summary = body["summary"]
    assert summary["blocked"] == 1
    assert summary["partial"] == 2
    assert summary["allowed"] == 2
    assert summary["not_mentioned"] == len(body["families"]) - 5
    assert summary["wildcard"] == "partial"
    engines = {e["slug"]: e["status"] for e in body["search_engines"]}
    assert engines["googlebot"] == "partial"
    assert summary["search_blocked"] == 0


async def test_radar_caches_per_domain(radar_client, radar_app):
    first = await radar_client.get("/public/radar", params={"domain": "example.com"})
    assert first.status_code == 200
    fetched = len(radar_app.state.recorder.requests)
    second = await radar_client.get("/public/radar", params={"domain": "EXAMPLE.com"})
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert len(radar_app.state.recorder.requests) == fetched
    assert second.json()["families"] == first.json()["families"]


async def test_radar_without_robots_txt_allows_everything_unmentioned(radar_client):
    res = await radar_client.get("/public/radar", params={"domain": "norobots.example.com"})
    body = res.json()
    assert body["robots"]["status"] == "missing"
    assert body["llms"]["status"] == "missing"
    assert all(f["status"] == "allowed" and not f["mentioned"] for f in body["families"])
    assert body["summary"]["not_mentioned"] == len(body["families"])


async def test_radar_reports_html_too_large_and_unreachable(radar_client):
    html = (await radar_client.get("/public/radar", params={"domain": "html.example.com"})).json()
    assert html["robots"]["status"] == "not_text"
    assert html["llms"]["status"] == "not_text"
    big = (await radar_client.get("/public/radar", params={"domain": "big.example.com"})).json()
    assert big["robots"]["status"] == "too_large"
    assert all(f["status"] == "allowed" for f in big["families"])  # nothing evaluated
    slow = (await radar_client.get("/public/radar", params={"domain": "slow.example.com"})).json()
    assert slow["robots"]["status"] == "unreachable"
    assert slow["llms"]["status"] == "unreachable"


async def test_radar_never_follows_a_redirect_to_a_private_address(radar_client, radar_app):
    res = await radar_client.get("/public/radar", params={"domain": "redirect.example.com"})
    body = res.json()
    assert body["robots"]["status"] == "error"
    # The public redirect target is followed and re-checked.
    assert body["llms"]["status"] == "ok"
    hosts = [r.headers["host"] for r in radar_app.state.recorder.requests]
    assert "10.0.0.5" not in hosts
    assert all(r.url.host == PUBLIC_IP for r in radar_app.state.recorder.requests)


@pytest.mark.parametrize(
    ("domain", "status", "code"),
    [
        ("intranet.example.com", 400, "not_public"),
        ("mapped.example.com", 400, "not_public"),
        ("nowhere.example.com", 422, "unresolvable"),
        ("localhost", 400, "invalid"),
        ("127.0.0.1", 400, "invalid"),
        ("http://[::1]/", 400, "invalid"),
    ],
)
async def test_radar_refuses_non_public_targets(radar_client, radar_app, domain, status, code):
    res = await radar_client.get("/public/radar", params={"domain": domain})
    assert res.status_code == status, res.text
    assert res.json()["detail"]["code"] == code
    assert radar_app.state.recorder.requests == []


async def test_radar_is_rate_limited_per_ip(radar_client, radar_app):
    radar_app.state.settings.rate_limit_radar_per_ip = 2
    for i in range(2):
        res = await radar_client.get("/public/radar", params={"domain": f"s{i}.example.com"})
        # Unknown hosts do not resolve: still one scan attempt each.
        assert res.status_code == 422
    res = await radar_client.get("/public/radar", params={"domain": "s9.example.com"})
    assert res.status_code == 429
    assert res.headers["retry-after"]
    # Cached answers never count.
    radar_app.state.settings.rate_limit_radar_per_ip = 100
    assert (
        await radar_client.get("/public/radar", params={"domain": "example.com"})
    ).status_code == 200
    radar_app.state.settings.rate_limit_radar_per_ip = 0  # 0 = unlimited, as elsewhere
    assert (await radar_client.get("/public/radar", params={"domain": "example.com"})).json()[
        "cached"
    ]


async def test_radar_needs_no_session_and_sets_cors(radar_client):
    res = await radar_client.get(
        "/public/radar",
        params={"domain": "example.com"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"


async def test_scan_deadline_marks_both_files_unreachable(monkeypatch):
    async def hang(*_args, **_kwargs):
        import asyncio

        await asyncio.sleep(60)

    monkeypatch.setattr(radar, "fetch_text", hang)
    monkeypatch.setattr(radar, "DEADLINE_S", 0.05)
    result = await radar.scan("example.com", {"version": "v1", "families": []}, None, fake_resolver)
    assert result.robots["status"] == "unreachable"
    assert result.llms["status"] == "unreachable"


# ------------------------------------------------------------ agency form


async def test_agency_inquiry_is_delivered_through_the_emailer(client, app):
    res = await client.post(
        "/public/agency-inquiry",
        json={
            "email": "lead@agency.example",
            "company": "Agency GmbH",
            "sites": 12,
            "message": "Hi",
        },
    )
    assert res.status_code == 202, res.text
    sent = app.state.emailer.sent[-1]
    assert sent["to"] == app.state.settings.company_email
    assert "lead@agency.example" in sent["subject"]
    assert "Agency GmbH" in sent["body"] and "12" in sent["body"] and "Hi" in sent["body"]
    assert "&lt;b&gt;" in (await _inquiry_html(client, app, "<b>x</b>")), (
        "user input is escaped in the HTML part"
    )


async def _inquiry_html(client, app, message: str) -> str:
    res = await client.post(
        "/public/agency-inquiry", json={"email": "x@agency.example", "message": message}
    )
    assert res.status_code == 202
    return app.state.emailer.sent[-1]["html"]


async def test_agency_inquiry_honeypot_and_validation(client, app):
    before = len(app.state.emailer.sent)
    res = await client.post(
        "/public/agency-inquiry", json={"email": "bot@spam.example", "website": "http://spam"}
    )
    assert res.status_code == 202
    assert len(app.state.emailer.sent) == before
    assert (await client.post("/public/agency-inquiry", json={"email": "nope"})).status_code == 422
    assert (
        await client.post("/public/agency-inquiry", json={"email": "a@b.co", "sites": -1})
    ).status_code == 422


async def test_agency_inquiry_is_rate_limited(client, app):
    app.state.settings.rate_limit_inquiry_per_ip = 1
    assert (
        await client.post("/public/agency-inquiry", json={"email": "a@b.co"})
    ).status_code == 202
    res = await client.post("/public/agency-inquiry", json={"email": "a@b.co"})
    assert res.status_code == 429


async def test_agency_inquiry_refuses_untrusted_origins(client):
    res = await client.post(
        "/public/agency-inquiry",
        json={"email": "a@b.co"},
        headers={"Origin": "https://evil.example"},
    )
    assert res.status_code == 403
    ok = await client.post(
        "/public/agency-inquiry",
        json={"email": "a@b.co"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert ok.status_code == 202


def test_radar_client_ignores_proxy_environment(app):
    from types import SimpleNamespace

    from fencepost_control.api.public import _radar_http

    app.state.radar_http = None
    client = _radar_http(SimpleNamespace(app=app))
    assert client.trust_env is False
