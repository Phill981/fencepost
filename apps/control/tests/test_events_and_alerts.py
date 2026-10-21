from datetime import timedelta

from fencepost_control.db import utcnow
from fencepost_control.schemas import UsageCounterIn
from fencepost_control.services.alerts import RecordingNotifier, evaluate_alerts
from fencepost_control.services.emailer import ConsoleEmailer
from fencepost_control.services.usage import upsert_usage


async def test_events_demo_mode_without_clickhouse(client, site):
    resp = await client.get(f"/api/v1/sites/{site['id']}/events", params={"limit": 10})
    assert resp.status_code == 200
    body = resp.json()
    assert body["demo"] is True
    assert len(body["events"]) == 10
    assert {"family", "verdict", "route", "at"} <= set(body["events"][0])


async def test_events_demo_mode_is_deterministic_and_filtered(client, site):
    params = {"family": "gptbot", "verdict": "block", "limit": 5}
    a = (await client.get(f"/api/v1/sites/{site['id']}/events", params=params)).json()
    b = (await client.get(f"/api/v1/sites/{site['id']}/events", params=params)).json()
    assert [e["id"] for e in a["events"]] == [e["id"] for e in b["events"]]
    assert all(e["family"] == "gptbot" and e["verdict"] == "block" for e in a["events"])


async def test_alert_rule_crud(client, site):
    sid = site["id"]
    created = await client.post(
        f"/api/v1/sites/{sid}/alert-rules",
        json={
            "kind": "spike",
            "threshold": 3.0,
            "destinations": [{"type": "email", "to": "owner@example.com"}],
        },
    )
    assert created.status_code == 201
    rule = created.json()

    updated = await client.patch(
        f"/api/v1/sites/{sid}/alert-rules/{rule['id']}", json={"enabled": False}
    )
    assert updated.json()["enabled"] is False

    assert len((await client.get(f"/api/v1/sites/{sid}/alert-rules")).json()) == 1
    assert (
        await client.delete(f"/api/v1/sites/{sid}/alert-rules/{rule['id']}")
    ).status_code == 204


async def test_spike_alert_fires_and_notifies(client, app, site):
    sid = site["id"]
    await client.post(
        f"/api/v1/sites/{sid}/alert-rules",
        json={
            "kind": "spike",
            "threshold": 3.0,
            "destinations": [
                {"type": "email", "to": "owner@example.com"},
                {"type": "slack", "url": "https://hooks.slack.com/services/T000/B000"},
            ],
        },
    )

    now = utcnow().replace(minute=0, second=0, microsecond=0)
    latest = now - timedelta(hours=1)
    emailer = ConsoleEmailer()
    notifier = RecordingNotifier()
    async with app.state.sessionmaker() as s:
        counters = [
            UsageCounterIn(site_id=sid, hour=latest - timedelta(hours=h), decisions=100)
            for h in range(1, 13)
        ]
        counters.append(UsageCounterIn(site_id=sid, hour=latest, decisions=1000))  # 10x spike
        await upsert_usage(s, counters)
        await s.commit()
        fired = await evaluate_alerts(s, emailer, notifier, now)
        await s.commit()

    assert len(fired) == 1
    assert fired[0].kind == "spike"
    assert emailer.sent[0]["to"] == "owner@example.com"
    assert emailer.sent[0]["kind"] == "spike"  # what notification preferences filter on
    assert notifier.slack[0]["url"].startswith("https://hooks.slack.com/services/")

    events = await client.get(f"/api/v1/sites/{sid}/alert-events")
    assert len(events.json()) == 1
    assert "spike" in events.json()[0]["kind"]


async def test_block_rate_alert_fires_on_jump(client, app, site):
    sid = site["id"]
    await client.post(
        f"/api/v1/sites/{sid}/alert-rules", json={"kind": "block_rate", "destinations": []}
    )
    now = utcnow().replace(minute=0, second=0, microsecond=0)
    latest = now - timedelta(hours=1)
    async with app.state.sessionmaker() as s:
        counters = [
            UsageCounterIn(
                site_id=sid, hour=latest - timedelta(hours=h), decisions=1000, blocked=10
            )
            for h in range(1, 13)
        ]
        counters.append(UsageCounterIn(site_id=sid, hour=latest, decisions=1000, blocked=500))
        await upsert_usage(s, counters)
        await s.commit()
        fired = await evaluate_alerts(s, ConsoleEmailer(), RecordingNotifier(), now)
        await s.commit()
    assert [f.kind for f in fired] == ["block_rate"]


async def test_quiet_traffic_fires_nothing(client, app, site):
    sid = site["id"]
    await client.post(f"/api/v1/sites/{sid}/alert-rules", json={"kind": "spike"})
    now = utcnow().replace(minute=0, second=0, microsecond=0)
    latest = now - timedelta(hours=1)
    async with app.state.sessionmaker() as s:
        counters = [
            UsageCounterIn(site_id=sid, hour=latest - timedelta(hours=h), decisions=100)
            for h in range(13)
        ]
        await upsert_usage(s, counters)
        await s.commit()
        fired = await evaluate_alerts(s, ConsoleEmailer(), RecordingNotifier(), now)
    assert fired == []


async def test_events_live_rows_use_the_shared_client(app, client, site):
    """The live branch must honour URL userinfo (basic auth) and the real columns."""
    import httpx

    from tests.chfake import EventStore, event

    now = utcnow()
    gpt = dict(
        site_id=site["id"], request_id="r1", family="openai:gptbot", verified=1, score=90,
        verdict="block", mode="enforce", route="/blog/x", status=403,
        ip_prefix="20.171.206.0/24", ua_hash=42, latency_us=1500,
    )
    store = EventStore([
        event(now - timedelta(minutes=5), **gpt),
        event(now - timedelta(minutes=4), site_id=site["id"], request_id="r2", route="/pricing"),
        event(now - timedelta(minutes=3), site_id="site_other", request_id="r3", verdict="block"),
    ])
    app.state.settings.clickhouse_url = "http://fp:secret@ch:8123/?database=fp"
    app.state.clickhouse_client = httpx.AsyncClient(transport=httpx.MockTransport(store))
    try:
        resp = await client.get(f"/api/v1/sites/{site['id']}/events", params={"limit": 10})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["demo"] is False
        # newest first; the other site is excluded
        assert [e["id"] for e in body["events"]] == ["r2", "r1"]
        gpt = body["events"][1]
        assert gpt["family"] == "openai:gptbot" and gpt["verified"] is True and gpt["score"] == 90
        assert gpt["ip_prefix"] == "20.171.206.0/24" and gpt["ua_hash"] == "42"
        assert gpt["latency_ms"] == 1.5 and gpt["status"] == 403 and gpt["mode"] == "enforce"
        assert "ip" not in gpt and "ua" not in gpt
        # the request carried basic auth, not the userinfo URL
        assert store.queries and all(":secret@" not in q for q in store.queries)
        params = {"family": "openai:gptbot", "verdict": "block"}
        filtered = (await client.get(f"/api/v1/sites/{site['id']}/events", params=params)).json()
        assert [e["id"] for e in filtered["events"]] == ["r1"]
    finally:
        app.state.settings.clickhouse_url = None
        app.state.clickhouse_client = None


# --- management API rule destinations are validated (SSRF / mail relay) -----


async def test_rule_destinations_refuse_internal_urls_and_foreign_email(client, site):
    url = f"/api/v1/sites/{site['id']}/alert-rules"
    bad = [
        {"type": "slack", "url": "http://clickhouse:8123/?query=DROP+TABLE+events"},
        {"type": "slack", "url": "https://169.254.169.254/latest/meta-data/"},
        {"type": "slack", "url": "https://hooks.slack.com.evil.example/services/T/B"},
        {"type": "webhook", "url": "https://example.com/hook"},
        {"type": "email", "to": "victim@elsewhere.example"},
        {"type": "email", "to": "owner@example.com", "url": "http://x"},
        {"destination_id": "dst_not_this_site"},
        "not-an-object",
    ]
    for entry in bad:
        resp = await client.post(url, json={"kind": "spike", "destinations": [entry]})
        assert resp.status_code in (404, 422), (entry, resp.text)
    rule = (await client.post(url, json={"kind": "spike"})).json()
    resp = await client.patch(
        f"{url}/{rule['id']}",
        json={"destinations": [{"type": "slack", "url": "http://10.0.0.1/x"}]},
    )
    assert resp.status_code == 422
    assert resp.json()["code"]  # translated in the dashboard

    ok = await client.post(url, json={"kind": "spike", "destinations": [
        {"type": "slack", "url": "https://hooks.slack.com/services/T/B/x", "locale": "de"},
        {"type": "email", "to": "OWNER@example.com"},
        {"owner": True},
    ]})
    assert ok.status_code == 201, ok.text
    assert ok.json()["destinations"] == [
        {"type": "slack", "url": "https://hooks.slack.com/services/T/B/x", "locale": "de"},
        {"type": "email", "to": "owner@example.com"},
        {"owner": True},
    ]


async def test_notifier_refuses_non_slack_urls_already_stored():
    import httpx
    import pytest

    from fencepost_control.config import Settings
    from fencepost_control.services.alerts import HttpxNotifier, SlackUrlRefused

    seen: list[httpx.Request] = []
    client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: seen.append(r) or httpx.Response(200)))
    notifier = HttpxNotifier(settings=Settings(_env_file=None), client=client)
    for url in (
        "http://clickhouse:8123/?query=SELECT+1",
        "https://169.254.169.254/",
        "https://hooks.slack.com:8443/services/T",
        "https://user@hooks.slack.com/services/T",
        "https://hooks.slack.com.evil.example/services/T",
    ):
        with pytest.raises(SlackUrlRefused):
            await notifier.notify_slack(url, "x")
    assert seen == []
    await notifier.notify_slack("https://hooks.slack.com/services/T/B/x", "ok")
    assert len(seen) == 1


async def test_notifier_client_does_not_follow_redirects_or_use_proxies(monkeypatch):
    import httpx

    from fencepost_control.config import Settings
    from fencepost_control.services import alerts
    from fencepost_control.services.webhooks import GuardedTransport

    made: list[dict] = []

    class Spy(httpx.AsyncClient):
        def __init__(self, **kwargs):
            made.append(kwargs)
            super().__init__(transport=httpx.MockTransport(lambda r: httpx.Response(200)))

    monkeypatch.setattr(alerts.httpx, "AsyncClient", Spy)
    await alerts.HttpxNotifier(settings=Settings(_env_file=None)).notify_slack(
        "https://hooks.slack.com/services/T/B/x", "ok")
    assert made[0]["follow_redirects"] is False and made[0]["trust_env"] is False
    assert isinstance(made[0]["transport"], GuardedTransport)


async def test_stored_inline_email_to_a_non_member_is_not_delivered(app, site):
    from fencepost_control.models import AlertRule
    from fencepost_control.services.alert_config import expand_destinations

    async with app.state.sessionmaker() as s:
        rule = AlertRule(site_id=site["id"], kind="spike", threshold=3.0, destinations=[
            {"type": "email", "to": "victim@elsewhere.example"},
            {"type": "email", "to": "owner@example.com"},
        ])
        s.add(rule)
        await s.flush()
        targets = [d.get("to") for d in await expand_destinations(s, rule)]
    assert targets == ["owner@example.com"]
