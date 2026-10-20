"""White-label branding + the agency client report.

Covers: branding validation (https-only logo, hex normalisation, WCAG contrast
floor on white + dark advisory, footer/display-name length and single line),
agency-plan gating of white-label (branding, report, badge removal) (on save and again at render after a
downgrade), admin-only management, the client report's org scoping (another
org's site → 404, mixed orgs → 400, the report never names another org's
site), its content (exact weighted totals, top routes, same shares as the
public report, branding applied and escaped, CSP/no-store headers, print
stylesheet), two ClickHouse queries for N sites, the no-demo 503, and a
drift-free migration that defaults the badge on.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from fencepost_control.models import Org
from fencepost_control.services import whitelabel as svc

from .conftest import login
from .test_report import CH_URL, report_rows


class SiteFakeClickHouse:
    """Answers the grouped rows query and the routes query for given sites."""

    def __init__(self, site_ids: list[str]):
        self.site_ids = site_ids
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        sql = request.content.decode()
        data = []
        for i, sid in enumerate(self.site_ids):
            if "route" in sql:
                data += [
                    {"site_id": sid, "route": "/blog/*", "family": "openai:gptbot",
                     "verified": 1, "low_score": 0, "c": 1500 + i},
                    {"site_id": sid, "route": "/blog/*", "family": "", "verified": 0,
                     "low_score": 1, "c": 500},
                    {"site_id": sid, "route": "/pricing", "family": "raw:scrapy",
                     "verified": 0, "low_score": 0, "c": 80},
                ]
            else:
                data += [{**r, "site_id": sid} for r in report_rows()]
        return httpx.Response(200, json={"data": data})


def enable(app, site_ids: list[str]) -> SiteFakeClickHouse:
    fake = SiteFakeClickHouse(site_ids)
    app.state.settings.clickhouse_url = CH_URL
    app.state.clickhouse_client = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    return fake


async def set_plan(app, org_id: str, plan: str) -> None:
    async with app.state.sessionmaker() as s:
        (await s.get(Org, org_id)).plan = plan
        await s.commit()


async def put(client, site_id: str, **body) -> httpx.Response:
    return await client.put(f"/api/v1/whitelabel?site={site_id}", json=body)


# --------------------------------------------------------------------------
# Validation (pure)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://cdn.example/logo.png", "javascript:alert(1)", "data:image/png;base64,AAAA",
    "https://", "https://user:pw@cdn.example/x.png", 'https://cdn.example/"onerror=x',
    "https://cdn.example/a b.png", "//cdn.example/x.png", "https://x/" + "a" * 600,
])
def test_logo_must_be_a_plain_https_url(url):
    with pytest.raises(svc.BrandingError) as exc:
        svc.validate_branding({"logoUrl": url}, "free")
    assert "logoUrl" in exc.value.errors


def test_valid_branding_is_normalised():
    b = svc.validate_branding({
        "displayName": "  Acme Digital ", "logoUrl": "https://cdn.acme.example/logo.svg",
        "accentColor": "#1D4ED8", "footerText": "Prepared by Acme", "hideBadge": False,
    }, "free")
    assert b == svc.Branding("Acme Digital", "https://cdn.acme.example/logo.svg",
                             "#1d4ed8", "Prepared by Acme", False)
    assert svc.validate_branding({"accentColor": "#06c"}, "free").accent_color == "#0066cc"
    assert svc.validate_branding({"logoUrl": "", "footerText": None}, "free") == svc.Branding()


def test_accent_hex_and_contrast_rules():
    for bad in ("blue", "#12345", "#ggg", "1d4ed8", "#1d4ed8ff"):
        with pytest.raises(svc.BrandingError) as exc:
            svc.validate_branding({"accentColor": bad}, "free")
        assert "hex" in exc.value.errors["accentColor"]
    for light in ("#ffff00", "#ffffff", "#a3e635", "#fbbf24"):
        with pytest.raises(svc.BrandingError) as exc:
            svc.validate_branding({"accentColor": light}, "free")
        assert "white" in exc.value.errors["accentColor"]
    assert svc.contrast_ratio("#000000", "#ffffff") == 21.0
    assert svc.contrast_ratio("#ffffff", "#ffffff") == 1.0
    info = svc.contrast_info("#1e3a8a")  # dark navy: fine on white, poor on dark
    assert info["onWhite"] >= 3 and info["onDark"] < 3 and info["warnings"]
    assert svc.contrast_info("#2563eb")["warnings"] == []


def test_footer_and_display_name_limits():
    svc.validate_branding({"footerText": "x" * 140}, "free")
    with pytest.raises(svc.BrandingError) as exc:
        svc.validate_branding({"footerText": "x" * 141, "displayName": "a\nb"}, "free")
    assert set(exc.value.errors) == {"footerText", "displayName"}
    with pytest.raises(svc.BrandingError):
        svc.validate_branding({"displayName": "n" * 81}, "free")


def test_badge_removal_is_agency_only():
    for plan in ("free", "starter", "growth"):
        with pytest.raises(svc.PlanRequired):
            svc.validate_branding({"hideBadge": True}, plan)
    assert svc.validate_branding({"hideBadge": True}, "agency").hide_badge is True


# --------------------------------------------------------------------------
# API: GET/PUT /whitelabel
# --------------------------------------------------------------------------

async def test_get_put_roundtrip_and_errors(client, app, site, session_user):
    resp = await client.get(f"/api/v1/whitelabel?site={site['id']}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["displayName"] is None and body["effective"]["showBadge"] is True
    assert body["canHideBadge"] is False and body["limits"]["footerText"] == 140
    # White-label is an Agency feature: below it every save is the plan gate.
    gated = await put(client, site["id"], displayName="Acme")
    assert gated.status_code == 402
    assert gated.json()["detail"]["error"] == "plan_required"
    assert gated.json()["detail"]["required_plan"] == "agency"
    await set_plan(app, session_user["org_id"], "agency")
    resp = await put(client, site["id"], displayName="Acme", accentColor="#1D4ED8",
                     logoUrl="https://cdn.acme.example/l.png", footerText="Hi")
    assert resp.status_code == 200, resp.text
    assert resp.json()["accentColor"] == "#1d4ed8"
    assert (await client.get(f"/api/v1/whitelabel?site={site['id']}")).json()["displayName"] \
        == "Acme"
    bad = await put(client, site["id"], logoUrl="http://x.example/l.png", accentColor="#ff0")
    assert bad.status_code == 422
    assert set(bad.json()["errors"]) == {"logoUrl", "accentColor"}
    await set_plan(app, session_user["org_id"], "growth")
    gated = await put(client, site["id"], hideBadge=True)
    assert gated.status_code == 402 and gated.json()["detail"]["feature"] == "white_label"
    await set_plan(app, session_user["org_id"], "agency")
    ok = await put(client, site["id"], hideBadge=True)
    assert ok.status_code == 200 and ok.json()["effective"]["showBadge"] is False


async def test_members_cannot_manage_branding(client, app, site, session_user):
    await client.post(f"/api/v1/orgs/{session_user['org_id']}/members",
                      json={"email": "member@example.com", "role": "member"})
    await login(client, app, "member@example.com")
    assert (await client.get(f"/api/v1/whitelabel?site={site['id']}")).status_code == 403
    assert (await put(client, site["id"], displayName="X")).status_code == 403
    client.cookies.clear()
    assert (await client.get(f"/api/v1/whitelabel?site={site['id']}")).status_code == 401


# --------------------------------------------------------------------------
# Client report
# --------------------------------------------------------------------------

@pytest.fixture
async def two_orgs(client, app, site, session_user):
    """Owner's agency org with two sites + a stranger's org with one site."""
    await set_plan(app, session_user["org_id"], "agency")
    second = await client.post(f"/api/v1/orgs/{session_user['org_id']}/sites",
                               json={"name": "Shop", "domains": ["shop.example"]})
    await login(client, app, "stranger@example.com")
    me = (await client.get("/auth/me")).json()
    other = await client.post(f"/api/v1/orgs/{me['orgs'][0]['id']}/sites",
                              json={"name": "Rival", "domains": ["rival.example"]})
    assert other.status_code == 201
    await login(client, app, "owner@example.com")
    return {"mine": [site["id"], second.json()["id"]], "other": other.json()["id"]}


async def report(client, ids: list[str], **params) -> httpx.Response:
    return await client.get("/api/v1/whitelabel/report",
                            params={"sites": ",".join(ids), **params})


async def test_client_report_content_and_headers(client, app, two_orgs):
    fake = enable(app, two_orgs["mine"])
    await put(client, two_orgs["mine"][0], displayName="Acme <Agency>", accentColor="#1d4ed8",
              logoUrl="https://cdn.acme.example/l.png", footerText="Questions? hi@acme.example")
    resp = await report(client, two_orgs["mine"], range="30d")
    assert resp.status_code == 200, resp.text
    assert resp.headers["cache-control"] == "private, no-store"
    assert "img-src https:" in resp.headers["content-security-policy"]
    html = resp.text
    assert len(fake.requests) == 2  # rows + routes for both sites, not per site
    assert "Acme &lt;Agency&gt;" in html and "<Agency>" not in html
    assert '<img src="https://cdn.acme.example/l.png"' in html
    assert 'referrerpolicy="no-referrer"' in html
    assert "--accent:#1d4ed8" in html and "@media print" in html and "@page" in html
    assert "Questions? hi@acme.example" in html
    assert 'data-badge="fencepost"' in html  # free plan: badge stays
    assert html.count('<section class="site"') == 2
    assert "example.com" in html and "shop.example" in html
    # exact weighted totals (the public report would round to 10,000)
    assert "10,045" in html and "4,045" in html and "<dd>440</dd>" in html
    assert "40.3%" in html  # same bucketed share as the public report
    assert "/blog/*" in html and "/pricing" in html  # top routes: agency's own data
    assert "All sites" in html and "20,090" in html  # multi-site summary
    # never the forbidden network/fingerprint fields
    for needle in ("14618", "t13d1516h2", "203.0.113", "spoofed:", "<script>alert"):
        assert needle not in html
    # external assets: only the logo
    srcs = re.findall(r'(?:src|href)="([^"]+)"', html)
    assert srcs == ["https://cdn.acme.example/l.png"]


async def test_client_report_is_org_scoped(client, app, two_orgs):
    enable(app, [*two_orgs["mine"], two_orgs["other"]])
    resp = await report(client, [two_orgs["mine"][0], two_orgs["other"]])
    assert resp.status_code == 404
    assert "rival" not in resp.text.lower()
    assert (await report(client, [two_orgs["other"]])).status_code == 404
    assert (await report(client, ["site_nope"])).status_code == 404
    ok = await report(client, two_orgs["mine"])
    assert ok.status_code == 200 and "rival.example" not in ok.text
    client.cookies.clear()
    assert (await report(client, two_orgs["mine"])).status_code == 401


async def test_mixed_orgs_for_a_multi_org_user_is_400(client, app, two_orgs):
    # Owner joins the stranger's org as a member: both visible, but not one report.
    await login(client, app, "stranger@example.com")
    me = (await client.get("/auth/me")).json()
    await client.post(f"/api/v1/orgs/{me['orgs'][0]['id']}/members",
                      json={"email": "owner@example.com", "role": "member"})
    await login(client, app, "owner@example.com")
    enable(app, [two_orgs["mine"][0], two_orgs["other"]])
    resp = await report(client, [two_orgs["mine"][0], two_orgs["other"]])
    assert resp.status_code == 400


async def test_badge_hidden_on_agency_and_report_gated_after_downgrade(client, app, two_orgs,
                                                                       session_user):
    enable(app, two_orgs["mine"])
    assert (await put(client, two_orgs["mine"][0], hideBadge=True)).status_code == 200
    html = (await report(client, two_orgs["mine"][:1])).text
    assert 'data-badge="fencepost"' not in html and "Powered by Fencepost" not in html
    await set_plan(app, session_user["org_id"], "growth")
    gated = await report(client, two_orgs["mine"][:1])
    assert gated.status_code == 402 and gated.json()["detail"]["error"] == "plan_required"
    # Branding is kept; the badge logic is re-checked against the plan at render time.
    assert svc.show_badge(svc.Branding(hide_badge=True), "growth") is True


async def test_client_report_validation_and_no_demo(client, app, two_orgs):
    assert (await report(client, two_orgs["mine"], range="1h")).status_code == 422
    assert (await report(client, [" ", ""])).status_code == 422
    resp = await report(client, two_orgs["mine"])  # no ClickHouse configured
    assert resp.status_code == 503 and "demo numbers" in resp.text
    assert "10,045" not in resp.text


def test_migration_is_drift_free_and_badge_defaults_on(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    db = tmp_path / "m.db"
    env = {**os.environ, "FENCEPOST_DATABASE_URL": f"sqlite+aiosqlite:///{db}"}
    for args in (["upgrade", "head"], ["check"]):
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=root, env=env, capture_output=True, text=True, timeout=120,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
    import sqlite3

    con = sqlite3.connect(db)
    con.execute("INSERT INTO orgs (id, name, plan, region, created_at, share_benchmarks) "
                "VALUES ('org_x', 'X', 'free', 'eu', '2026-01-01', 0)")
    con.execute("INSERT INTO org_branding (org_id, updated_at) VALUES ('org_x', '2026-01-01')")
    assert con.execute("SELECT hide_badge FROM org_branding").fetchone() == (0,)
    con.close()
