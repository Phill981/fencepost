"""Secrets, hashing, signed tokens, sessions, audit helper."""

import hashlib
import hmac
import secrets
import string
from typing import Any

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.models import AuditLog

_ALPHABET = string.ascii_lowercase + string.digits


def random_chars(n: int) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(n))


def new_api_key_secret(key_type: str) -> str:
    """'fp_live_' or 'fp_test_' + 32 random chars."""
    return f"fp_{key_type}_{random_chars(32)}"


def new_mgmt_token_secret() -> str:
    return f"fpm_{random_chars(40)}"


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def magic_link_serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="fencepost.magic-link")


def github_signup_serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="fencepost.github-signup")


def github_state_serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="fencepost.github-state")


def unsubscribe_serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="fencepost.unsubscribe")


def session_serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="fencepost.session")


def mfa_challenge_serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="fencepost.mfa-challenge")


def confirm_serializer(secret_key: str) -> URLSafeTimedSerializer:
    """Confirmation tokens for destructive data operations (services/dataops.py)."""
    return URLSafeTimedSerializer(secret_key, salt="fencepost.confirm")


def new_session_secret() -> str:
    return secrets.token_urlsafe(32)


def csrf_token_for(secret_key: str, session_secret: str) -> str:
    """The CSRF token bound to one session (HMAC, so no server state is needed)."""
    return hmac.new(
        secret_key.encode(), f"csrf:{session_secret}".encode(), hashlib.sha256
    ).hexdigest()


def sign_session(secret_key: str, data: dict[str, Any]) -> str:
    return session_serializer(secret_key).dumps(data)


def read_session(secret_key: str, cookie: str | None, max_age: int) -> dict[str, Any] | None:
    if not cookie:
        return None
    try:
        return session_serializer(secret_key).loads(cookie, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None


def audit(
    session: AsyncSession,
    org_id: str,
    actor: str,
    action: str,
    target: str,
    diff: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditLog(org_id=org_id, actor=actor, action=action, target=target, diff_json=diff or {})
    )
