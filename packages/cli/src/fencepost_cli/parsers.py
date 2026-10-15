"""Access-log parsers: nginx/Apache combined, generic JSON lines, Caddy JSON.

Every parser is a function ``str -> Record | None``. ``None`` means the line
is not a request we understand; callers count it as malformed and move on.
Nothing in here raises on bad input.
"""

from __future__ import annotations

import gzip
import io
import itertools
import json
import re
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import IO, Any

FORMATS = ("combined", "json", "caddy")

#: How many non-empty lines auto-detection looks at.
SNIFF_LINES = 20


@dataclass(slots=True)
class Record:
    """One HTTP request pulled out of a log line."""

    ip: str
    ua: str
    path: str
    status: int | None = None
    bytes: int | None = None
    ts: str | None = None


Parser = Callable[[str], "Record | None"]


# --------------------------------------------------------------------------
# nginx / Apache combined (and plain common) log format
# --------------------------------------------------------------------------

_QUOTED = r'"((?:[^"\\]|\\.)*)"'
_COMBINED_RE = re.compile(
    # optional `docker logs -t` style ISO timestamp prefix
    r"^(?:\d{4}-\d\d-\d\dT\S+\s+)?"
    r"(?P<ip>\S+) \S+ \S+ \[(?P<ts>[^\]]+)\] "
    + _QUOTED.replace("(", "(?P<request>", 1)
    + r" (?P<status>\d{3}|-) (?P<bytes>\d+|-)"
    r'(?: "(?P<referer>(?:[^"\\]|\\.)*)" "(?P<ua>(?:[^"\\]|\\.)*)")?'
)


def _request_path(request: str) -> str:
    parts = request.split()
    if len(parts) >= 2:
        return parts[1]
    return request or "-"


def parse_combined(line: str) -> Record | None:
    match = _COMBINED_RE.match(line.strip())
    if not match:
        return None
    status = match["status"]
    size = match["bytes"]
    ua = match["ua"] or ""
    if ua == "-":
        ua = ""
    return Record(
        ip=match["ip"],
        ua=ua.replace('\\"', '"'),
        path=_request_path(match["request"]),
        status=int(status) if status != "-" else None,
        bytes=int(size) if size != "-" else None,
        ts=match["ts"],
    )


# --------------------------------------------------------------------------
# Generic JSON lines (Vercel log drains, Cloudflare Logpush, GCP, Fastly ...)
# --------------------------------------------------------------------------

_IP_KEYS = (
    "ip", "remote_addr", "client_ip", "clientip", "remote_ip", "remoteip",
    "client_addr", "c-ip", "x_forwarded_for", "realip",
)
_UA_KEYS = (
    "ua", "user_agent", "http_user_agent", "useragent", "clientrequestuseragent",
    "cs(user-agent)", "agent",
)
_PATH_KEYS = (
    "path", "request_uri", "uri", "url", "requesturl", "clientrequesturi",
    "clientrequestpath", "cs-uri-stem", "request_path",
)
_STATUS_KEYS = (
    "status", "status_code", "statuscode", "response_status", "edgeresponsestatus",
    "originresponsestatus", "sc-status",
)
_BYTES_KEYS = (
    "bytes", "body_bytes_sent", "bytes_sent", "size", "response_size", "responsesize",
    "edgeresponsebytes", "sc-bytes", "response_bytes",
)
_TS_KEYS = ("ts", "time", "timestamp", "time_local", "date", "datetime", "edgestarttimestamp")

#: Nested objects worth looking inside (Vercel puts the request under
#: ``proxy``, GCP under ``httpRequest``).
_NESTED = ("proxy", "request", "http", "httprequest", "req")


def _first_scalar(value: Any) -> Any:
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _lookup(objects: list[dict[str, Any]], keys: tuple[str, ...]) -> Any:
    for obj in objects:
        for key in keys:
            if key in obj:
                value = _first_scalar(obj[key])
                if value not in (None, "", "-"):
                    return value
    return None


def _lower_keys(obj: dict[str, Any]) -> dict[str, Any]:
    return {str(k).lower(): v for k, v in obj.items()}


def _to_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _clean_ip(value: Any) -> str:
    text = str(value).strip()
    # X-Forwarded-For style "client, proxy1, proxy2" -> client
    if "," in text:
        text = text.split(",", 1)[0].strip()
    # "1.2.3.4:5678" -> "1.2.3.4" (but leave bare IPv6 alone)
    if text.count(":") == 1 and "." in text:
        text = text.split(":", 1)[0]
    if text.startswith("[") and "]" in text:
        text = text[1 : text.index("]")]
    return text


def _path_from_url(value: Any) -> str:
    text = str(value)
    if "://" in text:
        rest = text.split("://", 1)[1]
        slash = rest.find("/")
        return rest[slash:] if slash >= 0 else "/"
    return text


def _load_object(line: str) -> dict[str, Any] | None:
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def parse_json(line: str) -> Record | None:
    obj = _load_object(line)
    if obj is None:
        return None
    top = _lower_keys(obj)
    objects = [top]
    for key in _NESTED:
        nested = top.get(key)
        if isinstance(nested, dict):
            lowered = _lower_keys(nested)
            objects.append(lowered)
            headers = lowered.get("headers")
            if isinstance(headers, dict):
                objects.append(_lower_keys(headers))
    headers = top.get("headers")
    if isinstance(headers, dict):
        objects.append(_lower_keys(headers))

    ip = _lookup(objects, _IP_KEYS)
    ua = _lookup(objects, _UA_KEYS + ("user-agent",))
    path = _lookup(objects, _PATH_KEYS)
    if path is None and isinstance(top.get("request"), str):
        # nginx `log_format ... escape=json` with "request": "GET /x HTTP/1.1"
        path = _request_path(top["request"])
    if ip is None or (ua is None and path is None):
        return None
    ts = _lookup(objects, _TS_KEYS)
    return Record(
        ip=_clean_ip(ip),
        ua=str(ua) if ua is not None else "",
        path=_path_from_url(path) if path is not None else "-",
        status=_to_int(_lookup(objects, _STATUS_KEYS)),
        bytes=_to_int(_lookup(objects, _BYTES_KEYS)),
        ts=str(ts) if ts is not None else None,
    )


# --------------------------------------------------------------------------
# Caddy JSON access log (logger "http.log.access...")
# --------------------------------------------------------------------------


def parse_caddy(line: str) -> Record | None:
    obj = _load_object(line)
    if obj is None:
        return None
    request = obj.get("request")
    if not isinstance(request, dict) or "uri" not in request:
        return None
    headers = request.get("headers")
    if not isinstance(headers, dict):
        headers = {}
    ua = ""
    for key, value in headers.items():
        if key.lower() == "user-agent":
            ua = str(_first_scalar(value) or "")
            break
    ip = request.get("client_ip") or request.get("remote_ip") or request.get("remote_addr")
    if not ip:
        return None
    ts = obj.get("ts")
    return Record(
        ip=_clean_ip(ip),
        ua=ua,
        path=str(request.get("uri") or "-"),
        status=_to_int(obj.get("status")),
        bytes=_to_int(obj.get("size")),
        ts=str(ts) if ts is not None else None,
    )


PARSERS: dict[str, Parser] = {
    "combined": parse_combined,
    "json": parse_json,
    "caddy": parse_caddy,
}

#: On equal sniff scores the more specific parser wins.
_DETECT_ORDER = ("caddy", "json", "combined")


def detect_format(lines: Iterable[str]) -> str:
    """Pick the parser that understands most of the sample lines."""
    sample = [line for line in lines if line.strip()][:SNIFF_LINES]
    if not sample:
        return "combined"
    scores = {
        name: sum(1 for line in sample if PARSERS[name](line) is not None)
        for name in _DETECT_ORDER
    }
    best = max(_DETECT_ORDER, key=lambda name: scores[name])  # first max wins
    if scores[best] == 0:
        # Nothing parses; JSON-looking input is most likely JSON we do not
        # understand, everything else is most likely a broken combined log.
        return "json" if sample[0].lstrip().startswith("{") else "combined"
    return best


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------


def open_text(path: str) -> IO[str]:
    """Open a log file (``-`` is stdin), transparently gunzipping ``.gz``."""
    if path == "-":
        raw = sys.stdin.buffer
        head = raw.peek(2)[:2] if hasattr(raw, "peek") else b""
        if head == b"\x1f\x8b":
            return io.TextIOWrapper(gzip.GzipFile(fileobj=raw), encoding="utf-8", errors="replace")
        return io.TextIOWrapper(raw, encoding="utf-8", errors="replace")
    with open(path, "rb") as probe:
        magic = probe.read(2)
    if path.endswith(".gz") or magic == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, encoding="utf-8", errors="replace")


@dataclass(slots=True)
class ParseStats:
    source: str
    format: str
    lines: int = 0
    parsed: int = 0
    malformed: int = 0


def iter_records(
    stream: Iterable[str], source: str, fmt: str | None = None
) -> tuple[ParseStats, Iterator[Record]]:
    """Parse a stream of lines. Returns live stats plus a record iterator.

    The stats object is filled in while the iterator is consumed.
    """
    lines = iter(stream)
    head: list[str] = []
    if fmt is None:
        for line in lines:
            head.append(line)
            if sum(1 for h in head if h.strip()) >= SNIFF_LINES:
                break
        fmt = detect_format(head)
    parser = PARSERS[fmt]
    stats = ParseStats(source=source, format=fmt)

    def _gen() -> Iterator[Record]:
        for line in itertools.chain(head, lines):
            if not line.strip():
                continue
            stats.lines += 1
            try:
                record = parser(line)
            except Exception:  # noqa: BLE001 - a bad line must never be fatal
                record = None
            if record is None:
                stats.malformed += 1
                continue
            stats.parsed += 1
            yield record

    return stats, _gen()
