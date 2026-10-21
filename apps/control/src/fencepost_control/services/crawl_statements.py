"""Pay-per-crawl stage 0: monthly statements per crawler operator, with receipts.

NOTHING IS SETTLED. A statement records what a site WOULD bill one crawler
operator for one calendar month (UTC) under its pay-per-crawl prices: a
negotiation basis and evidence for the site owner's own invoice. Fencepost's
commission (services/plans.PAY_PER_CRAWL_COMMISSION_PCT) is shown as an
informational line that would apply once settlement is live.

Source of truth
---------------
The append-only ClickHouse ``crawl_ledger`` table decide writes, one row per
charge decision (infra/clickhouse/004_crawl_ledger.sql, 007_crawl_receipts.sql),
read from the site's own data region only. Statements are aggregated at read
time; nothing is copied into Postgres. The ledger already lives where the
site's traffic data must live (its region), is append-only and kept 400 days,
and is written off the request path by decide; a Postgres copy would move
per-request records out of the region and could drift from the rows the
crawler-receipt headers point at. A frozen month snapshot belongs to stage 1,
when statements become invoices.

Billable
--------
A row is billable only when ``outcome = 'charged' AND verified = 1 AND
signed = 1`` with a receipt id: the crawler declared a sufficient
crawler-max-price / crawler-exact-price, enforcement let it through with
``crawler-charged`` and ``crawler-receipt``, and its identity was proven by a
Web Bot Auth signature. Everything else is reported separately and never
billed: charged but unsigned (published IP range only), unverified or spoofed
identities, HTTP 402s the crawler did not accept, and monitor-mode
would-charges.

Amounts are integer micro-dollars throughout; request counts are
sample-weighted like every other count (ledger rows are written unsampled).
"""

import base64
import calendar
import csv
import hashlib
import io
import re
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from fencepost_control.services.clickhouse import (
    ClickHouse,
    ClickHouseError,
    format_ch_datetime,
    parse_ch_datetime,
    weighted,
)
from fencepost_control.services.dashboard_stats import Catalog, _lookup
from fencepost_control.services.plans import PAY_PER_CRAWL_COMMISSION_PCT

LEDGER_TABLE = "crawl_ledger"
CURRENCY = "USD"
#: Months a statement can be asked for (the ledger keeps 400 days).
STATEMENT_MONTHS = 12
#: Receipts per page on the dashboard's statement detail.
DEFAULT_PAGE = 100
MAX_PAGE = 500
#: Receipts fetched per ClickHouse round trip while streaming an export.
EXPORT_PAGE = 50_000
#: Receipts printed in the PDF; the CSV always carries all of them.
PDF_RECEIPTS = 1_000

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])\Z")
OPERATOR_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}\Z")

BILLABLE = "outcome = 'charged' AND verified = 1 AND signed = 1 AND receipt_id != ''"
_WHERE = "site_id = {site:String} AND ts >= {from:DateTime} AND ts < {to:DateTime}"

#: The CSV header. Stable: append new columns at the end, never reorder.
CSV_COLUMNS = (
    "receipt_id", "timestamp_utc", "operator", "family", "crawler", "path",
    "price", "currency", "site_id", "verified", "signed",
)

MISSING_COLUMNS_NOTE = (
    "The crawl_ledger table has no receipt columns yet: apply "
    "infra/clickhouse/007_crawl_receipts.sql."
)


class StatementParamError(ValueError):
    """A month or operator the API must answer with 422."""


class StatementUnavailable(RuntimeError):
    """ClickHouse is configured but could not answer (the API answers 503)."""


# --------------------------------------------------------------------------
# Months
# --------------------------------------------------------------------------

def month_key(dt: datetime) -> str:
    return f"{dt.year:04d}-{dt.month:02d}"


def recent_months(now: datetime, n: int = STATEMENT_MONTHS) -> list[str]:
    """The current month and the n-1 before it, newest first."""
    y, m = now.year, now.month
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def month_window(month: str) -> tuple[datetime, datetime]:
    """[first instant, first instant of the next month) in naive UTC."""
    y, m = int(month[:4]), int(month[5:7])
    start = datetime(y, m, 1)
    days = calendar.monthrange(y, m)[1]
    return start, start + timedelta(days=days)


def check_month(month: str, now: datetime) -> str:
    if not MONTH_RE.match(month or ""):
        raise StatementParamError("month must be YYYY-MM")
    if month not in recent_months(now):
        raise StatementParamError(
            f"statements cover the last {STATEMENT_MONTHS} months (the current one included)"
        )
    return month


def check_operator(operator: str) -> str:
    if not OPERATOR_RE.match(operator or ""):
        raise StatementParamError("unknown operator")
    return operator


def _params(site_id: str, month: str) -> dict[str, str]:
    start, end = month_window(month)
    return {"site": site_id, "from": format_ch_datetime(start), "to": format_ch_datetime(end)}


# --------------------------------------------------------------------------
# Pure builders
# --------------------------------------------------------------------------

def usd(micros: int) -> float:
    return round(micros / 1e6, 6)


def commission_micros(gross: int) -> int:
    """Fencepost's informational share, rounded down to the micro-dollar."""
    return gross * PAY_PER_CRAWL_COMMISSION_PCT // 100


def operator_of(family: str) -> str:
    """The billing operator of a family id: "openai:gptbot" → "openai".

    A spoofed family ("spoofed:openai:gptbot") names the operator it claimed.
    """
    fam = (family or "").lower()
    if fam.startswith("spoofed:"):
        fam = fam[len("spoofed:"):]
    return fam.split(":", 1)[0] if ":" in fam else (fam or "unknown")


def _family_name(catalog: Catalog, family: str) -> str:
    entry = _lookup(catalog, family.removeprefix("spoofed:"))
    if entry:
        return entry.name
    return family.rsplit(":", 1)[-1] or family


def _operator_name(catalog: Catalog, family: str, operator: str) -> str:
    entry = _lookup(catalog, family.removeprefix("spoofed:"))
    if entry and entry.operator:
        return entry.operator
    return operator


def _money(micros: int) -> dict[str, Any]:
    return {"micros": micros, "usd": usd(micros)}


def build_statements(
    rows: Iterable[dict[str, Any]],
    catalog: Catalog,
    month: str,
    now: datetime,
    demo: bool = False,
) -> dict[str, Any]:
    """Pivot (family, outcome, verified, signed, price_micros, requests) rows."""
    ops: dict[str, dict[str, Any]] = {}
    unverified: dict[str, dict[str, Any]] = {}
    unsigned_total = {"requests": 0, "micros": 0}

    def op_entry(family: str) -> dict[str, Any]:
        key = operator_of(family)
        op = ops.get(key)
        if op is None:
            op = ops[key] = {
                "operator": key,
                "name": _operator_name(catalog, family, key),
                "requests": 0,
                "gross": 0,
                "lines": {},
                "unsigned": {"requests": 0, "micros": 0},
                "declined402": 0,
                "wouldCharge": 0,
                "unverified": 0,
            }
        return op

    for row in rows:
        family = str(row.get("family") or "unknown")
        outcome = str(row.get("outcome") or "")
        n = int(float(row.get("requests") or 0))
        price = int(float(row.get("price_micros") or 0))
        verified = int(float(row.get("verified") or 0)) == 1
        signed = int(float(row.get("signed") or 0)) == 1
        if not n:
            continue
        if outcome == "unverified" or not verified:
            u = unverified.setdefault(family, {
                "family": family, "name": _family_name(catalog, family),
                "operator": operator_of(family), "requests": 0,
            })
            u["requests"] += n
            continue
        op = op_entry(family)
        if outcome == "charged" and signed:
            line = op["lines"].setdefault((family, price), {
                "family": family, "name": _family_name(catalog, family),
                "priceMicros": price, "priceUsd": usd(price), "requests": 0,
            })
            line["requests"] += n
            op["requests"] += n
            op["gross"] += n * price
        elif outcome == "charged":
            op["unsigned"]["requests"] += n
            op["unsigned"]["micros"] += n * price
            unsigned_total["requests"] += n
            unsigned_total["micros"] += n * price
        elif outcome == "payment_required":
            op["declined402"] += n
        elif outcome == "would_charge":
            op["wouldCharge"] += n

    # Unverified claims are listed under the operator they named, when that
    # operator also sent verified traffic; they are never billable.
    for u in unverified.values():
        if u["operator"] in ops:
            ops[u["operator"]]["unverified"] += u["requests"]

    operators = []
    for op in ops.values():
        lines = sorted(op.pop("lines").values(),
                       key=lambda li: (-li["requests"] * li["priceMicros"], li["family"]))
        for li in lines:
            li["amount"] = _money(li["requests"] * li["priceMicros"])
        gross = op.pop("gross")
        commission = commission_micros(gross)
        unsigned = op.pop("unsigned")
        operators.append({
            **op,
            "lines": lines,
            "gross": _money(gross),
            "commission": _money(commission),
            "net": _money(gross - commission),
            "unsigned": {"requests": unsigned["requests"], **_money(unsigned["micros"])},
        })
    operators.sort(key=lambda o: (-o["gross"]["micros"], -o["requests"], o["operator"]))

    gross_total = sum(o["gross"]["micros"] for o in operators)
    commission_total = sum(o["commission"]["micros"] for o in operators)
    start, end = month_window(month)
    out: dict[str, Any] = {
        "month": month,
        "from": start.isoformat() + "Z",
        "to": end.isoformat() + "Z",
        "inProgress": month == month_key(now),
        "months": recent_months(now),
        "currency": CURRENCY,
        "beta": True,
        "settlement": "not_live",
        "commissionPct": PAY_PER_CRAWL_COMMISSION_PCT,
        "operators": operators,
        "notBillable": {
            "unsigned": {
                "requests": unsigned_total["requests"], **_money(unsigned_total["micros"]),
            },
            "unverified": sorted(unverified.values(),
                                 key=lambda u: (-u["requests"], u["family"])),
            "declined402": sum(o["declined402"] for o in operators),
            "wouldCharge": sum(o["wouldCharge"] for o in operators),
        },
        "totals": {
            "requests": sum(o["requests"] for o in operators),
            "gross": _money(gross_total),
            "commission": _money(commission_total),
            "net": _money(gross_total - commission_total),
            "operators": sum(1 for o in operators if o["requests"]),
        },
    }
    if demo:
        out["demo"] = True
    return out


def find_operator(statements: dict[str, Any], operator: str) -> dict[str, Any] | None:
    return next((o for o in statements["operators"] if o["operator"] == operator), None)


def receipt_row(row: dict[str, Any], catalog: Catalog) -> dict[str, Any]:
    family = str(row.get("family") or "")
    ts = row.get("ts")
    if isinstance(ts, str):
        ts = parse_ch_datetime(ts)
    price = int(float(row.get("price_micros") or 0))
    return {
        "receipt": str(row.get("receipt_id") or ""),
        "ts": ts.isoformat(timespec="milliseconds") + "Z",
        "family": family,
        "name": _family_name(catalog, family),
        "path": str(row.get("route") or "/"),
        "priceMicros": price,
        "priceUsd": usd(price),
        "currency": str(row.get("currency") or CURRENCY),
    }


# --------------------------------------------------------------------------
# ClickHouse
# --------------------------------------------------------------------------

def _missing_columns(exc: ClickHouseError) -> bool:
    body = exc.body or str(exc)
    return any(c in body for c in ("signed", "receipt_id")) and (
        "UNKNOWN_IDENTIFIER" in body or "Missing columns" in body or "Code: 47." in body
    )


async def _rows(ch: ClickHouse, sql: str, params: dict[str, str]) -> list[dict]:
    try:
        return await ch.rows(sql, params)
    except ClickHouseError as exc:
        if _missing_columns(exc):
            raise StatementUnavailable(MISSING_COLUMNS_NOTE) from exc
        raise StatementUnavailable("the ledger store did not answer") from exc
    except Exception as exc:
        raise StatementUnavailable("the ledger store did not answer") from exc


async def statement_rows(ch: ClickHouse, site_id: str, month: str) -> list[dict]:
    sql = (
        "SELECT family, outcome, verified, signed, price_micros, "
        f"{weighted()} AS requests "
        f"FROM {LEDGER_TABLE} WHERE {_WHERE} "
        "GROUP BY family, outcome, verified, signed, price_micros FORMAT JSON"
    )
    return await _rows(ch, sql, _params(site_id, month))


def _operator_filter() -> str:
    return "startsWith(family, {op_prefix:String})"


async def receipts_page(
    ch: ClickHouse, site_id: str, month: str, operator: str, offset: int, limit: int
) -> list[dict]:
    sql = (
        "SELECT receipt_id, ts, family, route, price_micros, currency "
        f"FROM {LEDGER_TABLE} WHERE {_WHERE} AND {BILLABLE} AND {_operator_filter()} "
        f"ORDER BY ts, receipt_id LIMIT {int(limit)} OFFSET {int(offset)} FORMAT JSON"
    )
    return await _rows(ch, sql, {**_params(site_id, month), "op_prefix": operator + ":"})


async def iter_receipts(
    ch: ClickHouse, site_id: str, month: str, operator: str, page: int | None = None
) -> AsyncIterator[dict]:
    """Every billable receipt of the operator's month, oldest first (keyset pages)."""
    page = page or EXPORT_PAGE
    after: tuple[str, str] | None = None
    base = {**_params(site_id, month), "op_prefix": operator + ":"}
    while True:
        keyset = ""
        params = dict(base)
        if after is not None:
            keyset = " AND (ts, receipt_id) > ({after_ts:DateTime64(3)}, {after_id:String})"
            params["after_ts"], params["after_id"] = after
        sql = (
            "SELECT receipt_id, ts, family, route, price_micros, currency "
            f"FROM {LEDGER_TABLE} WHERE {_WHERE} AND {BILLABLE} AND {_operator_filter()}{keyset} "
            f"ORDER BY ts, receipt_id LIMIT {int(page)} FORMAT JSON"
        )
        rows = await _rows(ch, sql, params)
        for row in rows:
            yield row
        if len(rows) < page:
            return
        last = rows[-1]
        after = (str(last["ts"]), str(last["receipt_id"]))


# --------------------------------------------------------------------------
# Demo (no ClickHouse configured: dev, tests, the lab without the stack)
# --------------------------------------------------------------------------

#: (family, outcome, verified, signed, price_micros, requests per month)
_DEMO_ROWS: tuple[tuple[str, str, int, int, int, int], ...] = (
    ("openai:chatgpt-user", "charged", 1, 1, 2_000, 41_200),
    ("openai:gptbot", "charged", 1, 0, 2_000, 18_400),
    ("openai:gptbot", "payment_required", 1, 0, 2_000, 9_100),
    ("anthropic:claude-user", "charged", 1, 1, 2_000, 6_350),
    ("anthropic:claude-user", "charged", 1, 1, 5_000, 820),
    ("anthropic:claudebot", "charged", 1, 0, 2_000, 12_800),
    ("perplexity:perplexity-user", "would_charge", 1, 0, 1_000, 3_100),
    ("spoofed:openai:gptbot", "unverified", 0, 0, 2_000, 2_900),
)


def demo_rows() -> list[dict[str, Any]]:
    return [
        {"family": f, "outcome": o, "verified": v, "signed": s, "price_micros": p, "requests": n}
        for f, o, v, s, p, n in _DEMO_ROWS
    ]


def _demo_billable(operator: str) -> list[tuple[str, int, int]]:
    return [
        (f, p, n) for f, o, v, s, p, n in _DEMO_ROWS
        if o == "charged" and v and s and operator_of(f) == operator
    ]


def _demo_receipt_id(site_id: str, month: str, family: str, price: int, i: int) -> str:
    digest = hashlib.sha256(f"demo:{site_id}:{month}:{family}:{price}:{i}".encode()).digest()
    return "fpr_" + base64.b32encode(digest[:15]).decode().lower()


def demo_receipts(
    site_id: str, month: str, operator: str, offset: int = 0, limit: int | None = None
) -> list[dict[str, Any]]:
    """Deterministic receipts spread evenly over the month, ordered by time.

    Each billable line's receipts are spaced across the month; the lines are
    interleaved by timestamp exactly like a real ledger would be.
    """
    start, end = month_window(month)
    span_ms = int((end - start).total_seconds() * 1000)
    lines = _demo_billable(operator)
    total = sum(n for _, _, n in lines)
    stop = total if limit is None else min(total, offset + limit)
    if offset >= stop:
        return []
    # Merge-by-time of evenly spaced series: the k-th receipt of a line with
    # n receipts sits at (k + 0.5) / n of the month.
    events: list[tuple[int, str, str, int, int]] = []
    for family, price, n in lines:
        for k in range(n):
            ms = int((k + 0.5) * span_ms / n)
            rid = _demo_receipt_id(site_id, month, family, price, k)
            events.append((ms, family, rid, price, k))
    events.sort(key=lambda e: (e[0], e[2]))
    out = []
    for ms, family, rid, price, k in events[offset:stop]:
        ts = start + timedelta(milliseconds=ms)
        out.append({
            "receipt_id": rid,
            "ts": ts.strftime("%Y-%m-%d %H:%M:%S.") + f"{ts.microsecond // 1000:03d}",
            "family": family, "route": f"/articles/{(k * 7919) % 4000 + 1}",
            "price_micros": price, "currency": CURRENCY,
        })
    return out


# --------------------------------------------------------------------------
# Exports
# --------------------------------------------------------------------------

def _csv_safe(value: Any) -> Any:
    """Keep spreadsheets from evaluating a cell (paths, names: crawler-controlled)."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def csv_header() -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerow(CSV_COLUMNS)
    return buf.getvalue()


def csv_line(receipt: dict[str, Any], operator: str, site_id: str) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerow([_csv_safe(cell) for cell in (
        receipt["receipt"], receipt["ts"], operator, receipt["family"], receipt["name"],
        receipt["path"], format_price_plain(receipt["priceMicros"]),
        receipt["currency"], site_id, 1, 1,
    )])
    return buf.getvalue()


def format_price_plain(micros: int) -> str:
    """"0.002" — at least two decimals, more only when the value needs them."""
    s = f"{micros / 1e6:.6f}".rstrip("0")
    whole, _, frac = s.partition(".")
    return f"{whole}.{frac.ljust(2, '0')}"


@dataclass
class ReceiptDigest:
    """SHA-256 over the receipt ids in export order, one per line ("\\n")."""

    count: int = 0
    _h: Any = None

    def __post_init__(self):
        self._h = hashlib.sha256()

    def add(self, receipt_id: str) -> None:
        self._h.update(receipt_id.encode() + b"\n")
        self.count += 1

    def hexdigest(self) -> str:
        return self._h.hexdigest()
