"""A tiny in-memory ClickHouse over RAW event rows, for the weighting tests.

Unlike the per-test fakes (which return canned, already-aggregated rows and so
cannot tell ``count()`` from ``sum(sample_rate)``), this one executes the
SELECT the service actually sent against a list of raw event dicts. It
understands only the narrow SQL dialect the services use (single-table
SELECT ... FROM events WHERE ... GROUP BY ... ORDER BY ... LIMIT ...); any other
construct raises :class:`Unsupported`, so a test can never pass on a query the
emulator silently misread.

``has_sample_rate=False`` simulates a ClickHouse that has not run
infra/clickhouse/002_referer.sql: any query that mentions ``sample_rate``
fails with ClickHouse's real "unknown identifier" error.
"""

import json
import re
from datetime import datetime, timedelta

import httpx

#: The 24.x error for a missing column (code 47, UNKNOWN_IDENTIFIER).
MISSING_SAMPLE_RATE = (
    "Code: 47. DB::Exception: Unknown expression identifier `sample_rate` in scope "
    "SELECT ... FROM events. (UNKNOWN_IDENTIFIER) (version 24.8.14.39 (official build))"
)

EVENT_DEFAULTS = {
    "site_id": "site_w",
    "request_id": "r",
    "route": "/",
    "method": "GET",
    "status": 200,
    "family": "",
    "verified": 0,
    "score": 5,
    "verdict": "allow",
    "mode": "monitor",
    "ip_prefix": "192.0.2.0/24",
    "asn": 64500,
    "country": "DE",
    "ja4": "ja4_browser",
    "ua_hash": 1,
    "latency_us": 900,
    "fastpath": 0,
    "referer_host": "",
    "sample_rate": 1,
}


def event(ts: datetime, **fields) -> dict:
    row = {**EVENT_DEFAULTS, "ts": ts}
    row.update(fields)
    return row


class Unsupported(AssertionError):
    """The emulator does not understand this SQL — fail the test loudly."""


def _split_top(text: str, sep: str) -> list[str]:
    """Split on ``sep`` at paren depth 0 and outside single quotes."""
    out, depth, quote, start, i = [], 0, False, 0, 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and quote:
            i += 2
            continue
        if ch == "'":
            quote = not quote
        elif not quote and ch == "(":
            depth += 1
        elif not quote and ch == ")":
            depth -= 1
        elif not quote and depth == 0 and text.startswith(sep, i):
            out.append(text[start:i].strip())
            i += len(sep)
            start = i
            continue
        i += 1
    out.append(text[start:].strip())
    return out


def _fmt_ts(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def _fmt_bucket(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


def _floor(ts: datetime, step: int) -> datetime:
    epoch = int((ts - datetime(1970, 1, 1)).total_seconds())
    return datetime(1970, 1, 1) + timedelta(seconds=epoch // step * step)


class EventStore:
    """httpx.MockTransport handler: ``EventStore(events)``."""

    def __init__(self, events: list[dict], has_sample_rate: bool = True):
        self.events = events
        self.has_sample_rate = has_sample_rate
        self.queries: list[str] = []

    # -- transport -----------------------------------------------------------
    def __call__(self, request: httpx.Request) -> httpx.Response:
        sql = request.content.decode()
        self.queries.append(sql)
        if not self.has_sample_rate and "sample_rate" in sql:
            return httpx.Response(404, text=MISSING_SAMPLE_RATE)
        if "referer_host" in sql:
            # Referral queries are covered by test_visibility; nothing referred here.
            return httpx.Response(200, json={"data": []})
        params = {
            k[len("param_"):]: v for k, v in request.url.params.items() if k.startswith("param_")
        }
        rows = self.query(sql, params)
        return httpx.Response(200, content=json.dumps({"data": rows}))

    # -- SQL -----------------------------------------------------------------
    def query(self, sql: str, params: dict[str, str]) -> list[dict]:
        if "JOIN" in sql or "HAVING" in sql or " OR " in sql:
            raise Unsupported(sql)
        m = re.fullmatch(
            r"SELECT (?P<sel>.+?) FROM events WHERE (?P<where>.+?)"
            r"(?: GROUP BY (?P<group>.+?))?(?: ORDER BY (?P<order>.+?))?"
            r"(?: LIMIT (?P<limit>\d+))? FORMAT JSON",
            sql.strip(),
            re.S,
        )
        if not m:
            raise Unsupported(sql)
        items = []
        for item in _split_top(m["sel"], ","):
            am = re.fullmatch(r"(.+) AS (\w+)", item, re.S)
            expr, alias = (am[1].strip(), am[2]) if am else (item, item)
            items.append((expr, alias))
        by_alias = dict((a, e) for e, a in items)
        conds = [self._cond(c, params) for c in _split_top(m["where"], " AND ")]
        rows = [e for e in self.events if all(c(e) for c in conds)]

        group = [g.strip() for g in _split_top(m["group"], ",")] if m["group"] else []
        if not group and all(re.fullmatch(r"\w+", expr) for expr, _ in items):
            # A plain row scan (no aggregates): one output row per event.
            out = []
            for e in rows:
                rec = {}
                for expr, alias in items:
                    val = e[expr]
                    rec[alias] = _fmt_ts(val) if isinstance(val, datetime) else val
                out.append(rec)
            if m["order"]:
                col, *desc = m["order"].split()
                if col not in by_alias:
                    raise Unsupported(sql)
                out.sort(key=lambda r: r[col], reverse=bool(desc and desc[0] == "DESC"))
            if m["limit"]:
                out = out[: int(m["limit"])]
            return out
        keyfns = [(g, self._key(by_alias.get(g, g))) for g in group]
        groups: dict[tuple, list[dict]] = {}
        for e in rows:
            groups.setdefault(tuple(fn(e) for _, fn in keyfns), []).append(e)
        if not group:
            groups = {(): rows}

        out = []
        for key, members in groups.items():
            rec = {}
            keyvals = dict(zip((g for g, _ in keyfns), key, strict=True))
            for expr, alias in items:
                if alias in keyvals:
                    val = keyvals[alias]
                else:
                    val = self._agg(expr)(members)
                rec[alias] = _fmt_bucket(val) if isinstance(val, datetime) else val
            out.append(rec)

        if m["order"]:
            col, *desc = m["order"].split()
            if col not in by_alias:
                raise Unsupported(sql)
            out.sort(key=lambda r: r[col], reverse=bool(desc and desc[0] == "DESC"))
        if m["limit"]:
            out = out[: int(m["limit"])]
        return out

    def _value(self, token: str, params: dict[str, str]):
        pm = re.fullmatch(r"\{(\w+):([\w()]+)\}", token)
        if pm:
            raw, typ = params[pm[1]], pm[2]
            if typ == "String":
                return raw
            if typ == "DateTime":
                return datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
            if typ == "Array(String)":
                return [v.replace("\\'", "'") for v in re.findall(r"'((?:[^'\\]|\\.)*)'", raw)]
            raise Unsupported(token)
        if re.fullmatch(r"-?\d+", token):
            return int(token)
        qm = re.fullmatch(r"'(.*)'", token)
        if qm:
            return qm[1]
        raise Unsupported(token)

    def _cond(self, text: str, params: dict[str, str]):
        cm = re.fullmatch(r"(\w+) (=|!=|>=|<=|<|>|IN) (.+)", text.strip())
        if not cm:
            raise Unsupported(text)
        col, op, val = cm[1], cm[2], self._value(cm[3].strip(), params)
        ops = {
            "=": lambda a: a == val, "!=": lambda a: a != val, ">=": lambda a: a >= val,
            "<=": lambda a: a <= val, "<": lambda a: a < val, ">": lambda a: a > val,
            "IN": lambda a: a in val,
        }
        return lambda e: ops[op](e[col])

    def _key(self, expr: str):
        if re.fullmatch(r"\w+", expr):
            return lambda e: e[expr]
        if m := re.fullmatch(r"(\w+) < (\d+)", expr):
            col, n = m[1], int(m[2])
            return lambda e: int(e[col] < n)
        if m := re.fullmatch(r"toStartOfInterval\(ts, INTERVAL (\d+) SECOND\)", expr):
            step = int(m[1])
            return lambda e: _floor(e["ts"], step)
        if expr == "toStartOfHour(ts)":
            return lambda e: _floor(e["ts"], 3600)
        if expr == "intDiv(least(score, 99), 5)":
            return lambda e: min(e["score"], 99) // 5
        if expr == "concat(toString(intDiv(status, 100)), 'xx')":
            return lambda e: f"{e['status'] // 100}xx"
        raise Unsupported(expr)

    def _weight(self, token: str):
        if token == "1":
            return lambda e: 1
        if re.fullmatch(r"\w+", token):
            return lambda e: e[token]
        raise Unsupported(token)

    def _agg(self, expr: str):
        parts = _split_top(expr, " / ")
        if len(parts) == 2:
            num, den = self._agg(parts[0]), self._agg(parts[1])
            return lambda rows: num(rows) / den(rows) if den(rows) else float("nan")
        if expr == "count()":
            return len
        if m := re.fullmatch(r"sum\((\w+)\)", expr):
            w = self._weight(m[1])
            return lambda rows: sum(w(e) for e in rows)
        if m := re.fullmatch(r"sumIf\((\w+), (.+)\)", expr):
            w, cond = self._weight(m[1]), self._cond(m[2], {})
            return lambda rows: sum(w(e) for e in rows if cond(e))
        if m := re.fullmatch(r"(max|min)\(ts\)", expr):
            pick = max if m[1] == "max" else min
            return lambda rows: _fmt_ts(pick(e["ts"] for e in rows)) if rows else (
                "1970-01-01 00:00:00.000"
            )
        if m := re.fullmatch(r"uniqExact\((\w+)\)", expr):
            col = m[1]
            return lambda rows: len({e[col] for e in rows})
        if m := re.fullmatch(r"any\((\w+)\)", expr):
            col = m[1]
            return lambda rows: rows[0][col] if rows else ""
        raise Unsupported(expr)


#: ClickHouse's error for a table the store does not have (code 60).
UNKNOWN_TABLE = "Code: 60. DB::Exception: Table fencepost.{table} does not exist. (UNKNOWN_TABLE)"


class TableStore(EventStore):
    """Several raw tables plus lightweight ``DELETE FROM t WHERE …``.

    ``TableStore({"events": [...], "crawl_ledger": [...], "features": [...]})``;
    a table left out answers like a store that never created it. SELECTs use
    the same narrow dialect as :class:`EventStore`, on whichever table they name.
    """

    def __init__(self, tables: dict[str, list[dict]]):
        super().__init__(tables.get("events", []))
        self.tables = tables

    def __call__(self, request: httpx.Request) -> httpx.Response:
        sql = request.content.decode().strip()
        self.queries.append(sql)
        params = {
            k[len("param_"):]: v for k, v in request.url.params.items() if k.startswith("param_")
        }
        m = re.match(r"(?:SELECT .+? FROM|DELETE FROM) (\w+) WHERE ", sql, re.S)
        if not m:
            raise Unsupported(sql)
        table = m[1]
        if table not in self.tables:
            return httpx.Response(404, text=UNKNOWN_TABLE.format(table=table))
        rows = self.tables[table]
        if sql.startswith("DELETE FROM"):
            where = sql[m.end():]
            conds = [self._cond(c, params) for c in _split_top(where, " AND ")]
            rows[:] = [r for r in rows if not all(c(r) for c in conds)]
            return httpx.Response(200, text="")
        self.events = rows
        out = self.query(sql.replace(f" FROM {table} ", " FROM events ", 1), params)
        return httpx.Response(200, content=json.dumps({"data": out}))
