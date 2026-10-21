"""Dashboard Alerts API (api/dashboard_alerts.py) and alert destinations end to end.

Covers: kind specs, destination validation (email; Slack incoming-webhook
host from FENCEPOST_SLACK_RESPONSE_HOSTS) and masking, rule CRUD for evaluated
and system kinds (virtual ``sys_<kind>`` ids, pause instead of delete),
threshold ranges, role rules, test sends through the real delivery path
(console email, notifier POST for Slack), evaluate_alerts delivering to
referenced destinations, and the filtered/paged event history.
"""

from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import pytest

from fencepost_control.db import utcnow
from fencepost_control.models import AlertEvent
from fencepost_control.schemas import UsageCounterIn
from fencepost_control.services.alerts import RecordingNotifier, evaluate_alerts
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.usage import upsert_usage
from tests.conftest import add_member, login

HOOK = "https://hooks.slack.com/services/T000/B000/XXXXsecretABCD"


@asynccontextmanager
async def user_client(app, email: str):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        await login(c, app, email)
        yield c


@pytest.fixture
async def ctx(app, client, session_user, site):
    await add_member(client, session_user['org_id'], "viewer@example.com", "member")
    app.state.alert_emailer = ConsoleEmailer()
    async with user_client(app, "viewer@example.com") as member:
        yield {"q": f"?site={site['id']}", "site": site, "owner": client, "member": member}


async def make_dest(ctx, kind="email", target="ops@example.com", label=None):
    resp = await ctx["owner"].post(f"/api/v1/alerts/destinations{ctx['q']}",
                                   json={"kind": kind, "target": target, "label": label})
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_kinds_describe_every_kind_with_its_parameters(client):
    kinds = {k["kind"]: k for k in (await client.get("/api/v1/alerts/kinds")).json()}
    assert set(kinds) == {"new_family", "spike", "block_rate_change", "low_confidence",
                          "weekly_digest", "anomaly", "content_theft"}
    assert kinds["spike"]["threshold"]["default"] == 3.0
    assert kinds["block_rate_change"]["threshold"]["default"] == 2.0
    assert kinds["low_confidence"]["threshold"]["integer"] is True
    assert kinds["new_family"]["threshold"] is None
    assert kinds["anomaly"]["system"] is True and kinds["spike"]["system"] is False
    assert "Monday" in kinds["weekly_digest"]["description"]
    # The numbers behind each description, for the dashboard's own wording.
    assert kinds["spike"]["params"] == {"value": 3.0}
    assert kinds["weekly_digest"]["params"] == {"day": "monday"}
    assert set(kinds["content_theft"]["params"]) == {"hours", "minutes", "families", "prefixes"}
    assert kinds["new_family"]["params"] == {}


# --------------------------------------------------------------------------
# Destinations
# --------------------------------------------------------------------------

async def test_destination_validation_and_masking(ctx):
    q, owner = ctx["q"], ctx["owner"]
    email = await make_dest(ctx, target="  Ops@Example.com ")
    assert email["target"] == "ops@example.com" and email["rules"] == 0
    slack = await make_dest(ctx, "slack", HOOK, "#alerts")
    assert slack["target"] == "hooks.slack.com/services/…ABCD"  # the URL is a secret
    assert slack["label"] == "#alerts"
    listed = (await owner.get(f"/api/v1/alerts/destinations{q}")).json()
    assert [d["id"] for d in listed] == [email["id"], slack["id"]]
    assert all(HOOK not in str(d) for d in listed)

    for target in ("http://hooks.slack.com/services/T/B/x",
                   "https://evil.example.com/services/T/B/x",
                   "https://hooks.slack.com/api/chat.postMessage",
                   "https://hooks.slack.com.evil.com/services/T/B/x"):
        bad = await owner.post(f"/api/v1/alerts/destinations{q}",
                               json={"kind": "slack", "target": target})
        assert bad.status_code == 422, target
    assert (await owner.post(f"/api/v1/alerts/destinations{q}",
                             json={"kind": "email", "target": "nope"})).status_code == 422
    assert (await owner.post(f"/api/v1/alerts/destinations{q}",
                             json={"kind": "sms", "target": HOOK})).status_code == 422
    dup = await owner.post(f"/api/v1/alerts/destinations{q}",
                           json={"kind": "email", "target": "ops@example.com"})
    assert dup.status_code == 409


async def test_destination_toggle_label_and_delete_unlinks_rules(ctx):
    q, owner = ctx["q"], ctx["owner"]
    dest = await make_dest(ctx)
    rule = (await owner.post(f"/api/v1/alerts/rules{q}",
                             json={"kind": "spike", "destinations": [dest["id"]]})).json()
    off = await owner.patch(f"/api/v1/alerts/destinations/{dest['id']}{q}",
                            json={"enabled": False, "label": "On-call"})
    assert off.json()["enabled"] is False and off.json()["label"] == "On-call"
    assert off.json()["rules"] == 1
    assert (await owner.delete(f"/api/v1/alerts/destinations/{dest['id']}{q}")).status_code == 204
    rules = {r["id"]: r for r in (await owner.get(f"/api/v1/alerts/rules{q}")).json()}
    assert rules[rule["id"]]["destinations"] == []


# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------

async def test_rule_crud_for_evaluated_kinds(ctx):
    q, owner = ctx["q"], ctx["owner"]
    dest = await make_dest(ctx)
    created = await owner.post(f"/api/v1/alerts/rules{q}", json={
        "kind": "block_rate_change", "threshold": 2.5, "destinations": [dest["id"]],
    })
    assert created.status_code == 201, created.text
    rule = created.json()
    assert rule["kind"] == "block_rate_change" and rule["thresholdValue"] == 2.5
    assert "2.5×" in rule["threshold"] and rule["system"] is False
    assert rule["destinations"] == [dest["id"]]

    paused = await owner.patch(f"/api/v1/alerts/rules/{rule['id']}{q}", json={"enabled": False})
    assert paused.json()["enabled"] is False
    reset = await owner.patch(f"/api/v1/alerts/rules/{rule['id']}{q}", json={"threshold": None})
    assert reset.json()["thresholdValue"] is None and "2×" in reset.json()["threshold"]

    for bad in ({"kind": "spike", "threshold": 0.5}, {"kind": "spike", "threshold": 500},
                {"kind": "new_family", "threshold": 2}, {"kind": "spike",
                 "destinations": ["dst_missing"]}, {"kind": "bogus"}):
        resp = await owner.post(f"/api/v1/alerts/rules{q}", json=bad)
        assert resp.status_code == 422, bad

    # Deleting removes the rule and its fired events.
    async with owner._transport.app.state.sessionmaker() as s:
        s.add(AlertEvent(rule_id=rule["id"], site_id=ctx["site"]["id"], kind="block_rate",
                         message="m", payload={}))
        await s.commit()
    assert (await owner.delete(f"/api/v1/alerts/rules/{rule['id']}{q}")).status_code == 204
    assert (await owner.get(f"/api/v1/alerts/events{q}")).json() == []
    assert (await owner.delete(f"/api/v1/alerts/rules/{rule['id']}{q}")).status_code == 404


async def test_system_rules_are_listed_paused_never_deleted(ctx):
    q, owner = ctx["q"], ctx["owner"]
    rules = (await owner.get(f"/api/v1/alerts/rules{q}")).json()
    system = {r["kind"]: r for r in rules if r["system"]}
    assert set(system) == {"low_confidence", "weekly_digest", "anomaly", "content_theft"}
    assert all(r["enabled"] and r["id"] == f"sys_{k}" for k, r in system.items())

    paused = await owner.patch(f"/api/v1/alerts/rules/sys_anomaly{q}", json={"enabled": False})
    assert paused.status_code == 200 and paused.json()["id"].startswith("alr_")
    after = {r["kind"]: r for r in (await owner.get(f"/api/v1/alerts/rules{q}")).json()}
    assert after["anomaly"]["enabled"] is False and after["anomaly"]["id"].startswith("alr_")

    assert (await owner.delete(f"/api/v1/alerts/rules/sys_weekly_digest{q}")).status_code == 409
    real = after["anomaly"]["id"]
    assert (await owner.delete(f"/api/v1/alerts/rules/{real}{q}")).status_code == 409
    dup = await owner.post(f"/api/v1/alerts/rules{q}", json={"kind": "anomaly"})
    assert dup.status_code == 409
    dest = await make_dest(ctx)
    assert system["content_theft"]["destinations"] == ["owner"]
    routed = await owner.patch(f"/api/v1/alerts/rules/sys_content_theft{q}",
                               json={"destinations": [dest["id"]]})
    assert routed.status_code == 200 and routed.json()["destinations"] == [dest["id"]]
    both = await owner.patch(f"/api/v1/alerts/rules/sys_content_theft{q}",
                             json={"destinations": ["owner", dest["id"]]})
    assert both.json()["destinations"] == ["owner", dest["id"]]
    nowhere = await owner.patch(f"/api/v1/alerts/rules/sys_content_theft{q}",
                                json={"destinations": []})
    assert nowhere.status_code == 422 and nowhere.json()["code"] == "system_needs_destination"
    not_for_rules = await owner.post(f"/api/v1/alerts/rules{q}",
                                     json={"kind": "spike", "destinations": ["owner"]})
    assert not_for_rules.status_code == 422
    nothresh = await owner.patch(f"/api/v1/alerts/rules/sys_anomaly{q}", json={"threshold": 5})
    assert nothresh.status_code == 422
    lowconf = await owner.patch(f"/api/v1/alerts/rules/sys_low_confidence{q}",
                                json={"threshold": 12.5})
    assert lowconf.status_code == 422 and "whole number" in lowconf.json()["detail"]
    assert (await owner.patch(f"/api/v1/alerts/rules/sys_martian{q}",
                              json={"enabled": False})).status_code == 404


async def test_member_reads_but_cannot_write(ctx):
    q, member = ctx["q"], ctx["member"]
    dest = await make_dest(ctx)
    assert (await member.get(f"/api/v1/alerts/rules{q}")).status_code == 200
    assert (await member.get(f"/api/v1/alerts/destinations{q}")).status_code == 200
    assert (await member.get(f"/api/v1/alerts/events{q}")).status_code == 200
    for method, path, body in (
        ("POST", "/api/v1/alerts/rules", {"kind": "spike"}),
        ("PATCH", "/api/v1/alerts/rules/sys_anomaly", {"enabled": False}),
        ("POST", "/api/v1/alerts/destinations", {"kind": "email", "target": "a@b.co"}),
        ("PATCH", f"/api/v1/alerts/destinations/{dest['id']}", {"enabled": False}),
        ("DELETE", f"/api/v1/alerts/destinations/{dest['id']}", None),
        ("POST", f"/api/v1/alerts/destinations/{dest['id']}/test", None),
    ):
        resp = await member.request(method, path + q, json=body)
        assert resp.status_code == 403, (method, path)


# --------------------------------------------------------------------------
# Test sends + real delivery
# --------------------------------------------------------------------------

async def test_test_send_email_goes_to_the_console_emailer(app, ctx):
    dest = await make_dest(ctx)
    resp = await ctx["owner"].post(f"/api/v1/alerts/destinations/{dest['id']}/test{ctx['q']}")
    assert resp.status_code == 200, resp.text
    assert resp.json()["console"] is True and "console" in resp.json()["note"]
    assert resp.json()["target"] == "ops@example.com"
    sent = app.state.alert_emailer.sent
    assert sent[-1]["to"] == "ops@example.com" and "Test alert" in sent[-1]["body"]


async def test_test_send_slack_posts_through_the_notifier(app, ctx):
    dest = await make_dest(ctx, "slack", HOOK)
    resp = await ctx["owner"].post(f"/api/v1/alerts/destinations/{dest['id']}/test{ctx['q']}")
    assert resp.status_code == 200 and resp.json()["kind"] == "slack"
    assert app.state.notifier.slack[-1]["url"] == HOOK
    assert "Test alert" in app.state.notifier.slack[-1]["text"]


async def test_test_send_failure_is_reported_not_raised(app, ctx):
    class Failing(RecordingNotifier):
        async def notify_slack(self, webhook_url, text, payload=None):
            raise httpx.HTTPStatusError(
                "Slack answered 404", request=httpx.Request("POST", webhook_url),
                response=httpx.Response(404),
            )

    app.state.notifier = Failing()
    dest = await make_dest(ctx, "slack", HOOK)
    resp = await ctx["owner"].post(f"/api/v1/alerts/destinations/{dest['id']}/test{ctx['q']}")
    assert resp.status_code == 502 and "404" in resp.json()["detail"]


async def test_evaluate_alerts_delivers_to_enabled_referenced_destinations(app, ctx):
    q, owner, sid = ctx["q"], ctx["owner"], ctx["site"]["id"]
    email = await make_dest(ctx)
    slack = await make_dest(ctx, "slack", HOOK)
    muted = await make_dest(ctx, target="muted@example.com")
    await owner.patch(f"/api/v1/alerts/destinations/{muted['id']}{q}", json={"enabled": False})
    await owner.post(f"/api/v1/alerts/rules{q}", json={
        "kind": "spike", "threshold": 3, "destinations": [email["id"], slack["id"], muted["id"]],
    })

    now = utcnow().replace(minute=0, second=0, microsecond=0)
    latest = now - timedelta(hours=1)
    emailer, notifier = ConsoleEmailer(), RecordingNotifier()
    async with app.state.sessionmaker() as s:
        counters = [UsageCounterIn(site_id=sid, hour=latest - timedelta(hours=h), decisions=100)
                    for h in range(1, 13)]
        counters.append(UsageCounterIn(site_id=sid, hour=latest, decisions=1000))
        await upsert_usage(s, counters)
        await s.commit()
        fired = await evaluate_alerts(s, emailer, notifier, now)
        await s.commit()

    assert [f.kind for f in fired] == ["spike"]
    assert [m["to"] for m in emailer.sent] == ["ops@example.com"]
    assert [m["url"] for m in notifier.slack] == [HOOK]
    events = (await owner.get(f"/api/v1/alerts/events{q}")).json()
    assert events[0]["kind"] == "spike"
    assert events[0]["delivered"] == [
        "email:ops@example.com", "slack:hooks.slack.com/services/…ABCD"
    ]


async def test_evaluate_alerts_ignores_system_rules(app, ctx):
    await ctx["owner"].patch(f"/api/v1/alerts/rules/sys_anomaly{ctx['q']}",
                             json={"enabled": True})
    async with app.state.sessionmaker() as s:
        fired = await evaluate_alerts(s, ConsoleEmailer(), RecordingNotifier(), utcnow())
    assert fired == []  # and no KeyError on DEFAULT_THRESHOLDS for system kinds


# --------------------------------------------------------------------------
# Events: filters + paging
# --------------------------------------------------------------------------

async def test_event_filters_and_paging(app, ctx):
    q, owner, sid = ctx["q"], ctx["owner"], ctx["site"]["id"]
    rule = (await owner.post(f"/api/v1/alerts/rules{q}", json={"kind": "spike"})).json()
    now = utcnow()
    async with app.state.sessionmaker() as s:
        for i in range(5):
            s.add(AlertEvent(rule_id=rule["id"], site_id=sid, kind="spike", message=f"s{i}",
                             payload={"delivered": ["email:a@b.co"] if i % 2 else [],
                                      "decisions": 100 + i},
                             fired_at=now - timedelta(hours=i)))
        s.add(AlertEvent(rule_id=rule["id"], site_id=sid, kind="block_rate", message="old",
                         payload={}, fired_at=now - timedelta(days=20)))
        await s.commit()

    everything = (await owner.get(f"/api/v1/alerts/events{q}")).json()
    assert [e["message"] for e in everything] == ["s0", "s1", "s2", "s3", "s4", "old"]
    assert everything[-1]["kind"] == "block_rate_change" and everything[0]["ruleId"] == rule["id"]
    # The payload minus delivery labels travels as params for the translated message.
    assert everything[0]["params"] == {"decisions": 100}

    spikes = (await owner.get(f"/api/v1/alerts/events{q}&kind=spike")).json()
    assert len(spikes) == 5
    by_dashboard_name = (await owner.get(f"/api/v1/alerts/events{q}&kind=block_rate_change"))
    assert [e["message"] for e in by_dashboard_name.json()] == ["old"]
    recent = (await owner.get(f"/api/v1/alerts/events{q}&days=7")).json()
    assert "old" not in [e["message"] for e in recent]
    undelivered = (await owner.get(f"/api/v1/alerts/events{q}&undelivered=true")).json()
    assert [e["message"] for e in undelivered] == ["s0", "s2", "s4", "old"]

    page1 = (await owner.get(f"/api/v1/alerts/events{q}&limit=2")).json()
    page2 = (await owner.get(f"/api/v1/alerts/events{q}&limit=2&before={page1[-1]['ts']}")).json()
    assert [e["message"] for e in page1 + page2] == ["s0", "s1", "s2", "s3"]
    assert (await owner.get(f"/api/v1/alerts/events{q}&kind=nope")).status_code == 422
    assert (await owner.get(f"/api/v1/alerts/events{q}&before=yesterday")).status_code == 422


async def test_test_send_failure_never_echoes_the_exception_text(app, ctx):
    class Leaky(RecordingNotifier):
        async def notify_slack(self, webhook_url, text, payload=None):
            raise RuntimeError(f"connect to {webhook_url} failed: internal 10.0.0.5:8123 body")

    app.state.notifier = Leaky()
    dest = await make_dest(ctx, "slack", HOOK)
    resp = await ctx["owner"].post(f"/api/v1/alerts/destinations/{dest['id']}/test{ctx['q']}")
    assert resp.status_code == 502
    assert resp.json()["detail"] == "Delivery failed: internal error"
    assert HOOK not in resp.text and "10.0.0.5" not in resp.text
