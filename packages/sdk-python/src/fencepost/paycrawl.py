"""Pay-per-crawl (beta) on the SDK side.

The decision API answers a charge decision with additive fields: a
``headers`` map to set on the response (``crawler-price`` on a 402,
``crawler-charged`` on a charged allow, ``crawler-error`` for a wrong exact
price), a plain-text ``body`` for the 402 and ``charged: true`` on a charged
allow. Those fields come from the network, so they are never applied
blindly:

* header names must match :data:`DECIDE_HEADER_NAME_RE` (``crawler-*``, the
  only names the decision API documents) -- Set-Cookie, Location,
  Content-Type, anything with CR/LF or other punctuation is dropped;
* values must be at most :data:`MAX_DECIDE_HEADER_VALUE` characters of
  printable ASCII (space and tab allowed, no CR, LF or NUL);
* at most :data:`MAX_DECIDE_HEADERS` headers are kept;
* the body must be a string of at most :data:`MAX_DECIDE_BODY_BYTES` bytes
  (UTF-8) without NUL, otherwise the SDK's default text is used.
"""

from __future__ import annotations

import re
from typing import Any

#: Request headers a paying crawler sends; forwarded verbatim in ``hdr``.
PRICE_REQUEST_HEADERS: tuple[str, ...] = ("crawler-max-price", "crawler-exact-price")

DECIDE_HEADER_NAME_RE = re.compile(r"^crawler-[a-z0-9-]{1,48}$")
MAX_DECIDE_HEADERS = 8
MAX_DECIDE_HEADER_VALUE = 256
MAX_DECIDE_BODY_BYTES = 2048

_SAFE_VALUE_RE = re.compile(r"^[\x20-\x7e\t]*$")


def safe_decide_headers(raw: Any) -> dict[str, str]:
    """The decide ``headers`` map reduced to the allowlist (lowercase names)."""
    out: dict[str, str] = {}
    if not isinstance(raw, dict):
        return out
    for name, value in raw.items():
        if len(out) >= MAX_DECIDE_HEADERS:
            break
        if not isinstance(name, str) or not isinstance(value, str):
            continue
        key = name.lower()
        # fullmatch: "$" alone would accept a trailing newline.
        if not DECIDE_HEADER_NAME_RE.fullmatch(key):
            continue
        v = value.strip()
        if not v or len(v) > MAX_DECIDE_HEADER_VALUE or not _SAFE_VALUE_RE.fullmatch(v):
            continue
        out[key] = v
    return out


def safe_decide_body(raw: Any) -> str | None:
    """Decide's ``body``, or None when absent, empty, too long or unsafe."""
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        return None
    try:
        if len(raw.encode("utf-8")) > MAX_DECIDE_BODY_BYTES:
            return None
    except UnicodeEncodeError:
        return None
    return raw


def is_charge_response(data: dict[str, Any]) -> bool:
    """Whether a decide response is a pay-per-crawl decision (never cached)."""
    return (
        data.get("charge") is not None
        or data.get("charged") is True
        or data.get("status") == 402
        or bool(safe_decide_headers(data.get("headers")))
    )
