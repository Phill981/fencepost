"""Resend delivery (mocked HTTP only), notification headers, unsubscribe, dev-link rule."""

import json
import logging

import httpx
import pytest

from fencepost_control import cli
from fencepost_control.api.unsubscribe import unsubscribe_token, unsubscribe_url
from fencepost_control.config import Settings
from fencepost_control.services.emailer import (
    ConsoleEmailer,
    EmailDeliveryError,
    NotificationEmailer,
    ResendEmailer,
    make_alert_emailer,
    make_emailer,
)
from tests.test_signup import _app_with

KEY = "re_test_SECRET_key_value"


class Recorder:
    """A MockTransport handler answering with a scripted list of responses."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        nxt = self.responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    def payload(self, i: int = -1) -> dict:
        return json.loads(self.requests[i].content)


def _resend(recorder: Recorder, **kwargs) -> tuple[ResendEmailer, list[float]]:
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    emailer = ResendEmailer(
        KEY,
        "Fencepost <login@mail.example.com>",
        transport=httpx.MockTransport(recorder),
        sleep=sleep,
        **kwargs,
    )
    return emailer, slept


async def test_sends_text_and_html_with_the_key_and_an_idempotency_key():
    rec = Recorder(httpx.Response(200, json={"id": "em_1"}))
    emailer, slept = _resend(rec, reply_to="help@example.com")
    await emailer.send("ada@example.com", "Hi", "plain", html="<p>html</p>")
    req = rec.requests[0]
    assert str(req.url) == "https://api.resend.com/emails"
    assert req.headers["authorization"] == f"Bearer {KEY}"
    assert req.headers["idempotency-key"].startswith("fp-")
    assert rec.payload() == {
        "from": "Fencepost <login@mail.example.com>",
        "to": ["ada@example.com"],
        "subject": "Hi",
        "text": "plain",
        "html": "<p>html</p>",
        "reply_to": "help@example.com",
    }
    assert slept == []


async def test_retries_429_and_5xx_with_the_same_idempotency_key():
    rec = Recorder(
        httpx.Response(429, headers={"retry-after": "2"}, json={"message": "slow down"}),
        httpx.Response(503, json={"message": "unavailable"}),
        httpx.Response(200, json={"id": "em_2"}),
    )
    emailer, slept = _resend(rec, max_attempts=3)
    await emailer.send("ada@example.com", "Hi", "plain", idempotency_key="digest-2026-W43")
    keys = {r.headers["idempotency-key"] for r in rec.requests}
    assert keys == {"digest-2026-W43"} and len(rec.requests) == 3
    assert slept[0] == 2.0  # Retry-After honoured
    assert 1.0 <= slept[1] <= 1.2  # exponential backoff (0.5 * 2) plus jitter


async def test_transport_errors_are_retried_then_raise():
    rec = Recorder(httpx.ConnectTimeout("t"), httpx.ConnectTimeout("t"), httpx.ConnectTimeout("t"))
    emailer, slept = _resend(rec)
    with pytest.raises(EmailDeliveryError) as err:
        await emailer.send("ada@example.com", "Hi", "plain")
    assert err.value.status is None and len(rec.requests) == 3 and len(slept) == 2


async def test_client_errors_fail_at_once_and_never_log_the_key(caplog):
    rec = Recorder(
        httpx.Response(422, json={"message": f"bad sender (key {KEY})", "name": "validation"})
    )
    emailer, slept = _resend(rec)
    with caplog.at_level(logging.INFO, logger="fencepost.email"):
        with pytest.raises(EmailDeliveryError) as err:
            await emailer.send("ada@example.com", "Hi", "plain")
    assert err.value.status == 422 and len(rec.requests) == 1 and slept == []
    assert KEY not in caplog.text and KEY not in str(err.value)
    assert "bad sender" in caplog.text


def _settings(**kw) -> Settings:
    return Settings(_env_file=None, environment="test", **kw)


def test_factories_pick_resend_only_with_key_and_sender():
    assert isinstance(make_emailer(_settings()), ConsoleEmailer)
    assert isinstance(make_emailer(_settings(email_from="a@example.com")), ConsoleEmailer)
    with_key = make_emailer(_settings(resend_api_key="re_1", email_from="a@example.com"))
    assert isinstance(with_key, ResendEmailer) and with_key.email_from == "a@example.com"
    assert isinstance(
        make_alert_emailer(_settings(resend_api_key="re_1", email_from="a@example.com")),
        ConsoleEmailer,
    )
    alerts = make_alert_emailer(_settings(resend_api_key="re_1", alert_from="n@example.com"))
    assert isinstance(alerts, ResendEmailer) and alerts.email_from == "n@example.com"


async def test_notifications_carry_one_click_unsubscribe_headers():
    rec = Recorder(httpx.Response(200, json={"id": "em_3"}))
    emailer, _ = _resend(rec)
    wrapped = NotificationEmailer(emailer, lambda e: f"https://c.example/email/unsubscribe?t={e}")
    await wrapped.send("ada@example.com", "Digest", "text", html="<p>x</p>")
    headers = rec.payload()["headers"]
    assert headers == {
        "List-Unsubscribe": "<https://c.example/email/unsubscribe?t=ada@example.com>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }


async def test_transactional_mail_never_carries_them(client, app):
    await client.post("/auth/magic-link", json={"email": "a@example.com"})
    assert app.state.emailer.sent[-1]["headers"] == {}


async def test_the_app_wraps_notifications_and_the_link_unsubscribes(client, app):
    console = ConsoleEmailer()
    app.state.alert_emailer.inner = console
    await app.state.alert_emailer.send("ops@example.com", "Alert", "text")
    url = console.sent[-1]["headers"]["List-Unsubscribe"].strip("<>")
    assert url.startswith("http://localhost:8000/email/unsubscribe?token=")
    path = url.split("http://localhost:8000", 1)[1]

    # A person opening it lands on the dashboard page; nothing changes yet.
    opened = await client.get(path, follow_redirects=False)
    assert opened.status_code == 303
    assert opened.headers["location"].startswith("http://localhost:5173/unsubscribe?token=")
    await app.state.alert_emailer.send("ops@example.com", "Alert 2", "text")
    assert len(console.sent) == 2

    # One-click: the provider POSTs the form body, no cookies, no CSRF token.
    done = await client.post(
        path,
        content="List-Unsubscribe=One-Click",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert done.status_code == 200 and done.json() == {"unsubscribed": True}
    await app.state.alert_emailer.send("ops@example.com", "Alert 3", "text")
    assert len(console.sent) == 2  # suppressed


async def test_unsubscribe_tokens_are_checked(client, app):
    bad = await client.post("/email/unsubscribe", json={"token": "forged"})
    assert bad.status_code == 400
    token = unsubscribe_token(app.state.settings, "x@example.com")
    ok = await client.post("/email/unsubscribe", json={"token": token})
    assert ok.status_code == 200
    assert "token=" in unsubscribe_url(app.state.settings, "x@example.com")


async def test_settings_turn_notifications_back_on(client, app, session_user):
    token = unsubscribe_token(app.state.settings, "owner@example.com")
    await client.post("/email/unsubscribe", json={"token": token})
    assert (await client.get("/auth/me")).json()["notification_emails"] is False
    on = await client.patch("/auth/profile", json={"notification_emails": True})
    assert on.json()["notification_emails"] is True


# --- the dev-only sign-in link -------------------------------------------------


async def test_dev_link_only_without_a_resend_key(settings):
    app, engine = await _app_with(
        settings, resend_api_key=KEY, email_from="Fencepost <login@mail.example.com>"
    )
    rec = Recorder(httpx.Response(200, json={"id": "em_4"}))
    app.state.emailer, _ = _resend(rec)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            assert (await c.get("/auth/config")).json()["dev_links"] is False
            resp = await c.post("/auth/magic-link", json={"email": "a@example.com"})
            assert resp.json() == {"sent": True}
            assert rec.payload()["to"] == ["a@example.com"]
            assert "login/verify?token=" in rec.payload()["text"]
    finally:
        await engine.dispose()


async def test_a_failed_delivery_is_a_clear_502(settings):
    app, engine = await _app_with(
        settings, resend_api_key=KEY, email_from="Fencepost <login@mail.example.com>"
    )
    app.state.emailer, _ = _resend(Recorder(*[httpx.Response(500)] * 3))
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            resp = await c.post("/auth/magic-link", json={"email": "a@example.com"})
            assert resp.status_code == 502
            assert resp.json()["detail"]["code"] == "email_failed"
            assert KEY not in resp.text
    finally:
        await engine.dispose()


# --- fencepost-control emails send-test ----------------------------------------


async def test_send_test_uses_the_configured_sender(monkeypatch, capsys):
    rec = Recorder(httpx.Response(200, json={"id": "em_5"}))
    emailer, _ = _resend(rec)
    monkeypatch.setattr(cli, "make_emailer", lambda _s: emailer)
    s = _settings(resend_api_key=KEY, email_from="Fencepost <login@mail.example.com>")
    assert await cli.send_test("me@example.com", False, s) == 0
    assert rec.payload()["subject"] == "Fencepost test email"
    assert rec.payload()["html"].startswith("<!DOCTYPE html>")
    assert "sent transactional test email" in capsys.readouterr().out


async def test_send_test_without_a_key_says_so(capsys):
    assert await cli.send_test("me@example.com", False, _settings()) == 3
    assert "FENCEPOST_RESEND_API_KEY" in capsys.readouterr().err


async def test_send_test_reports_a_refusal(monkeypatch):
    emailer, _ = _resend(Recorder(httpx.Response(403, json={"message": "domain not verified"})))
    monkeypatch.setattr(cli, "make_alert_emailer", lambda _s: emailer)
    s = _settings(resend_api_key=KEY, alert_from="n@example.com")
    assert await cli.send_test("me@example.com", True, s) == 1


async def test_console_emailer_withholds_links_outside_dev(tmp_path, caplog):
    from fencepost_control.services.emailer import make_alert_emailer, make_emailer
    from tests.conftest import production_settings

    prod = production_settings(email_outbox_dir=str(tmp_path / "out"))
    for emailer in (make_emailer(prod), make_alert_emailer(prod)):
        with caplog.at_level("INFO", logger="fencepost.email"):
            await emailer.send("a@example.com", "Sign in", "https://app/login/verify?token=SECRET",
                               html="<a href='?token=SECRET'>x</a>")
        assert "SECRET" not in caplog.text and "withheld" in caplog.text
        assert not (tmp_path / "out").exists()
        caplog.clear()
    unsafe = make_emailer(prod.model_copy(update={"console_emailer_unsafe": True}))
    with caplog.at_level("INFO", logger="fencepost.email"):
        await unsafe.send("a@example.com", "Sign in", "token=SECRET", html="<p>x</p>")
    assert "token=SECRET" in caplog.text
