"""Link previews for the public report: /r/{token} OpenGraph HTML + card.svg.

Covers: the OG/Twitter tag set built only from the public contract, HTML
escaping of the site label, no leak of anything the JSON contract forbids,
identical tag-less 404s for unknown/malformed/revoked tokens (+ suspended
site), cache headers (public 5 min live, no-store otherwise), the JS-only
redirect to the SPA marker route (never a meta refresh), the share URL stays
canonical, the SVG card (valid XML, escaped, contract values), the shared
in-process cache, and the no-demo 503.
"""

import re
import xml.etree.ElementTree as ET

from fencepost_control.models import Site
from fencepost_control.services import report as svc
from fencepost_control.services import report_render as render

from .test_report import FakeClickHouse, create_share, enable_ch
from .test_report import fake_ch as fake_ch  # noqa: F401  (fixture re-export)

SLACKBOT = {"User-Agent": "Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)"}


def _meta(html: str) -> dict[str, str]:
    out = {}
    for _attr, key, content in re.findall(
        r'<meta (property|name)="([^"]+)" content="([^"]*)"', html
    ):
        out[key] = content
    return out


async def _rename(app, site_id: str, domain: str) -> None:
    async with app.state.sessionmaker() as s:
        row = await s.get(Site, site_id)
        row.domains = [domain]
        await s.commit()


async def test_preview_has_og_tags_from_the_contract(client, site, fake_ch):
    out = await create_share(client, site["id"])
    resp = await client.get(f"/r/{out['token']}", headers=SLACKBOT)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    meta = _meta(resp.text)
    headline = "40.3% of traffic to example.com this week was automated"
    assert f"<title>{headline}</title>" in resp.text
    assert meta["og:title"] == headline and meta["twitter:title"] == headline
    assert meta["og:type"] == "article"
    assert meta["twitter:card"] == "summary_large_image"  # raster card exists
    assert meta["og:url"] == out["url"]  # the stable share URL, not ?view=1
    assert meta["og:image"] == f"{out['url']}/card.png"
    assert meta["og:image:type"] == "image/png"
    desc = meta["og:description"]
    assert desc == meta["description"] == meta["twitter:description"]
    assert "About 10,000 requests" in desc and "4.4% blocked" in desc
    assert "&lt;1% from impersonators" in desc
    assert "Top crawlers: GPTBot, Googlebot, ClaudeBot." in desc


async def test_preview_never_leaks_non_contract_fields(client, site, fake_ch):
    out = await create_share(client, site["id"])
    text = (await client.get(f"/r/{out['token']}")).text.lower()
    for needle in ["/blog", "secret-draft", "14618", "t13d1516h2", "203.0.113", "ip_prefix",
                   "verdict", "openai:gptbot", "spoofed", site["id"].lower(),
                   "10045", "6000", "4045", "440 "]:
        assert needle not in text, needle


async def test_preview_escapes_the_site_label(client, app, site, fake_ch):
    await _rename(app, site["id"], '"><script>alert(1)</script>.example')
    out = await create_share(client, site["id"])
    html = (await client.get(f"/r/{out['token']}")).text
    assert "<script>alert(1)" not in html
    assert "&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;.example" in html
    svg = (await client.get(f"/r/{out['token']}/card.svg")).text
    assert "<script>" not in svg
    ET.fromstring(svg)  # still well-formed XML


async def test_hidden_name_preview(client, site, fake_ch):
    out = await create_share(client, site["id"], showName=False)
    html = (await client.get(f"/r/{out['token']}")).text
    assert "a Fencepost site this week" in html
    assert "example.com" not in html and "Test Site" not in html


async def test_humans_are_sent_to_the_spa_by_script_not_meta_refresh(client, site, fake_ch):
    out = await create_share(client, site["id"])
    html = (await client.get(f"/r/{out['token']}")).text
    assert "location.replace(" in html and "view=1" in html
    assert "http-equiv" not in html.lower()  # unfurlers follow meta refreshes
    assert '<a href="?view=1">' in html  # noscript fallback


async def test_unknown_malformed_revoked_404_identically_without_og(client, site, fake_ch):
    out = await create_share(client, site["id"])
    await client.delete(f"/api/v1/sites/{site['id']}/report-share")
    bodies = set()
    for token in (out["token"], svc.new_share_token(), "short", "x" * 43 + "!"):
        resp = await client.get(f"/r/{token}", headers=SLACKBOT)
        assert resp.status_code == 404, token
        assert resp.headers["cache-control"] == "no-store"
        assert "og:" not in resp.text and "twitter:" not in resp.text
        bodies.add(resp.text)
        card = await client.get(f"/r/{token}/card.svg")
        assert card.status_code == 404 and card.headers["cache-control"] == "no-store"
    assert len(bodies) == 1
    assert "noindex" in bodies.pop()


async def test_suspended_site_preview_404s(client, app, site, fake_ch):
    out = await create_share(client, site["id"])
    async with app.state.sessionmaker() as s:
        (await s.get(Site, site["id"])).status = "suspended"
        await s.commit()
    assert (await client.get(f"/r/{out['token']}")).status_code == 404


async def test_preview_cache_headers_and_shared_cache(client, site, fake_ch):
    out = await create_share(client, site["id"])
    for path in ("", "/card.svg"):
        resp = await client.get(f"/r/{out['token']}{path}")
        assert resp.headers["cache-control"] == "public, max-age=300"
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert "set-cookie" not in resp.headers
    assert (await client.get(f"/public/report/{out['token']}")).status_code == 200
    assert len(fake_ch.requests) == 1  # HTML, card and JSON share one aggregate


async def test_head_request_for_crawlers(client, site, fake_ch):
    out = await create_share(client, site["id"])
    resp = await client.head(f"/r/{out['token']}")
    assert resp.status_code == 200


async def test_card_svg_is_valid_and_built_from_the_contract(client, site, fake_ch):
    out = await create_share(client, site["id"], range="30d")
    resp = await client.get(f"/r/{out['token']}/card.svg")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/svg+xml")
    assert "script-src" not in resp.headers["content-security-policy"]
    root = ET.fromstring(resp.text)
    assert root.attrib["width"] == "1200" and root.attrib["height"] == "630"
    text = " ".join(t.text or "" for t in root.iter("{http://www.w3.org/2000/svg}text"))
    assert "40.3%" in text and "example.com" in text and "this month" in text
    assert "4.4%" in text and "<1%" in text
    assert "GPTBot" in text
    assert "10045" not in resp.text and "/blog" not in resp.text


async def test_no_clickhouse_preview_is_503_without_numbers(client, app, site):
    out = await create_share(client, site["id"])
    resp = await client.get(f"/r/{out['token']}")
    assert resp.status_code == 503 and resp.headers["cache-control"] == "no-store"
    assert "og:title" not in resp.text and "%" not in resp.text
    enable_ch(app, FakeClickHouse(status=500))
    assert (await client.get(f"/r/{out['token']}/card.svg")).status_code == 503


def test_headline_and_description_helpers():
    report = {
        "site": "shop.example", "siteNameHidden": False, "range": "7d",
        "from": "2026-10-08", "to": "2026-10-15", "totalRequests": 0,
        "automated": {"pct": 0.0, "text": "0%"}, "families": [],
        "blocked": {"pct": 0.0, "text": "0%"}, "impersonators": {"pct": 0.0, "text": "0%"},
    }
    assert render.headline(report) == "0% of traffic to shop.example this week was automated"
    assert render.description(report) == (
        "Fencepost bot report, 8 Oct 2026 – 15 Oct 2026. No requests in this period."
    )


async def test_card_png_is_a_real_1200x630_png(client, site, fake_ch):
    # X, Facebook, LinkedIn, Slack and Discord ignore SVG og:images.
    import io

    from PIL import Image

    out = await create_share(client, site["id"])
    resp = await client.get(f"/r/{out['token']}/card.png")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.headers["cache-control"] == "public, max-age=300"
    assert resp.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert Image.open(io.BytesIO(resp.content)).size == (1200, 630)


async def test_card_png_404s_for_unknown_tokens(client):
    resp = await client.get("/r/not-a-real-token-at-all-000000000000000000/card.png")
    assert resp.status_code == 404


def test_png_text_avoids_glyphs_the_bundled_font_lacks():
    # The en dash in the date range rendered as an empty box on the card.
    from fencepost_control.services.report_render import _safe

    assert _safe("8 Oct 2026 – 15 Oct 2026") == "8 Oct 2026 - 15 Oct 2026"
    assert _safe("averylongsitename…") == "averylongsitename..."


async def test_preview_csp_allows_exactly_the_boot_script(client):
    from fencepost_control.services.report_render import PREVIEW_CSP

    assert "'sha256-fG8g49e+Hd9H0rgXlPW+uIRqpYVyu0btQTPwzh0kh/g='" in PREVIEW_CSP
    resp = await client.get("/r/not-a-real-token")
    assert resp.headers["content-security-policy"] == PREVIEW_CSP
