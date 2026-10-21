# Fencepost — Cloudflare Worker template

A standalone, copy-paste Worker that filters AI scrapers through the Fencepost
decision API. It is a **template, not a published package**: copy `worker.ts`
into your Worker project and deploy it with wrangler. It implements the same
six SDK behaviours as `@fencepost/node`, using the same API via `fetch`.

## Setup

1. Copy `worker.ts` into your Worker project (e.g. `src/index.ts`).

2. Configure `wrangler.toml`:

   ```toml
   name = "my-site-fencepost"
   main = "src/index.ts"
   compatibility_date = "2025-01-01"

   [vars]
   FENCEPOST_API_URL = "https://api.fencepost.dev"
   FENCEPOST_MODE = "monitor"          # default for decisions without a mode; "off" = kill switch
   # FENCEPOST_ONERROR = "allow"       # or "allow-flagged"
   # FENCEPOST_ROUTES = "/blog/*,/docs/:path*"
   # FENCEPOST_SITE = "example.com"
   ```

3. Add your secret key:

   ```sh
   wrangler secret put FENCEPOST_KEY
   ```

4. Deploy:

   ```sh
   wrangler deploy
   ```

Run the Worker in front of your origin (route it on your zone). Requests the
Worker passes through are forwarded with `fetch(request)`.

## Mode

| value | behaviour |
| --- | --- |
| `monitor` (default) | Record only, never interrupt — for decisions that carry no mode of their own. |
| `enforce` | Act on verdicts — for decisions that carry no mode of their own. |
| `off` | Kill switch: every request is forwarded untouched. No API calls, no events, no headers. |

Whenever the decision API returns a mode (the route rule's mode, or the site
default, set in the dashboard), the Worker follows it; `FENCEPOST_MODE` only
applies to decisions without one, such as fast-path and fail-open decisions.
So you turn on enforcement in the dashboard, with no redeploy. Any other
value falls back to `monitor`. In an emergency, set `FENCEPOST_MODE = "off"`
and redeploy to take Fencepost out of the path entirely.

## Behaviour

| Behaviour | Implementation |
| --- | --- |
| extract | ip (`cf-connecting-ip` only, the `cloudflare` trusted-proxy preset; `X-Forwarded-For` is never read), ua, selected headers in order (including the pay-per-crawl `crawler-max-price` / `crawler-exact-price`), the normalised path (`packages/testdata/paths.json`: `/%62log/x`, `//blog//x` and `/a/../blog/x` are `/blog/x`; signed requests send the exact path), method, fencepost token/cookie. `FENCEPOST_ROUTES` matches the normalised path case-insensitively |
| fast-path | raw-tool UAs (curl, python-requests, Go-http-client, Scrapy, ...) decided locally from the license policy snapshot; everything else asks the API |
| decide | `POST /v1/decide`, hard 25 ms timeout; on timeout/error: allow (fail-open) |
| enforce | allow → pass · limit → 429 + Retry-After · cache → pass + `X-Fencepost-Cache-Hint` · tarpit → delay ≤ 5 s then pass · block → 403 (or policy status; a pay-per-crawl 402 carries `crawler-price` and decide's `body`) · a charged allow passes with `crawler-charged`. In `monitor` mode (the decision's, or `FENCEPOST_MODE` when it has none): never enforce, record only |
| report | batched events (`{"events":[…]}`, flushed at 50 rows or after 5 s) to `POST /v1/events` via `ctx.waitUntil`, fire-and-forget. Sampling: 1 in 10 plain allows, kept with `sample_rate: 10`; every non-allow, every charged allow and every flagged allow (`FENCEPOST_ONERROR = "allow-flagged"`) with `sample_rate: 1`. Charge decisions add `charged` (`true` for a charged allow). Each row carries `verified` (the decision's flag, `false` when absent) and `referer_host`: only the host of a **cross-site** Referer (lower-cased, `www.` stripped; `""` when absent, not http(s), or same-site) — never the path, query or full URL |
| refresh-license | `GET /v1/license` cached per isolate for 6 h, each fetch aborted after 5 s; the first requests of an isolate wait for it at most 500 ms together, then pass through while it carries on; a failed fetch is retried at most every 30 s; 402 → no-op (warn once/hour); unreachable → cached jwt until expiry (24 h), then no-op |

## Web Bot Auth

Signed agents (RFC 9421 HTTP Message Signatures) are verified by the decision
API. The Worker forwards `signature`, `signature-input` and `signature-agent`
verbatim and, for signed requests only, also the host as `authority` and the
query with the path — the signature base covers them. Unsigned traffic keeps
the bare path and no host.

## Pay-per-crawl (beta)

| decision | enforce | monitor |
| --- | --- | --- |
| `block` + `status: 402` | respond 402 with the allowlisted `headers` (`crawler-price`, `crawler-error`) and decide's `body`, plus `X-Fencepost-Request-Id` | pass, nothing added |
| `allow` + `charged: true` | forward to the origin and add the allowlisted `headers` (`crawler-charged`) to its response | pass, nothing added |

Only `headers` entries whose name matches `^crawler-[a-z0-9-]{1,48}$` and
whose value is at most 256 printable ASCII characters (no CR, LF or NUL) are
applied, at most 8 of them; a decide response can never set `Set-Cookie`,
`Location` or any other header. Decide's `body` is used when it is at most
2048 bytes (UTF-8), with the request id appended; otherwise the default text.
The Worker keeps no verdict cache, so every charge decision reaches decide.

## Fail-open guarantee

The Worker never throws on the request path. Any internal failure — license
unavailable, decide timeout, malformed response — results in the request being
forwarded to your origin untouched.

## Idle sites show "stale"

A Worker runs only while it serves a request, so it cannot send the SDKs'
idle keep-alive (`POST /v1/heartbeat`). The dashboard marks the site
**stale** after 10 minutes without traffic; that is expected for a Worker
and goes away with the next request.
