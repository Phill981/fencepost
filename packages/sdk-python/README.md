# fencepost (Python SDK)

Pure-ASGI middleware for [Fencepost](https://fencepost.dev), the hosted
AI-scraper filtering service. Works with FastAPI, Starlette, Django ASGI,
Litestar — anything that speaks ASGI. The only runtime dependency is
`httpx`.

All intelligence is server-side: the middleware extracts a handful of
request facts, asks the Fencepost decision API for a verdict, and enforces
it. The SDK holds nothing but a license JWT.

## Quickstart

```python
import os
from fencepost.asgi import FencepostMiddleware

app.add_middleware(
    FencepostMiddleware,
    key=os.environ["FENCEPOST_KEY"],
    mode="enforce",                      # or "monitor": record, never enforce
    routes=["/blog/*", "/docs/*"],       # omit to cover every route
    on_error="allow",                    # or "allow-flagged"
    api_url="https://decide.fencepost.dev",
)
```

Requests outside `routes` pass through completely untouched.

## What it does

1. **extract** — client IP (leftmost `X-Forwarded-For`, else the socket
   peer), User-Agent, a small ordered set of headers (`accept*`, `referer`,
   `sec-fetch-*`), path and method. No bodies, no cookies, no auth headers.
2. **fast-path** — UA + IP check against cached crawler tables (the
   [`packages/bots`](../bots) schema, fetched by version from the API).
   CIDR matching is stdlib `ipaddress`, IPv4 and IPv6. Raw tooling UAs
   (`curl`, `python-requests`, `Scrapy`, ...) are classified locally as
   unverified automation.
3. **decide** — `POST /v1/decide` with a **hard 25 ms budget**. Verdicts are
   cached per ip+ua for the server-provided TTL (bounded, max 10k entries).
   On error or timeout the request proceeds per `on_error`.
4. **enforce** —
   | verdict | behaviour |
   | --- | --- |
   | `allow` | pass through untouched |
   | `limit` | `429` + `Retry-After` |
   | `cache` | pass + `X-Fencepost-Cache-Hint` response header |
   | `tarpit` | delay (hard-capped at 5 s), then pass |
   | `block` | `403` (or server-provided status) with a short plain body |

   Responses the SDK generates or annotates carry
   `X-Fencepost-Request-Id`. In monitor mode (local or server-side) nothing
   is ever enforced — verdicts are only recorded.
5. **report** — sampled events (1-in-10 allows, every non-allow) are
   batched to `POST /v1/events` in the background: flushed every 5 seconds
   or at 50 events. Reporting never blocks and never fails a request.
6. **refresh-license** — on startup and every 6 hours the secret key is
   exchanged for a short-lived JWT and a tables version
   (`GET /v1/license`). On `402` the SDK becomes a no-op with an hourly
   warning log; if the API is unreachable, the cached JWT is used until it
   expires.

## The one rule

**The SDK never raises on the request path.** Timeouts, bad payloads, an
unreachable API, an expired license, bugs in the middleware itself — every
failure mode degrades to passing the request through to your app.

## Lifecycle

Background tasks (license refresh, event flushing) start on ASGI
`lifespan.startup` — or lazily on the first matched request if your server
doesn't emit lifespan events — and are cancelled and flushed cleanly on
`lifespan.shutdown`.

## Development

```sh
uv sync
uv run ruff check .
uv run pytest
```

The test suite runs entirely offline: the Fencepost API is mocked with
`httpx.MockTransport`.

## Client challenge

When the site policy enables it, the decision API can answer with
`challenge_required` for traffic it is unsure about. The middleware then
serves a small self-contained proof-of-work page: the browser hashes until it
finds a suffix whose SHA-256 begins with N zero bits (milliseconds of work),
stores the solved token in the `_fencepost` cookie and reloads once. The
token travels back as `tok` on later decisions, where a valid proof lowers
the automation score.

The guards matter more than the mechanism:

- only HTML navigations are ever challenged — never an API call, never an
  asset, so JSON clients and static files are untouched;
- at most once per navigation, enforced by a query marker, so a client that
  cannot solve it is never trapped in a reload loop;
- monitor mode never interrupts;
- any failure (no token, a broken payload) passes the request through.

It raises the cost of scraping. It is not a CAPTCHA and does not claim to
stop a determined adversary.
