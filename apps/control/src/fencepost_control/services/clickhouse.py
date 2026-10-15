"""ClickHouse-over-HTTP client + range→window math for the dashboard-compat API.

Queries are parameterized with ClickHouse's native HTTP binding
(``{name:Type}`` placeholders + ``param_name=value`` query params), so no user
input is ever string-interpolated into SQL. The only values formatted into SQL
text are server-derived integers (bucket steps, limits).

Sampling weights
----------------
The SDKs keep only 1-in-10 plain allows; each events row carries
``sample_rate`` (10 for a kept plain allow, 1 otherwise; infra/clickhouse/
002_referer.sql). Every request-VOLUME aggregate must therefore sum that
weight instead of counting rows. Queries never spell the column out: they use
:func:`weighted` / :func:`weighted_if` (or the raw :data:`WEIGHT` marker),
and :meth:`ClickHouse.rows` substitutes the real expression just before the
query is sent:

* ``sample_rate`` normally (optimistic: no extra round trip);
* ``1`` against a ClickHouse that has not run 002 yet. The first query that
  fails with a missing-``sample_rate`` error is retried once with ``1`` and the
  fallback is remembered per server for :data:`WEIGHT_FALLBACK_TTL_S`, after
  which ``sample_rate`` is tried again (so applying 002 needs no restart).

``sum(1)`` is exactly ``count()``, so the fallback reproduces the old numbers.
Distinct counts (``uniq*``) count identities, not volume, and stay unweighted.

Data regions
------------
Each site's events live only in its data region's ClickHouse
(services/regions.py). Single-site reads use the plain :class:`ClickHouse` of
that region (``api/dashboard._clickhouse``). Reads over a set of sites that
may span regions (portfolio, benchmarks, client reports) go through
:class:`RegionalClickHouse`: services call
``ch.rows_for(site_ids, sql, params_for)``, which a plain client runs once and
a regional client runs once per region with only that region's site ids,
concatenating the rows. Every such query groups by ``site_id``, so the
concatenation is the merge; cross-site totals are summed in Python.
"""

import logging
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from fencepost_control.db import utcnow
from fencepost_control.services.telemetry import span

log = logging.getLogger("fencepost.clickhouse")

#: Placeholder for the per-row sampling weight; never reaches ClickHouse.
WEIGHT = "__fp_sample_weight__"
#: The real column (002_referer.sql) and the pre-002 fallback expression.
WEIGHT_COLUMN = "sample_rate"
WEIGHT_FALLBACK = "1"
#: How long a "column missing" verdict is trusted before re-probing.
WEIGHT_FALLBACK_TTL_S = 300.0

#: server key -> monotonic deadline until which the fallback weight is used.
_weight_fallback_until: dict[str, float] = {}


def weighted() -> str:
    """``sum(<weight>)``: the real request count of the matching rows."""
    return f"sum({WEIGHT})"


def weighted_if(cond: str) -> str:
    """``sumIf(<weight>, cond)``: the real request count where ``cond`` holds."""
    return f"sumIf({WEIGHT}, {cond})"


def reset_weight_probe() -> None:
    """Forget every remembered fallback (tests; a manual migration)."""
    _weight_fallback_until.clear()


def _is_missing_weight_column(body: str) -> bool:
    if WEIGHT_COLUMN not in body:
        return False
    return any(m in body for m in ("UNKNOWN_IDENTIFIER", "Missing columns", "Code: 47."))


def _from_epoch(epoch: float) -> datetime:
    """Naive-UTC datetime from a unix timestamp (house convention: naive UTC)."""
    return datetime.fromtimestamp(epoch, UTC).replace(tzinfo=None)


def epoch_utc(dt: datetime) -> int:
    """Unix timestamp of a naive-UTC datetime (never interpreted as local time)."""
    return int(dt.replace(tzinfo=UTC).timestamp())


class ClickHouseError(RuntimeError):
    """Raised when ClickHouse is unreachable or returns a non-200 response."""

    def __init__(self, message: str, body: str = ""):
        super().__init__(message)
        self.body = body  # full response body (the message keeps 200 chars)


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

    @property
    def _server_key(self) -> str:
        return str(self._url)

    def weight_expr(self) -> str:
        """The expression :data:`WEIGHT` currently resolves to on this server."""
        until = _weight_fallback_until.get(self._server_key)
        if until is not None and time.monotonic() < until:
            return WEIGHT_FALLBACK
        return WEIGHT_COLUMN

    async def rows(self, sql: str, params: dict[str, str] | None = None) -> list[dict]:
        """Run `sql` (must end in FORMAT JSON) and return the `data` rows.

        :data:`WEIGHT` markers are replaced by the sampling weight (see the
        module docstring); a missing ``sample_rate`` column is retried once
        with the ``1`` fallback.
        """
        if WEIGHT not in sql:
            return await self._traced(sql, params)
        expr = self.weight_expr()
        try:
            return await self._traced(sql.replace(WEIGHT, expr), params)
        except ClickHouseError as exc:
            if expr == WEIGHT_FALLBACK or not _is_missing_weight_column(exc.body):
                raise
            log.warning(
                "events.sample_rate missing (run infra/clickhouse/002_referer.sql); "
                "counting rows unweighted for %ss",
                int(WEIGHT_FALLBACK_TTL_S),
            )
            _weight_fallback_until[self._server_key] = time.monotonic() + WEIGHT_FALLBACK_TTL_S
            return await self._traced(sql.replace(WEIGHT, WEIGHT_FALLBACK), params)

    async def rows_for(
        self,
        site_ids: list[str],
        sql: str,
        params_for: Callable[[list[str]], dict[str, str]],
    ) -> list[dict]:
        """Run a site-set query (``site_id IN {sites:...}``) against this one store."""
        return await self.rows(sql, params_for(list(site_ids)))

    async def _traced(self, sql: str, params: dict[str, str] | None) -> list[dict]:
        with span("clickhouse.query", **{"db.statement": sql[:200]}):
            return await self._rows(sql, params)

    async def execute(self, sql: str, params: dict[str, str] | None = None) -> None:
        """Run a statement without a result set (ALTER/DELETE); raises ClickHouseError."""
        with span("clickhouse.query", **{"db.statement": sql[:200]}):
            await self._post(sql, params)

    async def _rows(self, sql: str, params: dict[str, str] | None = None) -> list[dict]:
        resp = await self._post(sql, params)
        try:
            return resp.json().get("data", [])
        except ValueError as exc:
            raise ClickHouseError("ClickHouse returned non-JSON body") from exc

    async def _post(self, sql: str, params: dict[str, str] | None = None) -> httpx.Response:
        # httpx >= 0.28 REPLACES a URL's query string with `params=`, which would
        # silently drop a configured ``?database=...``; carry it over explicitly.
        query = dict(self._url.params)
        query.update({f"param_{k}": v for k, v in (params or {}).items()})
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
            raise ClickHouseError(
                f"ClickHouse returned {resp.status_code}: {resp.text[:200]}", body=resp.text
            )
        return resp


parse_ch_datetime = _parse_ch_datetime


#: site ids → {site id: data region}; sites it does not know are left out.
RegionResolver = Callable[[list[str]], Awaitable[Mapping[str, str]]]


class RegionalClickHouse:
    """One ClickHouse per configured data region, for queries over many sites.

    ``clients`` holds only configured regions. ``resolve`` maps site ids to
    their regions (normally ``Site.data_region`` from Postgres). A site whose
    region has no client is skipped (logged): its rows are simply absent,
    never read from another region's store.
    """

    def __init__(self, clients: Mapping[str, ClickHouse], resolve: RegionResolver):
        self.clients = dict(clients)
        self._resolve = resolve

    def for_region(self, region: str) -> ClickHouse | None:
        return self.clients.get(region)

    async def split(self, site_ids: Iterable[str]) -> list[tuple[str, ClickHouse, list[str]]]:
        """[(region, client, that region's site ids)] in region order."""
        ids = list(dict.fromkeys(site_ids))
        regions = await self._resolve(ids)
        by_region: dict[str, list[str]] = {}
        for sid in ids:
            region = regions.get(sid)
            if region is None:
                continue
            by_region.setdefault(region, []).append(sid)
        out = []
        for region in sorted(by_region):
            client = self.clients.get(region)
            if client is None:
                log.warning(
                    "no ClickHouse configured for region %s; %d site(s) read as empty",
                    region, len(by_region[region]),
                )
                continue
            out.append((region, client, by_region[region]))
        return out

    async def rows_for(
        self,
        site_ids: list[str],
        sql: str,
        params_for: Callable[[list[str]], dict[str, str]],
    ) -> list[dict]:
        """Run a ``GROUP BY site_id`` query per region and concatenate the rows."""
        out: list[dict] = []
        for _region, client, ids in await self.split(site_ids):
            out.extend(await client.rows(sql, params_for(ids)))
        return out

    async def rows(self, sql: str, params: dict[str, str] | None = None) -> list[dict]:
        """A single-site query (``{site:String}``), sent to that site's region.

        Anything else is refused: a query without a site scope has no region.
        """
        site = (params or {}).get("site")
        if not site:
            raise ValueError("RegionalClickHouse.rows needs a {site:String} parameter")
        split = await self.split([site])
        if not split:
            return []
        return await split[0][1].rows(sql, params)


def clients_for(
    urls: Mapping[str, str], client: httpx.AsyncClient | None = None
) -> dict[str, ClickHouse]:
    """region → ClickHouse for every configured URL (see Settings.clickhouse_urls)."""
    return {region: ClickHouse(url, client=client) for region, url in urls.items() if url}
