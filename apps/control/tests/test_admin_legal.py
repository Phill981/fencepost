"""Legal documents: seed, drafts, publish, public endpoint; broadcasts; re-acceptance."""

import copy
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from fencepost_control.db import utcnow
from fencepost_control.emails.render import company
from fencepost_control.models import (
    LegalBroadcast,
    LegalBroadcastRecipient,
    LegalConsent,
    LegalDocument,
)
from fencepost_control.services import broadcast, legal
from tests.conftest import login
from tests.test_admin_panel import ADMIN, enrol_totp, other_client


@pytest.fixture
def settings(settings):
    return settings.model_copy(
        update={"admin_emails": ADMIN, "broadcast_worker": False, "broadcast_per_second": 2.0,
                "broadcast_batch_size": 2}
    )


@pytest.fixture
async def admin(client, app):
    me = await login(client, app, ADMIN)
    await enrol_totp(client)
    return me


def seed_body(document: str, locale: str) -> dict:
    return copy.deepcopy(legal.seed()["documents"][document][locale])


async def publish_privacy(client, *, material=True, audience="all", text="Neuer Absatz."):
    body = seed_body("privacy", "de")
    body["sections"][0]["blocks"].append({"type": "p", "text": text})
    resp = await client.put("/admin/v1/legal/privacy/draft/de", json={"body": body})
    assert resp.status_code == 200, resp.text
    resp = await client.post(
        "/admin/v1/legal/privacy/publish",
        json={"summary": {"de": "Ein neuer Absatz.", "en": "A new paragraph."},
              "material_change": material, "audience": audience,
              "effective_at": "2026-12-01T00:00:00Z"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_public_endpoint_serves_the_seed_filled_with_the_company(client):
    resp = await client.get("/public/legal/imprint", params={"locale": "de"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["version"] == legal.seed_version() == "2026-10-20"
    text = json.dumps(data["body"], ensure_ascii=False)
    assert "{{" not in text and "[Firmenname]" in text
    assert "public, max-age=300" in resp.headers["cache-control"]
    again = await client.get(
        "/public/legal/imprint", params={"locale": "de"},
        headers={"if-none-match": resp.headers["etag"]},
    )
    assert again.status_code == 304
    assert (await client.get("/public/legal/nope")).status_code == 404
    assert (await client.get("/public/legal/terms", params={"locale": "fr"})).status_code == 404


async def test_company_profile_fills_imprint_footer_and_public_company(client, app, admin):
    resp = await client.put("/admin/v1/company", json={"data": {
        "name": "Zaun GmbH", "legalForm": "GmbH", "vatId": "ATU12345678",
        "street": "Ring 1", "postalCode": "1010", "city": "Wien"}})
    assert resp.status_code == 200, resp.text
    assert (await client.put("/admin/v1/company", json={"data": {"evil": "x"}})).status_code == 422
    imprint = (await client.get("/public/legal/imprint", params={"locale": "en"})).json()
    text = json.dumps(imprint["body"], ensure_ascii=False)
    assert "Zaun GmbH" in text and "ATU12345678" in text and "[Telefonnummer]" in text
    pub = (await client.get("/public/company")).json()["company"]
    assert pub["name"] == "Zaun GmbH" and pub["phone"] == "[Telefonnummer]"
    footer = company(app.state.settings)
    assert footer["name"] == "Zaun GmbH" and footer["vat_id"] == "ATU12345678"
    assert footer["address"] == "Ring 1, 1010 Wien, Österreich"
    await client.put("/admin/v1/company", json={"data": {}})
    assert company(app.state.settings)["name"] == app.state.settings.company_name


async def test_draft_validation_and_discard(client, admin):
    bad = {"title": "x", "lead": "y", "sections": [{"id": "A B", "heading": "h", "blocks": []}]}
    resp = await client.put("/admin/v1/legal/terms/draft/en", json={"body": bad})
    assert resp.status_code == 422
    bad["sections"][0]["id"] = "a"
    bad["sections"][0]["blocks"] = [{"type": "html", "text": "<b>"}]
    assert (await client.put("/admin/v1/legal/terms/draft/en", json={"body": bad})).status_code \
        == 422
    ok = seed_body("terms", "en")
    assert (await client.put("/admin/v1/legal/terms/draft/en", json={"body": ok})).status_code \
        == 200
    doc = (await client.get("/admin/v1/legal/terms")).json()
    assert doc["drafts"]["en"] and doc["drafts"]["de"] is None
    assert doc["published"]["de"]["version"] == "2026-10-20"
    assert (await client.delete("/admin/v1/legal/terms/draft/en")).status_code == 204
    assert (await client.get("/admin/v1/legal/terms")).json()["drafts"]["en"] is None
    resp = await client.post("/admin/v1/legal/terms/publish", json={"summary": {"en": "x"}})
    assert resp.status_code == 409  # nothing to publish


async def test_publish_versions_both_locales_and_the_site_serves_it(client, app, admin):
    out = await publish_privacy(client, material=False)
    today = utcnow().strftime("%Y-%m-%d")
    # The seed is published as 2026-10-20: on that day the first publish is ".2".
    first, second_v = (today, f"{today}.2") if today != "2026-10-20" else (
        f"{today}.2", f"{today}.3")
    assert out["version"] == first and out["broadcast"] is None
    de = (await client.get("/public/legal/privacy", params={"locale": "de"})).json()
    en = (await client.get("/public/legal/privacy", params={"locale": "en"})).json()
    assert de["version"] == en["version"] == first
    assert "Neuer Absatz." in json.dumps(de["body"], ensure_ascii=False)
    assert de["effective_at"] == "2026-12-01T00:00:00Z"
    assert legal.current_version("privacy") == first
    second = await publish_privacy(client, material=False, text="Noch einer.")
    assert second["version"] == second_v
    hist = (await client.get("/admin/v1/legal/privacy")).json()["history"]
    assert [h["version"] for h in hist] == [second_v, first, "2026-10-20"]
    assert hist[0]["summary"] == {"de": "Ein neuer Absatz.", "en": "A new paragraph."}
    async with app.state.sessionmaker() as db:
        assert await legal.current_version_db(db, "privacy") == second_v
        assert await legal.draft(db, "privacy", "de") is None


@pytest.mark.parametrize(
    "href",
    ["javascript:alert(1)", "JAVASCRIPT:alert%281%29", "data:text/html,x", "vbscript:x",
     "http://example.com", "//evil.com", "/\\evil.com", "https:///evil.com", "evil.com",
     "{{email}}", "/{{email}}", "https://{{email}}"],
)
def test_validate_body_refuses_unsafe_link_targets(href):
    body = seed_body("imprint", "en")
    body["sections"][0]["blocks"].append({"type": "p", "text": f"See [here]({href})."})
    with pytest.raises(legal.LegalError, match="link target"):
        legal.validate_body(body)
    # Lead, list items and rows are checked too.
    body = seed_body("imprint", "en")
    body["lead"] = f"[x]({href})"
    with pytest.raises(legal.LegalError, match="link target"):
        legal.validate_body(body)


def test_validate_body_keeps_safe_links():
    body = seed_body("imprint", "en")
    body["sections"][0]["blocks"].append({"type": "list", "items": [
        "[a](https://dsb.gv.at)", "[b](mailto:office@example.com)", "[c](/legal/privacy?lang=en)",
        "[d](#contact)", "[e](mailto:{{email}})"]})
    assert legal.validate_body(body)["sections"][0]["blocks"][-1]["items"][4] == \
        "[e](mailto:{{email}})"
    for document in ("imprint", "terms", "privacy"):
        for locale in ("de", "en"):
            legal.validate_body(seed_body(document, locale))


async def test_company_values_carry_no_link_markup(client, admin):
    resp = await client.put("/admin/v1/company", json={"data": {
        "email": "a@b.at) [x](javascript:alert(1)"}})
    assert resp.status_code == 422
    assert "link markup" in resp.text
    bad = seed_body("terms", "en")
    bad["sections"][0]["blocks"].append({"type": "p", "text": "[x](javascript:alert(1))"})
    assert (await client.put("/admin/v1/legal/terms/draft/en", json={"body": bad})).status_code \
        == 422


def test_version_order():
    assert legal.version_key("2026-10-20") < legal.version_key("2026-10-20.2")
    assert legal.version_key("2026-10-20.2") < legal.version_key("2026-10-20.10")
    assert legal.version_key("2026-10-20.10") < legal.version_key("2026-10-21")


def test_ip_prefix_never_keeps_the_address():
    assert legal.ip_prefix("203.0.113.77") == "203.0.113.0/24"
    assert legal.ip_prefix("2001:db8:1234:5678::1") == "2001:db8:1234::/48"
    assert legal.ip_prefix("unknown") is None


# --- broadcast ------------------------------------------------------------------------------


async def users(app, n: int, prefix="u"):
    for i in range(n):
        c = other_client(app)
        await login(c, app, f"{prefix}{i}@example.com")
        await c.aclose()


class Sleeps:
    def __init__(self):
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


async def test_material_publish_queues_a_broadcast_and_delivers_rate_limited(client, app, admin):
    await users(app, 3)
    out = await publish_privacy(client)
    b = out["broadcast"]
    assert b["status"] == "queued" and b["total"] == 4  # three users + the admin
    sent_before = len(app.state.emailer.sent)
    sleeps = Sleeps()
    counts = await broadcast.run(
        app.state.sessionmaker, app.state.emailer, app.state.settings, b["id"], sleep=sleeps
    )
    assert counts == {"pending": 0, "sending": 0, "sent": 4, "failed": 0}
    assert sleeps.calls == [0.5, 0.5, 0.5]  # 2/s, nothing before the first
    mails = app.state.emailer.sent[sent_before:]
    assert len(mails) == 4
    assert mails[0]["subject"].startswith("Datenschutzerklärung / Privacy")
    assert "Ein neuer Absatz." in mails[0]["body"] and "A new paragraph." in mails[0]["body"]
    assert "/legal/privacy?lang=de" in mails[0]["body"]
    detail = (await client.get(f"/admin/v1/broadcasts/{b['id']}")).json()
    assert detail["status"] == "done" and len(detail["recipients"]) == 4
    assert all(r["status"] == "sent" for r in detail["recipients"])

    # Idempotent per (user, version): running again or queueing again sends nothing.
    again = await broadcast.run(
        app.state.sessionmaker, app.state.emailer, app.state.settings, b["id"], sleep=sleeps
    )
    assert again["sent"] == 4 and len(app.state.emailer.sent) == sent_before + 4
    async with app.state.sessionmaker() as db:
        second = await broadcast.queue(db, "privacy", out["version"], "all", ADMIN)
        assert second.total == 0 and second.status == "done"


async def test_owners_audience_and_non_material_changes(client, app, admin):
    await users(app, 2)
    plain = await publish_privacy(client, material=False)
    assert plain["broadcast"] is None
    owners = await publish_privacy(client, audience="owners", text="Owners only.")
    # Every signed-up user owns their first org: still everyone here.
    assert owners["broadcast"]["audience"] == "owners" and owners["broadcast"]["total"] == 3
    imprint = seed_body("imprint", "de")
    await client.put("/admin/v1/legal/imprint/draft/de", json={"body": imprint})
    resp = await client.post("/admin/v1/legal/imprint/publish",
                             json={"summary": {"de": "x"}, "material_change": True})
    assert resp.json()["broadcast"] is None  # the imprint is never broadcast


async def test_broadcast_resumes_after_a_crash_without_resending(client, app, admin):
    await users(app, 3)
    b = (await publish_privacy(client))["broadcast"]
    async with app.state.sessionmaker() as db:
        rows = (await db.scalars(select(LegalBroadcastRecipient).order_by(
            LegalBroadcastRecipient.id))).all()
        rows[0].status = "sent"
        rows[0].sent_at = utcnow()
        rows[1].status = "sending"  # the process died mid-send
        rows[1].claimed_at = utcnow() - timedelta(minutes=30)
        (await db.get(LegalBroadcast, b["id"])).status = "running"
        await db.commit()
    started = []
    original = broadcast.start
    broadcast.start = lambda state, bid: started.append(bid)
    try:
        assert await broadcast.resume_all(app.state) == [b["id"]]
    finally:
        broadcast.start = original
    assert started == [b["id"]]
    sent_before = len(app.state.emailer.sent)
    counts = await broadcast.run(
        app.state.sessionmaker, app.state.emailer, app.state.settings, b["id"], sleep=Sleeps()
    )
    assert counts == {"pending": 0, "sending": 0, "sent": 3, "failed": 1}
    assert len(app.state.emailer.sent) == sent_before + 2
    retry = await client.post(f"/admin/v1/broadcasts/{b['id']}/retry")
    assert retry.json()["counts"]["pending"] == 1 and retry.json()["status"] == "queued"


async def test_a_failing_provider_is_retried_then_marked_failed(client, app, admin):
    b = (await publish_privacy(client))["broadcast"]

    class Broken:
        attempts = 0

        async def send(self, *a, **kw):
            Broken.attempts += 1
            raise RuntimeError("resend 500")

    counts = await broadcast.run(
        app.state.sessionmaker, Broken(), app.state.settings, b["id"], sleep=Sleeps()
    )
    assert counts["failed"] == 1 and Broken.attempts == broadcast.MAX_ATTEMPTS
    detail = (await client.get(f"/admin/v1/broadcasts/{b['id']}")).json()
    assert detail["recipients"][0]["error"] == "resend 500"


async def test_pause_stops_delivery(client, app, admin):
    await users(app, 2)
    b = (await publish_privacy(client))["broadcast"]
    assert (await client.post(f"/admin/v1/broadcasts/{b['id']}/pause")).json()["status"] \
        == "paused"
    counts = await broadcast.run(
        app.state.sessionmaker, app.state.emailer, app.state.settings, b["id"], sleep=Sleeps()
    )
    assert counts["sent"] == 0
    assert (await client.post(f"/admin/v1/broadcasts/{b['id']}/resume")).json()["status"] \
        == "queued"


# --- re-acceptance ----------------------------------------------------------------------------


async def test_material_change_asks_users_to_reaccept(client, app, admin):
    user = other_client(app)
    await login(user, app, "reader@example.com")
    assert (await user.get("/auth/legal/pending")).json() == {"pending": []}
    out = await publish_privacy(client)
    pending = (await user.get("/auth/legal/pending")).json()["pending"]
    assert [p["document"] for p in pending] == ["privacy"]
    assert pending[0]["version"] == out["version"]
    assert pending[0]["summary"]["en"] == "A new paragraph."
    old = await user.post("/auth/legal/accept", json={"document": "privacy",
                                                      "version": "2026-10-20"})
    assert old.status_code == 409
    resp = await user.post(
        "/auth/legal/accept", json={"document": "privacy", "version": out["version"]},
        headers={"user-agent": "Mozilla/5.0 test"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["pending"] == []
    async with app.state.sessionmaker() as db:
        # The sign-up wrote one row per document (source signup); this is the new one.
        row = (
            await db.scalars(select(LegalConsent).where(LegalConsent.source == "reaccept"))
        ).one()
    assert row.source == "reaccept" and row.version == out["version"]
    assert row.ip_prefix and "/" in row.ip_prefix
    assert row.user_agent_hash and len(row.user_agent_hash) == 64
    # A later non-material version does not ask again.
    await publish_privacy(client, material=False, text="Typo.")
    assert (await user.get("/auth/legal/pending")).json()["pending"] == []
    await user.aclose()


async def test_admin_detail_shows_consents_with_versions(client, app, admin):
    out = await publish_privacy(client, audience=None)
    assert out["broadcast"] is None
    await client.post("/auth/legal/accept", json={"document": "privacy", "version": out["version"]})
    detail = (await client.get(f"/admin/v1/users/{admin['id']}")).json()
    assert detail["consents"][0]["version"] == out["version"]
    overview = (await client.get("/admin/v1/legal")).json()["documents"]
    privacy = next(d for d in overview if d["document"] == "privacy")
    assert privacy["consents"] == 1 and privacy["material_change"] is True


async def test_seed_is_inserted_once(app):
    async with app.state.sessionmaker() as db:
        await legal.ensure_seeded(db)
        await legal.ensure_seeded(db)
        rows = (await db.scalars(select(LegalDocument))).all()
    assert len(rows) == 6 and {r.version for r in rows} == {"2026-10-20"}
