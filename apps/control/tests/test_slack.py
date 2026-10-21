"""Slack alerts: Block Kit shape, signed link buttons, Slack App interactivity.

Nothing is ever sent to Slack here: alerts go to RecordingNotifier, and the
interactions endpoint's response_url POST goes through an injected httpx
client backed by httpx.MockTransport.
"""

import json
import time
from datetime import datetime
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from fencepost_control.config import Settings
from fencepost_control.db import Base, utcnow
from fencepost_control.main import create_app
from fencepost_control.models import AlertRule, AuditLog, BotFamily, Site
from fencepost_control.seed import seed_bot_families, seed_demo
from fencepost_control.services.alerts import (
    HttpxNotifier,
    RecordingNotifier,
    deliver_slack,
    evaluate_alerts,
)
from fencepost_control.services.billing import FakeStripe
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.lowconf import sign_action_token
from fencepost_control.services.overrides import latest_compiled_policy
from fencepost_control.services.slack import (
    SlackAlert,
    build_alert_message,
    compose_alert_payload,
    read_button_value,
    read_link_token,
    sign_button_value,
    slack_signature,
    verify_slack_signature,
)

SECRET = "test-secret"
SIGNING = "slack-signing-secret"
FAMILY = "openai:gptbot"


def make_settings(**overrides) -> Settings:
    base = dict(
        _env_file=None,
        environment="test",
        database_url="sqlite+aiosqlite://",
        secret_key=SECRET,
        internal_token="dev-internal-token",
        auto_create_db=False,
        enable_scheduler=False,
        resend_api_key=None,
        github_client_id=None,
        github_client_secret=None,
        stripe_secret_key=None,
        clickhouse_url=None,
        base_url="https://control.test",
        dashboard_url="https://app.test",
        slack_signing_secret=SIGNING,
    )
    base.update(overrides)
    return Settings(**base)


async def _make_app(settings: Settings):
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    application = create_app(settings=settings, engine=engine)
    application.state.emailer = ConsoleEmailer()
    application.state.stripe = FakeStripe()
    application.state.notifier = RecordingNotifier(settings)
    application.state.slack_posts = []

    def handler(request: httpx.Request) -> httpx.Response:
        application.state.slack_posts.append(request)
        return httpx.Response(200, json={"ok": True})

    application.state.slack_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with application.state.sessionmaker() as session:
        await seed_bot_families(session)
        info = await seed_demo(session)
        other = Site(org_id=(await session.get(Site, info["site"])).org_id, name="Other Site")
        session.add(other)
        await session.commit()
        application.state.demo_site_id = info["site"]
        application.state.other_site_id = other.id
    return application, engine


@pytest.fixture
async def app():
    application, engine = await _make_app(make_settings())
    yield application
    await application.state.slack_http.aclose()
    await engine.dispose()


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _alert(**kw) -> SlackAlert:
    base = dict(
        site_id="site_1",
        site_name="Demo Site",
        title="Fencepost: Unsure traffic",
        summary="120 unsure-band requests/hour from openai:gptbot on /blog/*",
        family=FAMILY,
        route="/blog/*",
        counts={"count": 120, "threshold": 50},
        dashboard_link="https://app.test/blocked",
        fired_at=datetime(2026, 10, 15, 12, 0),
    )
    base.update(kw)
    return SlackAlert(**base)


def _signed_request(body: bytes, secret: str = SIGNING, ts: int | None = None) -> dict:
    ts_s = str(int(time.time()) if ts is None else ts)
    return {
        "X-Slack-Request-Timestamp": ts_s,
        "X-Slack-Signature": slack_signature(secret, ts_s, body),
        "Content-Type": "application/x-www-form-urlencoded",
    }


def _interaction_body(value: str, action: str = "block", **payload_overrides) -> bytes:
    payload = {
        "type": "block_actions",
        "user": {"id": "U123ABC", "username": "alice"},
        "response_url": "https://hooks.slack.com/actions/T1/1/xyz",
        "message": {
            "blocks": [
                {"type": "header", "text": {"type": "plain_text", "text": "Alert"}},
                {"type": "actions", "elements": []},
            ]
        },
        "actions": [{"action_id": f"fencepost_{action}", "value": value, "type": "button"}],
    }
    payload.update(payload_overrides)
    return urlencode({"payload": json.dumps(payload)}).encode()


async def _family_action(app, site_id: str) -> str | None:
    async with app.state.sessionmaker() as s:
        pol = await latest_compiled_policy(s, site_id)
        return (pol.compiled_json.get("family_actions") or {}).get(FAMILY) if pol else None


# --------------------------------------------------------------------------
# Block Kit builder
# --------------------------------------------------------------------------

def test_block_kit_shape_with_family():
    msg = build_alert_message(_alert(), mode="url", block_ref="https://b", allow_ref="https://a")
    assert [b["type"] for b in msg["blocks"]] == ["header", "section", "context", "actions"]
    assert "openai:gptbot" in msg["text"] and msg["text"].startswith("[Fencepost]")
    section = msg["blocks"][1]
    assert section["text"]["type"] == "mrkdwn"
    field_texts = [f["text"] for f in section["fields"]]
    assert "*Family*\n`openai:gptbot`" in field_texts
    assert "*Requests per hour*\n120" in field_texts
    assert "Demo Site" in msg["blocks"][2]["elements"][0]["text"]
    assert "2026-10-15 12:00 UTC" in msg["blocks"][2]["elements"][0]["text"]
    block, allow, open_ = msg["blocks"][3]["elements"]
    assert block["text"]["text"] == "Block openai:gptbot" and block["style"] == "danger"
    assert allow["text"]["text"] == "Allow openai:gptbot" and "style" not in allow
    assert open_["text"]["text"] == "Open in Fencepost"
    assert open_["url"] == "https://app.test/blocked"


def test_no_family_means_no_action_buttons():
    msg = build_alert_message(_alert(family=None), block_ref="https://b", allow_ref="https://a")
    buttons = [e for b in msg["blocks"] if b["type"] == "actions" for e in b["elements"]]
    assert [b["action_id"] for b in buttons] == ["fencepost_open"]
    assert msg["text"]


def test_mrkdwn_is_escaped():
    msg = build_alert_message(_alert(summary="<!channel> & <https://evil|x>"))
    assert msg["blocks"][1]["text"]["text"] == "&lt;!channel&gt; &amp; &lt;https://evil|x&gt;"


def test_webhook_variant_uses_signed_url_buttons():
    msg = compose_alert_payload(
        _alert(), secret_key=SECRET, base_url="https://control.test", interactive=False
    )
    block, allow = msg["blocks"][3]["elements"][:2]
    assert "value" not in block and "value" not in allow
    for button, action in ((block, "block"), (allow, "allow")):
        parts = urlsplit(button["url"])
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://control.test/slack/action"
        token = parse_qs(parts.query)["token"][0]
        assert read_link_token(SECRET, token) == {
            "site": "site_1", "family": FAMILY, "action": action
        }


def test_interactive_variant_uses_signed_values():
    msg = compose_alert_payload(
        _alert(), secret_key=SECRET, base_url="https://control.test", interactive=True
    )
    block, allow, open_ = msg["blocks"][3]["elements"]
    assert "url" not in block and "url" not in allow and "url" in open_
    assert read_button_value(SECRET, block["value"])["action"] == "block"
    assert read_button_value(SECRET, allow["value"])["action"] == "allow"
    # link tokens and button values are not interchangeable (different salts)
    assert read_link_token(SECRET, block["value"]) is None


# --------------------------------------------------------------------------
# Notifier wiring
# --------------------------------------------------------------------------

async def test_deliver_slack_family_alert_records_block_kit():
    settings = make_settings(slack_signing_secret="")
    notifier = RecordingNotifier(settings)
    dest = {"type": "slack", "url": "https://hooks.slack.com/services/T/B"}
    await deliver_slack(
        notifier, dest, kind="low_confidence", site_id="site_1", site_name="Demo",
        message="unsure", payload={"family": FAMILY, "route": "/x", "count": 7},
    )
    rec = notifier.slack[0]
    assert rec["url"] == dest["url"]
    assert rec["payload"]["blocks"][0]["type"] == "header"
    block = rec["payload"]["blocks"][-1]["elements"][0]
    assert block["url"].startswith("https://control.test/slack/action?token=")  # no app → URL

    # signing secret configured → interactive by default; a destination can opt out
    interactive = RecordingNotifier(make_settings())
    await deliver_slack(interactive, dest, kind="spike", site_id="s", site_name="S",
                        message="m", payload={"family": FAMILY})
    assert "value" in interactive.slack[0]["payload"]["blocks"][-1]["elements"][0]
    await deliver_slack(interactive, {**dest, "interactive": False}, kind="spike",
                        site_id="s", site_name="S", message="m", payload={"family": FAMILY})
    assert "url" in interactive.slack[1]["payload"]["blocks"][-1]["elements"][0]


async def test_alert_without_family_stays_plain_text():
    notifier = RecordingNotifier(make_settings())
    await deliver_slack(notifier, {"url": "https://hooks.slack.com/services/x"}, kind="spike",
                        site_id="s", site_name="S", message="Traffic spike", payload={"n": 1})
    assert notifier.slack == [
        {"url": "https://hooks.slack.com/services/x", "text": "Traffic spike", "payload": None}
    ]


async def test_evaluate_alerts_sends_block_kit_for_single_family(app):
    async with app.state.sessionmaker() as s:
        s.add(AlertRule(site_id=app.state.demo_site_id, kind="new_family",
                        destinations=[{"type": "slack", "url": "https://hooks.slack.com/services/T"}]))
        await s.commit()
    notifier = RecordingNotifier(app.state.settings)
    async with app.state.sessionmaker() as s:
        # make exactly one family "new"
        for fam in (await s.scalars(select(BotFamily))).all():
            fam.updated_at = datetime(2020, 1, 1) if fam.id != "gptbot" else utcnow()
        await s.flush()
        await evaluate_alerts(s, ConsoleEmailer(), notifier, utcnow())
    payload = notifier.slack[0]["payload"]
    assert payload is not None
    assert payload["blocks"][-1]["elements"][0]["text"]["text"] == "Block gptbot"
    assert "Demo Site" in payload["blocks"][2]["elements"][0]["text"]


async def test_httpx_notifier_posts_payload_via_injected_client():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200)

    notifier = HttpxNotifier(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    await notifier.notify_slack("https://hooks.slack.com/services/T", "fallback", {"text": "t",
                                                                          "blocks": []})
    await notifier.notify_slack("https://hooks.slack.com/services/T", "plain")
    assert json.loads(seen[0].content) == {"text": "t", "blocks": []}
    assert json.loads(seen[1].content) == {"text": "plain"}


def test_nothing_sent_by_default():
    defaults = Settings(_env_file=None)
    assert defaults.slack_signing_secret == ""
    assert isinstance(RecordingNotifier(), RecordingNotifier)


# --------------------------------------------------------------------------
# Signature verification
# --------------------------------------------------------------------------

def test_signature_valid_and_invalid():
    body = b"payload=%7B%7D"
    now = 1_700_000_000
    sig = slack_signature(SIGNING, str(now), body)
    assert verify_slack_signature(SIGNING, str(now), body, sig, now=now)
    assert not verify_slack_signature("wrong", str(now), body, sig, now=now)
    assert not verify_slack_signature(SIGNING, str(now), body + b"x", sig, now=now)
    # stale (and far-future) timestamps
    assert not verify_slack_signature(SIGNING, str(now), body, sig, now=now + 301)
    assert not verify_slack_signature(SIGNING, str(now), body, sig, now=now - 301)
    # missing / malformed headers, unset secret
    assert not verify_slack_signature(SIGNING, None, body, sig, now=now)
    assert not verify_slack_signature(SIGNING, str(now), body, None, now=now)
    assert not verify_slack_signature(SIGNING, "abc", body, sig, now=now)
    assert not verify_slack_signature("", str(now), body, sig, now=now)


# --------------------------------------------------------------------------
# /slack/interactions
# --------------------------------------------------------------------------

async def test_interactions_503_when_unconfigured():
    application, engine = await _make_app(make_settings(slack_signing_secret=""))
    transport = httpx.ASGITransport(app=application)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        body = _interaction_body("x")
        resp = await c.post("/slack/interactions", content=body, headers=_signed_request(body))
    await engine.dispose()
    assert resp.status_code == 503
    assert resp.json()["detail"] == "Slack interactivity not configured"


async def test_interactions_reject_bad_signature(client, app):
    body = _interaction_body(sign_button_value(SECRET, app.state.demo_site_id, FAMILY, "block"))
    for headers in (
        _signed_request(body, secret="wrong"),
        _signed_request(body, ts=int(time.time()) - 600),
        {"Content-Type": "application/x-www-form-urlencoded"},
    ):
        resp = await client.post("/slack/interactions", content=body, headers=headers)
        assert resp.status_code == 401
    assert await _family_action(app, app.state.demo_site_id) is None
    assert app.state.slack_posts == []


async def test_interaction_applies_action_audits_and_updates_message(client, app):
    sid = app.state.demo_site_id
    body = _interaction_body(sign_button_value(SECRET, sid, FAMILY, "block"))
    resp = await client.post("/slack/interactions", content=body, headers=_signed_request(body))
    assert resp.status_code == 200, resp.text
    assert await _family_action(app, sid) == "block"

    async with app.state.sessionmaker() as s:
        entry = await s.scalar(
            select(AuditLog).where(AuditLog.action == "policy.family_override")
        )
    assert entry.actor == "slack:U123ABC"
    assert entry.diff_json["via"] == "slack" and entry.target == sid

    (post,) = app.state.slack_posts
    assert str(post.url) == "https://hooks.slack.com/actions/T1/1/xyz"
    update = json.loads(post.content)
    assert update["replace_original"] is True
    assert update["text"].startswith("✓ Blocked openai:gptbot — by @alice")
    assert [b["type"] for b in update["blocks"]] == ["header", "section"]  # buttons removed


async def test_tampered_or_cross_site_payload_rejected(client, app):
    demo, other = app.state.demo_site_id, app.state.other_site_id
    good = sign_button_value(SECRET, demo, FAMILY, "block")
    forged_other_site = sign_button_value("attacker-secret", other, FAMILY, "block")
    cases = [
        _interaction_body(good[:-3] + "AAA"),  # tampered signature
        _interaction_body(forged_other_site),  # signed with the wrong key
        _interaction_body(sign_action_token(SECRET, other, FAMILY, "block")),  # email token
        _interaction_body(good, action="allow"),  # action_id disagrees with signed action
    ]
    for body in cases:
        resp = await client.post(
            "/slack/interactions", content=body, headers=_signed_request(body)
        )
        assert resp.status_code == 403, resp.text
    assert await _family_action(app, demo) is None
    assert await _family_action(app, other) is None
    assert app.state.slack_posts == []


async def test_interaction_only_touches_the_signed_site(client, app):
    demo, other = app.state.demo_site_id, app.state.other_site_id
    body = _interaction_body(sign_button_value(SECRET, other, FAMILY, "allow"), action="allow")
    resp = await client.post("/slack/interactions", content=body, headers=_signed_request(body))
    assert resp.status_code == 200
    assert await _family_action(app, other) == "allow"
    assert await _family_action(app, demo) is None


async def test_response_url_must_be_slack(client, app):
    sid = app.state.demo_site_id
    body = _interaction_body(
        sign_button_value(SECRET, sid, FAMILY, "block"),
        response_url="https://evil.example/collect",
    )
    resp = await client.post("/slack/interactions", content=body, headers=_signed_request(body))
    assert resp.status_code == 200
    assert await _family_action(app, sid) == "block"
    assert app.state.slack_posts == []


async def test_non_action_payloads_are_acked(client, app):
    body = urlencode({"payload": json.dumps({"type": "view_submission"})}).encode()
    resp = await client.post("/slack/interactions", content=body, headers=_signed_request(body))
    assert resp.status_code == 200
    open_click = _interaction_body("", action="open")
    resp = await client.post(
        "/slack/interactions", content=open_click, headers=_signed_request(open_click)
    )
    assert resp.status_code == 200
    assert app.state.slack_posts == []


# --------------------------------------------------------------------------
# /slack/action (webhook URL buttons)
# --------------------------------------------------------------------------

async def test_link_button_confirms_on_get_and_applies_on_post(client, app):
    sid = app.state.demo_site_id
    msg = compose_alert_payload(
        _alert(site_id=sid), secret_key=SECRET, base_url="http://test", interactive=False
    )
    url = msg["blocks"][3]["elements"][0]["url"]
    token = parse_qs(urlsplit(url).query)["token"][0]

    page = await client.get(url)
    assert page.status_code == 200 and "<form method='post'" in page.text
    assert await _family_action(app, sid) is None  # GET never applies (prefetch-safe)

    resp = await client.post(
        "/slack/action", content=urlencode({"token": token}),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert resp.status_code == 200 and "blocked" in resp.text
    assert await _family_action(app, sid) == "block"
    async with app.state.sessionmaker() as s:
        entry = await s.scalar(
            select(AuditLog).where(AuditLog.action == "policy.family_override")
        )
    assert entry.actor == "slack-link" and entry.diff_json["via"] == "slack-link"


async def test_link_button_rejects_tampered_tokens(client, app):
    sid = app.state.demo_site_id
    lowconf = sign_action_token(SECRET, sid, FAMILY, "block")  # other salt
    for token in ("garbage", lowconf):
        assert (await client.get("/slack/action", params={"token": token})).status_code == 400
        resp = await client.post(
            "/slack/action", content=urlencode({"token": token}),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        assert resp.status_code == 400
    assert await _family_action(app, sid) is None


async def _owner_locale(app, locale: str | None) -> None:
    from fencepost_control.models import Membership, User

    async with app.state.sessionmaker() as s:
        site = await s.get(Site, app.state.demo_site_id)
        owner = await s.scalar(
            select(User).join(Membership, Membership.user_id == User.id)
            .where(Membership.org_id == site.org_id, Membership.role == "owner")
        )
        if owner is None:  # the seeded demo org has no owner yet
            owner = User(email="slack-owner@example.com")
            s.add(owner)
            await s.flush()
            s.add(Membership(user_id=owner.id, org_id=site.org_id, role="owner"))
        owner.locale = locale
        await s.commit()


def _link(app, family: str = FAMILY, action: str = "block") -> str:
    from fencepost_control.services.slack import sign_link_token

    return sign_link_token(SECRET, app.state.demo_site_id, family, action)


async def _post_link(client, token: str, **headers):
    return await client.post(
        "/slack/action", content=urlencode({"token": token}),
        headers={"Content-Type": "application/x-www-form-urlencoded", **headers},
    )


async def test_link_pages_follow_the_owners_language(client, app):
    await _owner_locale(app, "de")
    token = _link(app, action="allow")
    page = await client.get("/slack/action", params={"token": token},
                            headers={"Accept-Language": "en-US"})  # the owner's wins
    assert page.status_code == 200 and '<html lang="de">' in page.text
    assert f"{FAMILY} zulassen?" in page.text and "wird auf <strong>Demo Site</strong>" in page.text
    assert f"<button type='submit'>{FAMILY} zulassen</button>" in page.text

    done = await _post_link(client, token)
    assert done.status_code == 200 and '<html lang="de">' in done.text
    assert f"Zugelassen: {FAMILY}" in done.text
    assert "websiteweit <strong>zugelassen</strong>" in done.text
    assert "innerhalb von etwa 60 Sekunden" in done.text
    assert await _family_action(app, app.state.demo_site_id) == "allow"

    await _owner_locale(app, "en")
    page = await client.get("/slack/action", params={"token": _link(app)},
                            headers={"Accept-Language": "de-AT,de;q=0.9"})
    assert '<html lang="en">' in page.text and f"Block {FAMILY}?" in page.text
    done = await _post_link(client, _link(app))
    assert f"Blocked: {FAMILY}" in done.text and "is now <strong>blocked</strong>" in done.text


async def test_link_pages_fall_back_to_accept_language(client, app):
    await _owner_locale(app, None)
    page = await client.get("/slack/action", params={"token": _link(app)},
                            headers={"Accept-Language": "fr-FR, de;q=0.8, en;q=0.5"})
    assert '<html lang="de">' in page.text and f"{FAMILY} blockieren?" in page.text
    page = await client.get("/slack/action", params={"token": _link(app)})
    assert '<html lang="en">' in page.text and f"Block {FAMILY}?" in page.text

    bad = await client.get("/slack/action", params={"token": "garbage"},
                           headers={"Accept-Language": "de"})
    assert bad.status_code == 400 and '<html lang="de">' in bad.text
    assert "Link abgelaufen oder ungültig" in bad.text
    bad = await _post_link(client, "garbage")
    assert bad.status_code == 400 and "Link expired or invalid" in bad.text

    from fencepost_control.services.slack import sign_link_token

    gone = sign_link_token(SECRET, "site_missing", FAMILY, "block")
    page = await client.get("/slack/action", params={"token": gone},
                            headers={"Accept-Language": "de"})
    assert page.status_code == 404 and "Website nicht gefunden" in page.text


async def test_link_pages_escape_everything_they_show(client, app):
    await _owner_locale(app, "de")
    async with app.state.sessionmaker() as s:
        (await s.get(Site, app.state.demo_site_id)).name = '<b onmouseover="x()">Evil</b> & co'
        await s.commit()
    family = "<img src=x onerror=alert(1)>"
    token = _link(app, family=family)
    page = await client.get("/slack/action", params={"token": token})
    assert "<img" not in page.text and "<b onmouseover" not in page.text
    assert "&lt;img src=x onerror=alert(1)&gt;" in page.text
    assert "&lt;b onmouseover=&quot;x()&quot;&gt;Evil&lt;/b&gt; &amp; co" in page.text
    assert f"value='{token}'" in page.text  # the token is URL-safe and quoted

    unknown = await _post_link(client, token)
    assert unknown.status_code == 422 and "<img" not in unknown.text
    assert "ist nicht mehr im Bot-Katalog" in unknown.text and '<html lang="de">' in unknown.text
