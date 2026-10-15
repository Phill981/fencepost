"""Slack alerts: Block Kit message builders, signed button values, request signing.

Two delivery modes share one message shape:

* **Incoming Webhook** (default, no Slack app needed): the "Block" / "Allow"
  buttons are *URL buttons* pointing at ``GET /slack/action?token=…`` — an
  itsdangerous-signed link (7-day expiry) that shows a confirmation page and
  applies the override on POST, through :func:`apply_family_action`.
* **Slack App interactivity** (``FENCEPOST_SLACK_SIGNING_SECRET`` set, or a
  destination with ``"interactive": true``): the buttons carry a signed
  ``value``; Slack POSTs clicks to ``/slack/interactions``, which verifies the
  Slack request signature, then the signed value, then applies the action and
  updates the message via ``response_url``.

Everything here is pure (no I/O) so the shapes are easy to test.
"""

import hashlib
import hmac
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from urllib.parse import quote

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

#: Signed links / button values stay valid this long (same as the email links).
TOKEN_MAX_AGE = 7 * 24 * 3600

#: Slack rejects replays older than this; so do we.
SIGNATURE_MAX_SKEW = 5 * 60

#: Actions a Slack button may apply. Deliberately narrower than OVERRIDE_ACTIONS.
SLACK_ACTIONS = ("block", "allow")

ACTION_ID_PREFIX = "fencepost_"
ACTIONS_BLOCK_ID = "fencepost_actions"

_LINK_SALT = "fencepost.slack-link"
_VALUE_SALT = "fencepost.slack-interaction"

ButtonMode = Literal["url", "interactive"]


# --------------------------------------------------------------------------
# Alert model
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class SlackAlert:
    """What an alert needs to become a Slack message."""

    site_id: str
    site_name: str
    title: str
    summary: str
    family: str | None = None
    route: str | None = None
    counts: dict[str, Any] = field(default_factory=dict)
    dashboard_link: str | None = None
    fired_at: datetime | None = None


def overridable_family(family: str | None) -> bool:
    fam = (family or "").strip().lower()
    return bool(fam) and fam != "unknown" and not fam.startswith(("spoofed:", "raw:"))


# --------------------------------------------------------------------------
# Signed tokens (URL-button links and interactive button values)
# --------------------------------------------------------------------------

def _serializer(secret_key: str, salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt=salt)


def _sign(secret_key: str, salt: str, site_id: str, family: str, action: str) -> str:
    if action not in SLACK_ACTIONS:
        raise ValueError(f"action must be one of {SLACK_ACTIONS}, got {action!r}")
    data = {"site": site_id, "family": family, "action": action}
    return _serializer(secret_key, salt).dumps(data)


def _read(secret_key: str, salt: str, token: str, max_age: int) -> dict[str, str] | None:
    try:
        data = _serializer(secret_key, salt).loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict):
        return None
    if not all(isinstance(data.get(k), str) and data.get(k) for k in ("site", "family", "action")):
        return None
    if data["action"] not in SLACK_ACTIONS:
        return None
    return {"site": data["site"], "family": data["family"], "action": data["action"]}


def sign_link_token(secret_key: str, site_id: str, family: str, action: str) -> str:
    return _sign(secret_key, _LINK_SALT, site_id, family, action)


def read_link_token(
    secret_key: str, token: str, max_age: int = TOKEN_MAX_AGE
) -> dict[str, str] | None:
    """The link payload, or None when tampered with / expired / malformed."""
    return _read(secret_key, _LINK_SALT, token, max_age)


def sign_button_value(secret_key: str, site_id: str, family: str, action: str) -> str:
    return _sign(secret_key, _VALUE_SALT, site_id, family, action)


def read_button_value(
    secret_key: str, value: str, max_age: int = TOKEN_MAX_AGE
) -> dict[str, str] | None:
    return _read(secret_key, _VALUE_SALT, value, max_age)


def action_link(base_url: str, token: str) -> str:
    return f"{base_url.rstrip('/')}/slack/action?token={quote(token)}"


# --------------------------------------------------------------------------
# Block Kit
# --------------------------------------------------------------------------

def escape_mrkdwn(text: str) -> str:
    """Slack's three mandatory escapes for mrkdwn / plain text."""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _field_label(key: str) -> str:
    return key.replace("_", " ").capitalize()


def fallback_text(alert: SlackAlert) -> str:
    """Plain-text ``text`` (notifications, screen readers, old clients)."""
    title = alert.title.removeprefix("Fencepost: ")
    parts = [f"[Fencepost] {title} on {alert.site_name}: {alert.summary}"]
    if alert.dashboard_link:
        parts.append(f"Open in Fencepost: {alert.dashboard_link}")
    return " — ".join(parts)


def build_alert_message(
    alert: SlackAlert,
    *,
    mode: ButtonMode = "url",
    block_ref: str | None = None,
    allow_ref: str | None = None,
) -> dict[str, Any]:
    """The Block Kit payload for one alert.

    ``block_ref`` / ``allow_ref`` are URLs (``mode="url"``) or signed button
    values (``mode="interactive"``). Block/Allow buttons only appear when the
    alert carries an overridable family *and* both refs are given.
    """
    fields: list[dict[str, str]] = []
    if alert.family:
        fields.append({"type": "mrkdwn", "text": f"*Family*\n`{escape_mrkdwn(alert.family)}`"})
    if alert.route:
        fields.append({"type": "mrkdwn", "text": f"*Route*\n`{escape_mrkdwn(alert.route)}`"})
    for key, value in alert.counts.items():
        if len(fields) >= 10:  # Slack's per-section limit
            break
        shown = f"{value:,}" if isinstance(value, int) else str(value)
        label = escape_mrkdwn(_field_label(key))
        fields.append({"type": "mrkdwn", "text": f"*{label}*\n{escape_mrkdwn(shown)}"})

    section: dict[str, Any] = {
        "type": "section",
        "text": {"type": "mrkdwn", "text": _clip(escape_mrkdwn(alert.summary), 3000)},
    }
    if fields:
        section["fields"] = fields

    when = (alert.fired_at.strftime("%Y-%m-%d %H:%M UTC") if alert.fired_at else "just now")
    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": _clip(alert.title, 150), "emoji": True},
        },
        section,
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Site *{escape_mrkdwn(alert.site_name)}* · "
                    f"`{escape_mrkdwn(alert.site_id)}` · {when}",
                }
            ],
        },
    ]

    buttons: list[dict[str, Any]] = []
    if overridable_family(alert.family) and block_ref and allow_ref:
        fam = alert.family or ""
        for action, ref in (("block", block_ref), ("allow", allow_ref)):
            button: dict[str, Any] = {
                "type": "button",
                "action_id": f"{ACTION_ID_PREFIX}{action}",
                "text": {
                    "type": "plain_text",
                    "text": _clip(f"{action.capitalize()} {fam}", 75),
                    "emoji": True,
                },
            }
            if action == "block":
                button["style"] = "danger"
            if mode == "url":
                button["url"] = ref
            else:
                button["value"] = ref
            buttons.append(button)
    if alert.dashboard_link:
        buttons.append(
            {
                "type": "button",
                "action_id": f"{ACTION_ID_PREFIX}open",
                "text": {"type": "plain_text", "text": "Open in Fencepost", "emoji": True},
                "url": alert.dashboard_link,
            }
        )
    if buttons:
        blocks.append({"type": "actions", "block_id": ACTIONS_BLOCK_ID, "elements": buttons})

    return {"text": fallback_text(alert), "blocks": blocks}


def compose_alert_payload(
    alert: SlackAlert, *, secret_key: str, base_url: str, interactive: bool
) -> dict[str, Any]:
    """Sign the per-alert refs for the chosen mode and build the message."""
    if not overridable_family(alert.family):
        return build_alert_message(alert)
    fam = alert.family or ""
    if interactive:
        return build_alert_message(
            alert,
            mode="interactive",
            block_ref=sign_button_value(secret_key, alert.site_id, fam, "block"),
            allow_ref=sign_button_value(secret_key, alert.site_id, fam, "allow"),
        )
    return build_alert_message(
        alert,
        mode="url",
        block_ref=action_link(base_url, sign_link_token(secret_key, alert.site_id, fam, "block")),
        allow_ref=action_link(base_url, sign_link_token(secret_key, alert.site_id, fam, "allow")),
    )


def result_message(
    original_blocks: list[dict[str, Any]] | None, outcome: str
) -> dict[str, Any]:
    """The replacement message after a click: original content, buttons gone, outcome line."""
    kept = [b for b in (original_blocks or []) if b.get("type") != "actions"]
    kept.append({"type": "section", "text": {"type": "mrkdwn", "text": outcome}})
    return {"replace_original": True, "text": outcome, "blocks": kept}


# --------------------------------------------------------------------------
# Slack request signing (https://api.slack.com/authentication/verifying-requests-from-slack)
# --------------------------------------------------------------------------

def slack_signature(secret: str, timestamp: str, body: bytes) -> str:
    base = b"v0:" + timestamp.encode() + b":" + body
    return "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()


def verify_slack_signature(
    secret: str,
    timestamp: str | None,
    body: bytes,
    signature: str | None,
    now: float | None = None,
    max_skew: int = SIGNATURE_MAX_SKEW,
) -> bool:
    """True only for a fresh request signed with ``secret``. Constant-time compare."""
    if not secret or not timestamp or not signature:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    current = time.time() if now is None else now
    if abs(current - ts) > max_skew:
        return False
    expected = slack_signature(secret, timestamp, body)
    return hmac.compare_digest(expected.encode(), signature.encode())
