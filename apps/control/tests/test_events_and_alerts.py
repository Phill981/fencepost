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
            "destinations": [{"type": "email", "to": "a@b.c"}],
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
                {"type": "email", "to": "oncall@example.com"},
                {"type": "slack", "url": "https://hooks.slack.local/T000/B000"},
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
    assert emailer.sent[0]["to"] == "oncall@example.com"
    assert notifier.slack[0]["url"].startswith("https://hooks.slack.local/")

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
