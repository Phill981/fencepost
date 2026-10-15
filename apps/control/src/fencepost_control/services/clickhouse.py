"""ClickHouse-over-HTTP client + range→window math for the dashboard-compat API.

Queries are parameterized with ClickHouse's native HTTP binding
(``{name:Type}`` placeholders + ``param_name=value`` query params), so no user
input is ever string-interpolated into SQL. The only values formatted into SQL
text are server-derived integers (bucket steps, limits).
"""

from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from fencepost_control.db import utcnow
from fencepost_control.services.telemetry import span


def _from_epoch(epoch: float) -> datetime:
    """Naive-UTC datetime from a unix timestamp (house convention: naive UTC)."""
    return datetime.fromtimestamp(epoch, UTC).replace(tzinfo=None)


def epoch_utc(dt: datetime) -> int:
    """Unix timestamp of a naive-UTC datetime (never interpreted as local time)."""
    return int(dt.replace(tzinfo=UTC).timestamp())


class ClickHouseError(RuntimeError):
    """Raised when ClickHouse is unreachable or returns a non-200 response."""


#: range → (bucket count, bucket step in seconds); mirrors mock.ts `bucketsFor`.
RANGE_BUCKETS: dict[str, tuple[int, int]] = {
    "1h": (12, 5 * 60),
    "24h": (24, 60 * 60),
    "7d": (28, 6 * 60 * 60),
    "30d": (30, 24 * 60 * 60),
}

RANGE_KEYS = tuple(RANGE_BUCKETS)


@dataclass(frozen=True)
class Window:
    """A half-open time window [start, end) split into `count` buckets of `step_s`."""

    start: datetime  # naive UTC, inclusive
    end: datetime  # naive UTC, exclusive
    count: int
    step_s: int

    @property
    def seconds(self) -> int:
        return self.count * self.step_s

    @property
    def days(self) -> float:
        return self.seconds / 86_400

    def bucket_starts(self) -> list[datetime]:
        start = epoch_utc(self.start)
        return [_from_epoch(start + i * self.step_s) for i in range(self.count)]


def window_for(range_key: str, now: datetime | None = None, periods_back: int = 0) -> Window:
    """The bucket-aligned window a range maps to, ending "now".

    The end is rounded up to the next bucket boundary so the newest (partial)
    bucket is included; ``periods_back=1`` is the window immediately before it
    (used for overview deltas and the previous classification series).
    """
    count, step = RANGE_BUCKETS[range_key]
    now = now or utcnow()
    end_epoch = (epoch_utc(now) // step + 1) * step - periods_back * count * step
    return Window(
        start=_from_epoch(end_epoch - count * step),
        end=_from_epoch(end_epoch),
        count=count,
        step_s=step,
    )


def _parse_ch_datetime(value: str) -> datetime:
    """Parse ClickHouse's 'YYYY-MM-DD HH:MM:SS[.fff]' JSON datetimes."""
    value = value.strip()
    fmt = "%Y-%m-%d %H:%M:%S.%f" if "." in value else "%Y-%m-%d %H:%M:%S"
    return datetime.strptime(value, fmt)


def format_ch_datetime(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


class ClickHouse:
    """Minimal async ClickHouse HTTP client (FORMAT JSON, parameterized queries)."""

    def __init__(self, url: str, client: httpx.AsyncClient | None = None, timeout: float = 10.0):
        parsed = httpx.URL(url)
        self._auth = (parsed.username, parsed.password) if parsed.username else None
        self._url = parsed.copy_with(username=None, password=None)
        self._client = client  # injected (tests: MockTransport); else per-call client
        self._timeout = timeout

    async def rows(self, sql: str, params: dict[str, str] | None = None) -> list[dict]:
        """Run `sql` (must end in FORMAT JSON) and return the `data` rows."""
        with span("clickhouse.query", **{"db.statement": sql[:200]}):
            return await self._rows(sql, params)

    async def _rows(self, sql: str, params: dict[str, str] | None = None) -> list[dict]:
        query = {f"param_{k}": v for k, v in (params or {}).items()}
        # UInt64 aggregates must come back as JSON numbers, not strings.
        query["output_format_json_quote_64bit_integers"] = "0"
        try:
            if self._client is not None:
                resp = await self._client.post(
                    self._url, params=query, content=sql, auth=self._auth
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.post(self._url, params=query, content=sql, auth=self._auth)
        except httpx.HTTPError as exc:
            raise ClickHouseError(f"ClickHouse unreachable: {exc}") from exc
        if resp.status_code != 200:
            raise ClickHouseError(f"ClickHouse returned {resp.status_code}: {resp.text[:200]}")
        try:
            return resp.json().get("data", [])
        except ValueError as exc:
            raise ClickHouseError("ClickHouse returned non-JSON body") from exc


parse_ch_datetime = _parse_ch_datetime
