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
   FENCEPOST_MODE = "monitor"          # switch to "enforce" when ready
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

## Behaviour

| Behaviour | Implementation |
| --- | --- |
| extract | ip (`cf-connecting-ip`), ua, selected headers in order, path, method, fencepost token/cookie |
| fast-path | raw-tool UAs (curl, python-requests, Go-http-client, Scrapy, ...) decided locally from the license policy snapshot; everything else asks the API |
| decide | `POST /v1/decide`, hard 25 ms timeout; on timeout/error: allow (fail-open) |
| enforce | allow → pass · limit → 429 + Retry-After · cache → pass + `X-Fencepost-Cache-Hint` · tarpit → delay ≤ 5 s then pass · block → 403 (or policy status). In `monitor` mode: never enforce, record only |
| report | batched events to `POST /v1/events` via `ctx.waitUntil` — 1-in-10 sample for allows, every non-allow; fire-and-forget |
| refresh-license | `GET /v1/license` cached per isolate for 6 h; 402 → no-op (warn once/hour); unreachable → cached jwt until expiry (24 h), then no-op |

## Fail-open guarantee

The Worker never throws on the request path. Any internal failure — license
unavailable, decide timeout, malformed response — results in the request being
forwarded to your origin untouched.
