"""Thin async client for the control plane's dashboard-compat API (/api/v1).

Every failure is mapped to :class:`FencepostApiError` with a message written for
an assistant to relay — never a stack trace.
"""

from typing import Any

import httpx

from fencepost_mcp.config import Config

API_PREFIX = "/api/v1"


class FencepostApiError(Exception):
    """A control-plane call failed; ``str(exc)`` is safe to show to the user."""

    def __init__(self, message: str, status: int | None = None, detail: Any = None):
        super().__init__(message)
        self.status = status
        self.detail = detail


def _detail(response: httpx.Response) -> Any:
    try:
        body = response.json()
    except ValueError:
        return response.text[:200].strip() or None
    if isinstance(body, dict) and "detail" in body:
        return body["detail"]
    return body


def _detail_text(detail: Any) -> str:
    if detail is None:
        return ""
    if isinstance(detail, dict) and "errors" in detail:
        return "; ".join(str(e)[:300] for e in detail["errors"])
    if isinstance(detail, list):  # FastAPI validation errors
        parts = []
        for err in detail[:5]:
            if isinstance(err, dict):
                loc = ".".join(str(p) for p in err.get("loc", []) if p != "body")
                parts.append(f"{loc}: {err.get('msg', err)}" if loc else str(err.get("msg", err)))
            else:
                parts.append(str(err))
        return "; ".join(parts)
    return str(detail)[:300]


class FencepostApi:
    def __init__(self, config: Config, transport: httpx.AsyncBaseTransport | None = None):
        self.config = config
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        headers = {"Accept": "application/json", "User-Agent": "fencepost-mcp/0.1"}
        if self.config.token:
            headers["Authorization"] = f"Bearer {self.config.token}"
        return httpx.AsyncClient(
            base_url=self.config.api_url,
            headers=headers,
            timeout=httpx.Timeout(self.config.timeout, connect=min(5.0, self.config.timeout)),
            transport=self._transport,
        )

    def _params(self, params: dict[str, Any] | None) -> dict[str, Any]:
        out = {k: v for k, v in (params or {}).items() if v is not None}
        if self.config.site:
            out.setdefault("site", self.config.site)
        return out

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return await self.request("GET", path, params=params)

    async def post(self, path: str, body: dict[str, Any]) -> Any:
        return await self.request("POST", path, json=body)

    async def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{API_PREFIX}{path}"
        base = self.config.api_url
        try:
            async with self._client() as client:
                response = await client.request(method, url, params=self._params(params), json=json)
        except httpx.TimeoutException:
            raise FencepostApiError(
                f"Control plane at {base} timed out after {self.config.timeout:g}s "
                f"({method} {url}). Is it overloaded or behind a slow network?"
            ) from None
        except httpx.TransportError as exc:
            raise FencepostApiError(
                f"Control plane unreachable at {base} ({type(exc).__name__}). "
                "Check FENCEPOST_API_URL and that the control plane is running."
            ) from None
        return self._handle(method, url, response)

    def _handle(self, method: str, url: str, response: httpx.Response) -> Any:
        status = response.status_code
        if status < 400:
            try:
                return response.json()
            except ValueError:
                raise FencepostApiError(
                    f"Control plane returned non-JSON for {method} {url} (HTTP {status}). "
                    "Is FENCEPOST_API_URL pointing at the control plane, not the dashboard?",
                    status,
                ) from None
        detail = _detail(response)
        text = _detail_text(detail)
        if status == 401:
            if self.config.token:
                msg = (
                    "401 — the control plane rejected FENCEPOST_TOKEN. Create a new "
                    "management token (dashboard Settings → API tokens, or "
                    "POST /api/v1/orgs/{org_id}/tokens) and update the env var."
                )
            else:
                msg = (
                    "401 — set FENCEPOST_TOKEN to a Fencepost management token "
                    "(dashboard Settings → API tokens, or POST /api/v1/orgs/{org_id}/tokens). "
                    "Only lab instances run with FENCEPOST_OPEN_DASHBOARD=1 work without one."
                )
        elif status == 403:
            msg = f"403 — not allowed: {text or 'forbidden'}. Check the token's org and FENCEPOST_SITE."
        elif status == 404:
            msg = f"404 — {text or 'not found'} ({method} {url})."
            if "site" in (text or "").lower():
                msg += " Set FENCEPOST_SITE to a site id from the `sites` list, or create a site."
        elif status == 422:
            msg = f"422 — the control plane rejected the request: {text or 'validation failed'}"
        elif status >= 500:
            msg = (
                f"Control plane error {status} on {method} {url}"
                + (f": {text}" if text else "")
                + ". Check the control-plane logs."
            )
        else:
            msg = f"HTTP {status} on {method} {url}" + (f": {text}" if text else "")
        raise FencepostApiError(msg, status, detail)
