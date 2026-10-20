"""Minimal S3-compatible object client (AWS Signature V4, whole-object GET/PUT).

Enough for the table publisher against MinIO, Hetzner Object Storage, R2 or AWS
S3 without a heavy SDK. The Go twin is services/decide/internal/tablesync/s3.go.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import quote, urlsplit

import httpx

EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


class S3Error(RuntimeError):
    """A request the store refused (status and a snippet of its answer)."""

    def __init__(self, method: str, key: str, status: int, detail: str = "") -> None:
        super().__init__(f"S3 {method} {key}: HTTP {status} {detail[:200]}".strip())
        self.status = status


def _hmac(key: bytes, data: str) -> bytes:
    return hmac.new(key, data.encode(), hashlib.sha256).digest()


def sign_v4(
    method: str,
    path: str,
    headers: dict[str, str],
    payload_hash: str,
    when: datetime,
    region: str,
    access_key: str,
    secret_key: str,
) -> str:
    """The Authorization header for a request whose signed headers (lower-case
    names) and payload hash are given; ``path`` is already URI-encoded."""
    names = sorted(headers)
    canonical_headers = "".join(f"{k}:{headers[k].strip()}\n" for k in names)
    signed = ";".join(names)
    canonical = "\n".join([method, path or "/", "", canonical_headers, signed, payload_hash])
    date = when.strftime("%Y%m%d")
    scope = f"{date}/{region}/s3/aws4_request"
    to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            when.strftime("%Y%m%dT%H%M%SZ"),
            scope,
            hashlib.sha256(canonical.encode()).hexdigest(),
        ]
    )
    key = _hmac(("AWS4" + secret_key).encode(), date)
    for part in (region, "s3", "aws4_request"):
        key = _hmac(key, part)
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    return (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={signed}, Signature={signature}"
    )


@dataclass
class S3Client:
    endpoint: str
    bucket: str
    access_key: str = ""
    secret_key: str = ""
    region: str = "us-east-1"
    path_style: bool = True
    timeout: float = 30.0
    transport: httpx.AsyncBaseTransport | None = None
    now: Callable[[], datetime] | None = field(default=None, repr=False)

    def _url(self, key: str) -> tuple[str, str, str]:
        parts = urlsplit(self.endpoint.rstrip("/"))
        if not parts.scheme or not parts.netloc:
            raise ValueError(f"bad S3 endpoint {self.endpoint!r}")
        host = parts.netloc
        path = parts.path.rstrip("/")
        encoded_key = quote(key.lstrip("/"), safe="/-_.~")
        if self.path_style:
            path += f"/{self.bucket}" + (f"/{encoded_key}" if encoded_key else "")
        else:
            host = f"{self.bucket}.{host}"
            path += f"/{encoded_key}"
        return f"{parts.scheme}://{host}{path}", host, path

    async def request(
        self, method: str, key: str, body: bytes = b"", headers: dict[str, str] | None = None
    ) -> httpx.Response:
        url, host, path = self._url(key)
        payload = hashlib.sha256(body).hexdigest() if body else EMPTY_SHA256
        when = self.now() if self.now else datetime.now(UTC)
        amz_date = when.strftime("%Y%m%dT%H%M%SZ")
        signed = {"host": host, "x-amz-content-sha256": payload, "x-amz-date": amz_date}
        out = dict(headers or {})
        out["x-amz-date"] = amz_date
        out["x-amz-content-sha256"] = payload
        out["authorization"] = sign_v4(
            method, path, signed, payload, when, self.region, self.access_key, self.secret_key
        )
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            return await client.request(method, url, content=body, headers=out)

    async def put(self, key: str, body: bytes, content_type: str = "application/json") -> None:
        resp = await self.request("PUT", key, body, {"content-type": content_type})
        if resp.status_code // 100 != 2:
            raise S3Error("PUT", key, resp.status_code, resp.text)

    async def get(self, key: str) -> bytes | None:
        """The object, or None when it does not exist."""
        resp = await self.request("GET", key)
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise S3Error("GET", key, resp.status_code, resp.text)
        return resp.content

    async def create_bucket(self) -> None:
        """PUT Bucket; an existing bucket of ours is fine (dev / tests)."""
        resp = await self.request("PUT", "")
        if resp.status_code // 100 != 2 and resp.status_code != 409:
            raise S3Error("PUT", self.bucket, resp.status_code, resp.text)
