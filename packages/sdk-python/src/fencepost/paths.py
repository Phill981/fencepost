"""Request-path normalisation, the same in every Fencepost SDK.

Pinned by ``packages/testdata/paths.json``. The normalised path is what the
decision API sees, what ``routes`` matches, what the verdict cache is keyed by
and what events report: ``/%62log/x``, ``//blog//x`` and ``/a/../blog/x`` are
all ``/blog/x``, so an encoding trick cannot dodge a route rule.
"""

from __future__ import annotations

import re

#: Escapes that stay encoded: they would change the path's structure.
_KEEP_ENCODED = frozenset(b"%/?#")
_HEX = b"0123456789abcdefABCDEF"
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _pct(b: int) -> str:
    return f"%{b:02X}"


def _utf8_length(data: list[int], i: int) -> int:
    """Length of the valid UTF-8 sequence starting at ``i``, or 0."""
    b0 = data[i]
    lo, hi = 0x80, 0xBF
    if 0xC2 <= b0 <= 0xDF:
        n = 2
    elif 0xE0 <= b0 <= 0xEF:
        n = 3
        if b0 == 0xE0:
            lo = 0xA0
        if b0 == 0xED:
            hi = 0x9F
    elif 0xF0 <= b0 <= 0xF4:
        n = 4
        if b0 == 0xF0:
            lo = 0x90
        if b0 == 0xF4:
            hi = 0x8F
    else:
        return 0
    if i + n > len(data):
        return 0
    for k in range(1, n):
        b = data[i + k]
        if not ((lo if k == 1 else 0x80) <= b <= (hi if k == 1 else 0xBF)):
            return 0
    return n


def _decode(raw: bytes) -> str:
    data: list[int] = []
    escaped: list[bool] = []
    i = 0
    while i < len(raw):
        b = raw[i]
        if b == 0x25 and i + 2 < len(raw) and raw[i + 1] in _HEX and raw[i + 2] in _HEX:
            data.append(int(raw[i + 1 : i + 3], 16))
            escaped.append(True)
            i += 3
            continue
        data.append(b)
        escaped.append(False)
        i += 1
    out: list[str] = []
    i = 0
    while i < len(data):
        b = data[i]
        if b < 0x80:
            keep = b < 0x20 or b == 0x7F or (escaped[i] and b in _KEEP_ENCODED)
            out.append(_pct(b) if keep else chr(b))
            i += 1
            continue
        n = _utf8_length(data, i)
        if n == 0:
            out.append(_pct(b))
            i += 1
            continue
        out.append(bytes(data[i : i + n]).decode("utf-8"))
        i += n
    return "".join(out)


def _resolve_dots(path: str) -> str:
    segs = path.split("/")
    stack: list[str] = []
    trailing = False
    for i, seg in enumerate(segs[1:], start=1):
        last = i == len(segs) - 1
        if seg in ("", ".", ".."):
            if seg == ".." and stack:
                stack.pop()
            if last:
                trailing = True
            continue
        stack.append(seg)
    if not stack:
        return "/"
    return "/" + "/".join(stack) + ("/" if trailing else "")


def normalize_path(raw: str | bytes | None) -> str:
    """The normalised form of a request path (no query). Never raises.

    ``bytes`` are the path as received (ASGI ``raw_path``); a ``str`` is
    taken as its UTF-8 encoding.
    """
    try:
        if not raw:
            return "/"
        data = raw.encode("utf-8", "surrogateescape") if isinstance(raw, str) else bytes(raw)
        decoded = _decode(data)
        return _resolve_dots(decoded if decoded.startswith("/") else "/" + decoded)
    except Exception:  # noqa: BLE001 - never break the request path
        return "/"


def safe_return_to(target: str | None) -> str:
    """The challenge page's return address: a same-origin path, else ``"/"``.

    A leading ``//`` or ``/\\`` is another host to the browser, and browsers
    drop tabs and newlines before parsing (``"/\\t/evil.com"`` is
    ``"//evil.com"``).
    """
    if not isinstance(target, str) or not target.startswith("/"):
        return "/"
    if target[1:2] in ("/", "\\"):
        return "/"
    if _CONTROL.search(target):
        return "/"
    return target
