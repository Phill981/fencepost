"""Secrets, hashing, signed tokens, sessions, audit helper."""

import hashlib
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


def session_serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="fencepost.session")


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
