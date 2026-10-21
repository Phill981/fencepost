# fencepost (Python SDK)

Pure-ASGI middleware for [Fencepost](https://fencepost.dev), the hosted
AI-scraper filtering service. Works with FastAPI, Starlette, Django ASGI,
Litestar — anything that speaks ASGI. The only runtime dependency is
`httpx`.

All intelligence is server-side: the middleware extracts a handful of
request facts, asks the Fencepost decision API for a verdict, and enforces
it. The SDK holds nothing but a license JWT.


> **Behaviour change (unreleased).** Without `trusted_proxies` the client IP is
> now the socket peer only; no `X-Forwarded-For` or platform header is read.
> Behind a proxy, load balancer or CDN, set `trusted_proxies` (see
> [Client IP and proxies](#client-ip-and-proxies)), or every visitor gets your
> proxy's address. Verdicts are also cached per route now, and paths are
> normalised. Details: [CHANGELOG](CHANGELOG.md).

## Quickstart

```python
import os
from fencepost.asgi import FencepostMiddleware

app.add_middleware(
    FencepostMiddleware,
    key=os.environ["FENCEPOST_KEY"],
    mode="monitor",                      # the dashboard's per-route mode wins
    routes=["/blog/*", "/docs/*"],       # omit to cover every route
    on_error="allow",                    # or "allow-flagged"
    api_url="https://decide.fencepost.dev",
    trusted_proxies=["loopback"],        # see "Client IP and proxies"
)
```

Requests outside `routes` pass through completely untouched.

## Mode

| `mode` | behaviour |
| --- | --- |
| `"monitor"` (default) | Record only, never interrupt, for decisions that carry no mode of their own. |
| `"enforce"` | Act on verdicts, for decisions that carry no mode of their own. |
| `"off"` | Kill switch: every request passes straight through. No API calls, no events, no headers. |

Whenever the decision API returns a mode (the matched route rule's mode, or
the site default, set in the dashboard) the middleware follows it, and
`mode` only applies to decisions without one, such as fail-open decisions.
So you flip a route from monitor to enforce in the dashboard, with no
redeploy. Any other value falls back to `"monitor"`. In an emergency, pass
`mode=os.environ.get("FENCEPOST_MODE", "monitor")` and set
`FENCEPOST_MODE=off`, then restart, to take Fencepost out of the path
entirely.

## What it does

1. **extract** — client IP (see [Client IP and proxies](#client-ip-and-proxies)),
   User-Agent, a small ordered set of headers (`accept*`, `referer`,
   `sec-fetch-*`, the Web Bot Auth `signature*` headers and the pay-per-crawl
   `crawler-max-price` / `crawler-exact-price`), path and method. No bodies, no cookies, no auth headers.
2. **fast-path** — UA + IP check against cached crawler tables (the
   [`packages/bots`](../bots) schema, fetched by version from the API).
   CIDR matching is stdlib `ipaddress`, IPv4 and IPv6. Raw tooling UAs
   (`curl`, `python-requests`, `Scrapy`, ...) are classified locally as
   unverified automation.
3. **decide** — `POST /v1/decide` with a **hard 25 ms budget**. Verdicts are
   cached per ip, ua, method and normalised path (never across routes) for the server-provided TTL (bounded, max 10k entries);
   a TTL of 0 and every pay-per-crawl decision are never cached.
   On error or timeout the request proceeds per `on_error`.
4. **enforce** —
   | verdict | behaviour |
   | --- | --- |
   | `allow` | pass through untouched (a charged pay-per-crawl allow gets `crawler-charged`) |
   | `limit` | `429` + `Retry-After` |
   | `cache` | pass + `X-Fencepost-Cache-Hint` response header |
   | `tarpit` | delay (hard-capped at 5 s), then pass |
   | `block` | `403` (or server-provided status) with a short plain body; a pay-per-crawl `402` carries `crawler-price` and decide's body |

   Responses the SDK generates or annotates carry
   `X-Fencepost-Request-Id`. When the effective mode is monitor (see
   [Mode](#mode)) nothing is ever enforced — verdicts are only recorded.
5. **report** — sampled events (1-in-10 allows, every non-allow and every
   charged allow) are
   batched to `POST /v1/events` in the background: flushed every 5 seconds
   or at 50 events. Reporting never blocks and never fails a request.
6. **refresh-license** — on startup and every 6 hours the secret key is
   exchanged for a short-lived JWT and a tables version
   (`GET /v1/license`). On `402` the SDK becomes a no-op with an hourly
   warning log; if the API is unreachable, the cached JWT is used until it
   expires. One fetch gets 5 s (`license_timeout`). When the startup fetch
   failed and there is no license at all, it is retried after 5 s
   (`license_retry`), doubling, at most 5 minutes apart, each wait ±20 %,
   instead of waiting for the 6-hour refresh; after every successful fetch
   the tables it names are loaded again.

### Keep-alive (idle sites)

The dashboard marks a site **stale** when decide has heard nothing from its
SDK for over 10 minutes. A site without traffic makes no decide calls, so a
background task sends `POST /v1/heartbeat` (license JWT, no body) about every
5 minutes (`keepalive_interval`, ±10 % jitter) — only when no decide call or
event batch went out in that time. It has its own 5 s budget, runs off the
request path, fails silently and is cancelled with the other tasks on
shutdown (an asyncio task never keeps the process alive).

- `keepalive=None` (default): on, except in a serverless function
  (`AWS_LAMBDA_FUNCTION_NAME` or `FUNCTION_TARGET` set, e.g. Mangum on
  Lambda): the process is frozen between invocations, so an idle site shows
  stale there; that is expected. `core.keepalive_reason` says why it is off.
- `keepalive=True` forces it on, `keepalive=False` switches it off.
- The task starts with the other background tasks: on `lifespan.startup`, or
  on the first request if the server sends no lifespan events.

## Pay-per-crawl (beta)

When a site's policy charges verified AI crawlers, the decision API answers
with HTTP 402 and a price, and lets a crawler through once it declares it
will pay (`crawler-max-price` or `crawler-exact-price`, forwarded in `hdr`).
Nothing is settled: "charged" means "would be billed". The middleware
applies the decision like this:

| decision | enforce | monitor |
| --- | --- | --- |
| `block` + `status: 402` | respond 402 with the allowlisted `headers` (`crawler-price`, `crawler-error`) and decide's `body`, plus `X-Fencepost-Request-Id` | pass, nothing added |
| `allow` + `charged: true` | pass and add the allowlisted `headers` (`crawler-charged`) to the app's response | pass, nothing added |

The `headers` map comes from the network, so only safe entries are applied:
names matching `^crawler-[a-z0-9-]{1,48}$` (case-insensitive; the only names
the decision API documents), values of at most 256 printable ASCII
characters (no CR, LF or NUL), at most 8 entries. Anything else, such as
`Set-Cookie`, `Location` or `Content-Type`, is dropped. Decide's `body` is
used when it is at most 2048 bytes (UTF-8) without NUL, with the request id
appended; otherwise the 402 carries the default `Access denied by site
policy.` text. A charge decision is never cached.

## Paths and routes

Paths are normalised before anything looks at them, the same way in every
SDK ([`packages/testdata/paths.json`](../testdata/paths.json)): percent-escapes
are decoded (except `%2F`, `%25`, `%3F`, `%23` and control characters), runs of
`/` collapse and `.` / `..` segments are resolved, so `/%62log/x`, `//blog//x`
and `/a/../blog/x` are all `/blog/x`. Route patterns match that path
case-insensitively (`/BLOG/x` is under `/blog/*`). The decision API gets the
same normalised path (a Web Bot Auth signed request keeps the exact path its
signature covers), and the verdict cache and events use it too.

## Client IP and proxies

The fast path checks a crawler's IP against its operator's published ranges,
so the client IP must be one a client cannot pick. `X-Forwarded-For` is
client-controlled: every proxy appends the address it saw, so only the
entries your own proxies added are trustworthy, and those are on the right.

`trusted_proxies` lists those proxies. Entries:

| entry | means |
| --- | --- |
| `"10.0.0.0/8"`, `"2001:db8::/32"`, `"198.51.100.7"` | a CIDR or a single address |
| `"loopback"` | `127.0.0.0/8`, `::1/128` |
| `"private"` | `10/8`, `172.16/12`, `192.168/16`, `100.64/10`, `169.254/16`, `fc00::/7`, `fe80::/10` |
| `"cloudflare"` | the platform header `CF-Connecting-IP` is the client |
| `"vercel"` | `X-Vercel-Forwarded-For` is the client |
| `"fly"` | `Fly-Client-IP` is the client |
| `"netlify"` | `X-Nf-Client-Connection-Ip` is the client |

Resolution, identical in every Fencepost SDK (shared test vectors in
[`packages/testdata/client-ip.json`](../testdata/client-ip.json)):

0. Nothing configured: the socket peer is the client and **no header is
   read**, neither `X-Forwarded-For` nor a platform header.
1. A configured platform header that holds one valid address wins (first
   configured first), but only when the peer is in that platform's published
   ranges ([`packages/testdata/platform-ranges.json`](../testdata/platform-ranges.json):
   Cloudflare's list, Fly's private network; Vercel and Netlify publish none),
   the peer is itself a trusted proxy, or there is no peer at all (edge and
   serverless runtimes).
2. A peer (`scope["client"]`) outside the trusted ranges is the client; its
   `X-Forwarded-For` is ignored.
3. Otherwise `X-Forwarded-For` (all such headers, in order) is walked from
   the right: the first address outside the trusted ranges is the client. A
   malformed or empty entry stops the walk at the nearest trusted hop. When
   every hop is trusted, the leftmost entry is the client.
4. An unknown peer (no socket address, or not an address such as a Unix
   socket) counts as trusted: the walk starts at the rightmost entry.

Addresses lose surrounding blanks, brackets, a port and an IPv6 zone;
IPv6 is lower-cased and `::ffff:a.b.c.d` becomes `a.b.c.d`. Unknown preset
names and invalid CIDRs are ignored with a warning at start.

```python
trusted_proxies=["loopback"]     # uvicorn behind nginx on the same host
trusted_proxies=["private"]      # a load balancer in your VPC
trusted_proxies=["cloudflare"]   # origin only reachable via Cloudflare
trusted_proxies=["fly", "private"]
trusted_proxies=[]               # trust nothing: always the socket peer
```

**Unset (`None`, the default): the socket peer only (changed).**
No header is read; before, the leftmost `X-Forwarded-For` entry won, which let
any client pick its IP. The middleware logs one warning (logger `fencepost`)
when a request carries `X-Forwarded-For` and `trusted_proxies` is unset. Uvicorn's
own `--forwarded-allow-ips` rewrites only `scope["client"]`; with it in front,
`trusted_proxies=[]` takes that rewritten peer as is.

## The one rule

**The SDK never raises on the request path.** Timeouts, bad payloads, an
unreachable API, an expired license, bugs in the middleware itself — every
failure mode degrades to passing the request through to your app.

## Lifecycle

Background tasks (license refresh, event flushing) start on ASGI
`lifespan.startup` — or lazily on the first matched request if your server
doesn't emit lifespan events — and are cancelled and flushed cleanly on
`lifespan.shutdown`.

## Events and privacy

The reporter posts rows as `{"events":[...]}`. Each row holds exactly these
fields:

| field | content |
| --- | --- |
| `rid` | request id (also sent as `X-Fencepost-Request-Id`) |
| `ts` | epoch seconds (float) |
| `site` | the `site` argument, or `null` |
| `ip`, `ua` | client IP and User-Agent, as extracted |
| `path`, `method` | request path and method |
| `verdict`, `score`, `family`, `verified`, `mode`, `source`, `flagged` | from the decision (`family` falls back to the fast-path family) |
| `raw_tool` | whether the fast path saw a raw-tool UA |
| `charged` | pay-per-crawl (beta) decisions only: `true` for a charged allow, `false` otherwise |
| `referer_host` | host of a cross-site `Referer`, or `""` |
| `sample_rate` | requests this row stands for: `10` for a sampled allow, `1` otherwise |

- **Referer: host only, cross-site only.** `referer_host` is the hostname of
  an `http(s)` `Referer`, lowercased, without port, trailing dot or leading
  `www.`. It is `""` when the header is missing, unparsable, not http(s), or
  points at the request's own host (`x-forwarded-host`, else `host`), since
  same-site navigation is not a referral. The path, query, fragment, scheme,
  port and userinfo are never put in an event.
- **Sampling.** One allow in ten is kept (`allow_sample_rate`, default 10),
  with `sample_rate` set to that N. Every non-allow and every charged allow
  is kept, with `sample_rate: 1`. Unlike the Node and Go SDKs, a flagged allow
  (`on_error="allow-flagged"`) is sampled like any other allow. Request
  counts multiply each row by its `sample_rate`.
- **What the decision API keeps.** `/v1/events` maps each row before it
  reaches the analytics store: `ip` becomes its /24 (IPv4) or /48 (IPv6)
  network prefix and `ua` a 64-bit hash (the first 8 bytes of its SHA-256),
  so the raw IP and User-Agent never reach analytics. `path` loses any query
  or fragment, `site` is replaced by the site of the license that posted the
  batch (a row cannot claim another site), `referer_host` is reduced to a
  bare host again and `sample_rate` is clamped to 1..1000. `source` is kept
  only as a fast-path bit; `flagged` and `raw_tool` are not stored.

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

The page's return address is always a path on your own site (a target such as
`//evil.com` or `/\evil.com` returns to `/`), and its inline configuration is
escaped for the script element (`<`, `>`, `&`, U+2028, U+2029), so no request
path can inject markup or redirect elsewhere.
