"""A small ClickHouse-dialect expression evaluator for the Traffic listing tests.

tests/chfake.py deliberately understands only flat ``col op value`` filters.
The paged Traffic query needs more (OR, NOT, tuples for keyset paging,
multiIf/has/splitByChar for the class predicate, ILIKE), so this module
parses the exact SQL text the service sends — with its ``{name:Type}``
parameters bound from the request's ``param_*`` values, never from the SQL —
and executes it over raw event dicts. Anything outside the supported subset
raises :class:`Unsupported`, so a test can never pass on SQL it misread.

Function semantics follow ClickHouse (checked against 24.x): ``position`` and
``substring`` are 1-based, ``arrayElement(arr, -1)`` is the last element and
an out-of-range index yields the type default (''), ``trimBoth`` strips
spaces, ``ILIKE`` is case-insensitive with ``%``/``_`` wildcards and ``\\``
escapes.
"""

import json
import re
from datetime import datetime

import httpx

from .chfake import EVENT_DEFAULTS


class Unsupported(AssertionError):
    """SQL outside the subset this evaluator understands."""


_TOKEN = re.compile(
    r"""\s*(?:
        (?P<str>'(?:[^'\\]|\\.)*')
      | (?P<param>\{\w+:[\w()]+\})
      | (?P<num>\d+)
      | (?P<ident>[A-Za-z_]\w*)
      | (?P<op>!=|<=|>=|=|<|>|\(|\)|,|\[|\]|\+|-)
    )""",
    re.X | re.S,
)

_KEYWORDS = {"AND", "OR", "NOT", "ILIKE", "LIKE"}


def _unescape(body: str) -> str:
    return re.sub(r"\\(.)", lambda m: m[1], body)


def tokenize(text: str) -> list[tuple[str, str]]:
    out, pos = [], 0
    text = text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise Unsupported(f"cannot tokenize at {text[pos:pos + 40]!r}")
        kind = m.lastgroup
        val = m[kind]
        if kind == "ident" and val.upper() in _KEYWORDS:
            kind, val = "kw", val.upper()
        out.append((kind, val))
        pos = m.end()
    return out


class _Parser:
    def __init__(self, tokens: list[tuple[str, str]]):
        self.t = tokens
        self.i = 0

    def peek(self, k: int = 0):
        j = self.i + k
        return self.t[j] if j < len(self.t) else (None, None)

    def take(self, kind=None, val=None):
        tok = self.peek()
        if (kind and tok[0] != kind) or (val and tok[1] != val):
            raise Unsupported(f"expected {kind or ''} {val or ''}, got {tok}")
        self.i += 1
        return tok

    def done(self) -> bool:
        return self.i >= len(self.t)

    # grammar ---------------------------------------------------------------
    def expr(self):
        node = self.and_()
        while self.peek() == ("kw", "OR"):
            self.take()
            node = ("or", node, self.and_())
        return node

    def and_(self):
        node = self.not_()
        while self.peek() == ("kw", "AND"):
            self.take()
            node = ("and", node, self.not_())
        return node

    def not_(self):
        if self.peek() == ("kw", "NOT"):
            self.take()
            return ("not", self.not_())
        return self.cmp()

    def cmp(self):
        left = self.add()
        kind, val = self.peek()
        if (kind == "op" and val in ("=", "!=", "<", "<=", ">", ">=")) or (
            kind == "kw" and val in ("ILIKE", "LIKE")
        ):
            self.take()
            return ("cmp", val, left, self.add())
        return left

    def add(self):
        node = self.primary()
        while self.peek() in (("op", "+"), ("op", "-")):
            op = self.take()[1]
            node = ("arith", op, node, self.primary())
        return node

    def primary(self):
        kind, val = self.peek()
        if kind == "num":
            self.take()
            return ("lit", int(val))
        if kind == "op" and val == "-" and self.peek(1)[0] == "num":
            self.take()
            return ("lit", -int(self.take()[1]))
        if kind == "str":
            self.take()
            return ("lit", _unescape(val[1:-1]))
        if kind == "param":
            self.take()
            name, typ = val[1:-1].split(":", 1)
            return ("param", name, typ)
        if kind == "op" and val == "[":
            self.take()
            items = []
            if self.peek() != ("op", "]"):
                items.append(self.expr())
                while self.peek() == ("op", ","):
                    self.take()
                    items.append(self.expr())
            self.take("op", "]")
            return ("array", items)
        if kind == "op" and val == "(":
            self.take()
            items = [self.expr()]
            while self.peek() == ("op", ","):
                self.take()
                items.append(self.expr())
            self.take("op", ")")
            return items[0] if len(items) == 1 else ("tuple", items)
        if kind == "ident":
            self.take()
            if self.peek() == ("op", "("):
                self.take()
                args = []
                if self.peek() != ("op", ")"):
                    args.append(self.expr())
                    while self.peek() == ("op", ","):
                        self.take()
                        args.append(self.expr())
                self.take("op", ")")
                return ("call", val, args)
            return ("col", val)
        raise Unsupported(f"unexpected token {kind} {val!r}")


def parse_expr(text: str):
    p = _Parser(tokenize(text))
    node = p.expr()
    if not p.done():
        raise Unsupported(f"trailing tokens in {text!r}: {p.t[p.i:]}")
    return node


def _parse_dt(raw: str) -> datetime:
    fmt = "%Y-%m-%d %H:%M:%S.%f" if "." in raw else "%Y-%m-%d %H:%M:%S"
    return datetime.strptime(raw, fmt)


def bind(raw: str, typ: str):
    """A ``param_*`` string value interpreted as ClickHouse type ``typ``."""
    if typ == "String":
        return raw
    if re.fullmatch(r"U?Int\d+", typ):
        if not re.fullmatch(r"-?\d+", raw):
            raise ValueError(f"cannot parse {raw!r} as {typ}")
        return int(raw)
    if typ in ("DateTime", "DateTime64(3)"):
        return _parse_dt(raw)
    if m := re.fullmatch(r"Array\((\w+)\)", typ):
        node = parse_expr(raw)
        if node[0] != "array":
            raise ValueError(f"cannot parse {raw!r} as {typ}")
        values = [evaluate(n, {}, {}) for n in node[1]]
        if m[1] == "String" and not all(isinstance(v, str) for v in values):
            raise ValueError(f"cannot parse {raw!r} as {typ}")
        return values
    raise Unsupported(f"param type {typ}")


def _ilike(value: str, pattern: str) -> bool:
    out, i = [], 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "\\" and i + 1 < len(pattern):
            out.append(re.escape(pattern[i + 1]))
            i += 2
            continue
        out.append(".*" if ch == "%" else "." if ch == "_" else re.escape(ch))
        i += 1
    return re.fullmatch("".join(out), value, re.S | re.I) is not None


def _array_element(arr: list, idx: int):
    n = len(arr)
    if idx > 0 and idx <= n:
        return arr[idx - 1]
    if idx < 0 and -idx <= n:
        return arr[idx]
    return ""


_FUNCS = {
    "lowerUTF8": lambda s: s.lower(),
    "trimBoth": lambda s: s.strip(" "),
    "position": lambda h, n: h.find(n) + 1,
    "substring": lambda s, start, *ln: s[start - 1:start - 1 + ln[0]] if ln else s[start - 1:],
    "splitByChar": lambda sep, s: s.split(sep),
    "arrayElement": _array_element,
    "has": lambda arr, x: x in arr,
    "startsWith": lambda s, p: s.startswith(p),
    "concat": lambda *parts: "".join(str(p) for p in parts),
    "toString": str,
}


def evaluate(node, row: dict, params: dict):
    op = node[0]
    if op == "lit":
        return node[1]
    if op == "col":
        if node[1] not in row:
            raise Unsupported(f"unknown column {node[1]}")
        return row[node[1]]
    if op == "param":
        name, typ = node[1], node[2]
        if name not in params:
            raise Unsupported(f"unbound parameter {name}")
        return bind(params[name], typ)
    if op == "array":
        return [evaluate(n, row, params) for n in node[1]]
    if op == "tuple":
        return tuple(evaluate(n, row, params) for n in node[1])
    if op == "or":
        return bool(evaluate(node[1], row, params)) or bool(evaluate(node[2], row, params))
    if op == "and":
        return bool(evaluate(node[1], row, params)) and bool(evaluate(node[2], row, params))
    if op == "not":
        return not evaluate(node[1], row, params)
    if op == "arith":
        a, b = evaluate(node[2], row, params), evaluate(node[3], row, params)
        return a + b if node[1] == "+" else a - b
    if op == "cmp":
        a, b = evaluate(node[2], row, params), evaluate(node[3], row, params)
        sym = node[1]
        if sym in ("ILIKE", "LIKE"):
            return _ilike(str(a), str(b)) if sym == "ILIKE" else _ilike_cs(str(a), str(b))
        return {
            "=": a == b, "!=": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b,
        }[sym]
    if op == "call":
        name, args = node[1], node[2]
        if name == "multiIf":
            vals = args
            for j in range(0, len(vals) - 1, 2):
                if evaluate(vals[j], row, params):
                    return evaluate(vals[j + 1], row, params)
            return evaluate(vals[-1], row, params)
        if name not in _FUNCS:
            raise Unsupported(f"function {name}")
        return _FUNCS[name](*(evaluate(a, row, params) for a in args))
    raise Unsupported(str(node))


def _ilike_cs(value: str, pattern: str) -> bool:  # pragma: no cover - LIKE unused
    raise Unsupported("LIKE")


def fmt_ts(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


_SELECT = re.compile(
    r"SELECT (?P<sel>.+?) FROM events WHERE (?P<where>.+?)"
    r"(?: ORDER BY (?P<order>.+?))?(?: LIMIT (?P<limit>\d+))? FORMAT JSON",
    re.S,
)


def run(sql: str, params: dict[str, str], events: list[dict]) -> list[dict]:
    """Execute one non-grouped SELECT (row listing or a single weighted sum)."""
    if "GROUP BY" in sql:
        raise Unsupported("GROUP BY (use tests/chfake.py)")
    m = _SELECT.fullmatch(sql.strip())
    if not m:
        raise Unsupported(sql)
    where = parse_expr(m["where"])
    rows = [e for e in events if evaluate(where, e, params)]
    sel = m["sel"].strip()
    if agg := re.fullmatch(r"sum\((\w+)\) AS (\w+)", sel):
        weight, alias = agg[1], agg[2]
        total = sum(1 if weight == "1" else e[weight] for e in rows)
        return [{alias: total}]
    cols = [c.strip() for c in sel.split(",")]
    if not all(re.fullmatch(r"\w+", c) for c in cols):
        raise Unsupported(sel)
    if m["order"]:
        keys = []
        for part in m["order"].split(","):
            col, *d = part.split()
            keys.append((col, bool(d and d[0] == "DESC")))
        for col, desc in reversed(keys):  # stable multi-key sort
            rows.sort(key=lambda e, c=col: e[c], reverse=desc)
    if m["limit"]:
        rows = rows[: int(m["limit"])]
    out = []
    for e in rows:
        rec = {}
        for c in cols:
            v = e[c]
            rec[c] = fmt_ts(v) if isinstance(v, datetime) else v
        out.append(rec)
    return out


def event(ts: datetime, **fields) -> dict:
    row = {**EVENT_DEFAULTS, "ts": ts}
    row.update(fields)
    return row


class SqlStore:
    """httpx.MockTransport handler executing listing/sum queries over raw events."""

    def __init__(self, events: list[dict]):
        self.events = events
        self.sent: list[tuple[str, dict[str, str]]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        sql = request.content.decode()
        params = {
            k[len("param_"):]: v for k, v in request.url.params.items() if k.startswith("param_")
        }
        self.sent.append((sql, params))
        if "GROUP BY family, bucket" in sql:  # sparklines: covered by test_dashboard_api
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, content=json.dumps({"data": run(sql, params, self.events)}))
