# @fencepost/node

Fencepost SDK for Node.js (18+), with a Next.js middleware wrapper and a
Cloudflare Worker template. Fencepost is a hosted AI-scraper filtering
service: this SDK is an open-source shell that extracts request features,
consults the Fencepost decision API, and enforces verdicts
(`allow | limit | cache | tarpit | block`). All intelligence — tables,
weights, policy — comes from the server against a license JWT.

- **Zero runtime dependencies** (global `fetch`), ESM + CJS.
- **Fail-open always**: the SDK never throws on your request path and never
  blocks on reporting.


> **Behaviour change (unreleased).** Without `trustedProxies` the client IP is
> now the socket peer only; no `X-Forwarded-For` or platform header is read.
> Behind a proxy, load balancer or CDN, set `trustedProxies` (see
> [Client IP and proxies](#client-ip-and-proxies)), or every visitor gets your
> proxy's address. Verdicts are also cached per route now, and paths are
> normalised. Details: [CHANGELOG](CHANGELOG.md).

## Install

```sh
pnpm add @fencepost/node   # or npm / yarn
```

## Next.js middleware

```ts
// middleware.ts
import { fencepost } from "@fencepost/node/next";

export default fencepost({
  key: process.env.FENCEPOST_KEY,
  mode: "monitor", // flip routes to enforce in the dashboard, no redeploy
  routes: ["/blog/:path*"],
  onError: "allow",
  trustedProxies: ["vercel"], // see "Client IP and proxies"
});

export const config = { matcher: ["/((?!_next|static).*)"] };
```

`next` is only needed as your app's own dependency — the wrapper is typed
against a minimal structural interface and this package compiles without it.

## Core API (any Node server)

```ts
import { createFencepost } from "@fencepost/node";

const fp = createFencepost({
  key: process.env.FENCEPOST_KEY,
  mode: "enforce",
  routes: ["/blog/:path*", "/docs/*"],
  onError: "allow",
});

// e.g. in an http/express/fastify handler:
const decision = await fp.handle({
  ip: req.socket.remoteAddress, // the peer; see "Client IP and proxies"
  method: req.method,
  path: req.url,
  headers: req.headers,
});

if (decision.plan.kind === "respond") {
  res.writeHead(decision.plan.status ?? 403, decision.plan.headers);
  res.end(decision.plan.body);
} else {
  for (const [k, v] of Object.entries(decision.plan.headers)) res.setHeader(k, v);
  next(); // pass through (any tarpit delay was already awaited)
}

// on shutdown:
fp.close();
```

### Decision shape

`handle()` resolves (never rejects) with:

| field | meaning |
| --- | --- |
| `verdict` | `allow` \| `limit` \| `cache` \| `tarpit` \| `block` |
| `requestId` | ulid-like id, also sent to the API and echoed in `X-Fencepost-Request-Id` |
| `mode` | effective mode: the decision API's, else the configured one (`monitor` never enforces; `off` when switched off) |
| `enforced` | whether `plan` reflects enforcement |
| `source` | `fastpath` \| `cache` \| `api` \| `error` \| `noop` \| `bypass` \| `off` |
| `plan` | `{ kind: "pass" \| "respond", headers, status?, body?, delayMs? }` |
| `flagged` | set when `onError: "allow-flagged"` kicked in |
| `charged` | pay-per-crawl (beta): set on charge decisions only, `true` for a charged allow |

## Configuration

| option | default | description |
| --- | --- | --- |
| `key` | — | Fencepost secret key. Missing ⇒ warn once and no-op. |
| `apiUrl` | `$FENCEPOST_API_URL` or `https://api.fencepost.dev` | API base URL. |
| `site` | — | Site identifier sent with decide/event calls. |
| `mode` | `"monitor"` | `"monitor"` (record only, never interrupt) or `"enforce"` (act on verdicts) is the default for decisions that carry no mode of their own (fast-path, fail-open): whenever the decision API returns a mode, the route rule's mode set in the dashboard, the SDK follows it. `"off"` is the kill switch: the SDK does nothing, with no API calls, no events and no headers. Any other value means `"monitor"`. |
| `routes` | all | Route patterns; non-matching requests are allowed with **no** processing. Matched case-insensitively against the normalised path (`/%62log/x`, `//blog//x` and `/a/../blog/x` are `/blog/x`). |
| `onError` | `"allow"` | On decide timeout/error: `"allow"` or `"allow-flagged"` (adds `X-Fencepost-Flagged: 1`). |
| `cachePath` | — | Optional file path to persist the license/tables cache (written owner-only, `0600`, via a temp file and rename: it holds the license JWT). |
| `tarpitMs` | `2000` | Tarpit delay, capped at 5000 ms. |
| `maxCacheEntries` | `10000` | Bound of the verdict LRU cache (keyed by `ip`, `ua`, method and normalised path). |
| `exposeTrafficClass` | `false` | Bot-free analytics: put a coarse `human` / `automated` flag on pass decisions (`decision.trafficClass`, `x-fencepost-traffic` header). See [Bot-free analytics](#bot-free-analytics-opt-in). |
| `trustedProxies` | unset (socket address only; Next.js: Vercel/Netlify detected) | Proxies whose `x-forwarded-for` entries are believed: CIDRs, addresses, `"loopback"`, `"private"`, or a platform (`"cloudflare"`, `"vercel"`, `"fly"`, `"netlify"`). See [Client IP and proxies](#client-ip-and-proxies). |
| `keepAlive` | auto | Idle keep-alive (README "Keep-alive (idle sites)"): on in a long-lived Node.js process, off in edge runtimes, Cloudflare Workers and serverless functions. `true` forces it on, `false` switches it off. |
| `onDecision` | — | `(decision, context) => void`, called after every decision (bypassed, no-op and kill-switch ones too) with the request facts it was made from. See [Status and the decision hook](#status-and-the-decision-hook). |

### Status and the decision hook

`fp.status()` (also on the Next.js middleware function) returns a snapshot
of what the SDK knows, for a status page or a log line; it never throws:

| field | content |
| --- | --- |
| `version`, `mode`, `apiUrl`, `site` | the package version and the configured values (`mode` is the configured default; each decision carries its own effective mode) |
| `license.state` | `off` (kill switch) · `no-key` · `loading` (boot fetch in flight) · `ok` · `payment-required` (402: the SDK is a no-op) · `rejected` (401 or another 4xx: wrong key) · `unreachable` (no answer yet, or the cached license expired while the API was down) · `expired` |
| `license.claims` | `site`, `plan`, `region`, `tables` from the license JWT — only these, never the token itself |
| `license.fetchedAt`, `expiresAt`, `lastAttemptAt`, `lastError` | epoch ms and the last failure message (`fetch failed: ECONNREFUSED …`, `license fetch failed: 401`) |
| `tablesVersion`, `policySnapshot` | the operator tables in use and whether the license carried a policy snapshot (fast-path verdicts need one) |
| `decide` | `url`, `calls`, `errors` (non-2xx, malformed, network), `timeouts` (the 25 ms deadline), `lastLatencyMs`, `lastOkAt`, `lastError`, `lastErrorAt` |
| `events` | `queued`, `recorded` (after sampling), `sent` (accepted with 2xx), `batches`, `failed`, `dropped` (no license at flush time), `lastFlushAt`, `lastError` |
| `keepAlive` | `state` (`on` · `off` · `unavailable`), `reason` (why it is not on), `intervalMs`, `sent`, `failed`, `lastSentAt`, `lastOkAt`, `lastError` |
| `decisions` | counters by `source` (`fastpath`, `cache`, `api`, `error`, `noop`, `bypass`, `off`) |
| `lastError` | the most recent problem of any kind: `{ at, where: "license" \| "decide" \| "events", message }` |

`onDecision(decision, context)` runs after every `handle()` — including
bypassed routes, no-key no-ops and the kill switch — with `context` =
`{ path, method, ip, ua, latencyMs, decideLatencyMs? }`. It is not awaited and
anything it throws is swallowed, so it can never slow down or break a
request. A challenge page shows up as `decision.reason === "challenge"` with
`plan.status` 200; a pay-per-crawl demand as `plan.status` 402.

```ts
const fp = createFencepost({
  key: process.env.FENCEPOST_KEY,
  onDecision: (d, c) =>
    console.log(`${c.method} ${c.path} ${c.ua ?? "-"} -> ${d.verdict} (${d.source}, ${c.latencyMs} ms)`),
});
setInterval(() => console.log(fp.status().license.state), 60_000);
```

The install testbed (`apps/testbed` in the repository) is a Next.js site
built on exactly these two: a live status panel, the last 50 decisions and
one-click simulated visitors, to check an installation end to end.

### Mode precedence and the kill switch

The dashboard's per-route mode is the source of truth: a decision from the
API carries the matched route rule's mode (or the site default), and the SDK
follows it, so you flip a route from monitor to enforce in the dashboard
with no redeploy. The `mode` option is only the default for decisions that
carry none: fast-path verdicts, cached verdicts without a mode, and
fail-open decisions.

`mode: "off"` takes Fencepost out of the path entirely: no license fetch,
no decide calls, no events, no headers; every request passes straight
through. It is the emergency switch: wire it to an env var, for example
`mode: process.env.FENCEPOST_MODE === "off" ? "off" : "monitor"`, then set
`FENCEPOST_MODE=off` and redeploy or restart.

### Client IP and proxies

The fast path checks a crawler's IP against its operator's published ranges,
so the client IP must be one a client cannot pick. `x-forwarded-for` is
client-controlled: every proxy appends the address it saw, so only the
entries your own proxies added are trustworthy, and those are on the right.

`trustedProxies` lists those proxies. Entries:

| entry | means |
| --- | --- |
| `"10.0.0.0/8"`, `"2001:db8::/32"`, `"198.51.100.7"` | a CIDR or a single address |
| `"loopback"` | `127.0.0.0/8`, `::1/128` |
| `"private"` | `10/8`, `172.16/12`, `192.168/16`, `100.64/10`, `169.254/16`, `fc00::/7`, `fe80::/10` |
| `"cloudflare"` | the platform header `cf-connecting-ip` is the client |
| `"vercel"` | `x-vercel-forwarded-for` is the client |
| `"fly"` | `fly-client-ip` is the client |
| `"netlify"` | `x-nf-client-connection-ip` is the client |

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
2. A peer (`ip` passed to `handle`) outside the trusted ranges is the client;
   its `x-forwarded-for` is ignored.
3. Otherwise `x-forwarded-for` (all such headers, in order) is walked from
   the right: the first address outside the trusted ranges is the client. A
   malformed or empty entry stops the walk at the nearest trusted hop. When
   every hop is trusted, the leftmost entry is the client.
4. No peer (Next.js middleware has no socket address) counts as a trusted
   peer: the walk starts at the rightmost entry.

Addresses lose surrounding blanks, brackets, a port and an IPv6 zone;
IPv6 is lower-cased and `::ffff:a.b.c.d` becomes `a.b.c.d`. Unknown preset
names and invalid CIDRs are ignored with a warning at start.

```ts
trustedProxies: ["loopback"]            // nginx on the same host
trustedProxies: ["private"]             // a load balancer in your VPC
trustedProxies: ["cloudflare"]          // origin only reachable via Cloudflare
trustedProxies: ["vercel"]              // Next.js on Vercel
trustedProxies: []                      // trust nothing: always the peer
```

**Unset (the default): the peer address only (changed).** No
header is read; before, the leftmost `x-forwarded-for` entry was used when no
`ip` was passed, which any client can set. The SDK warns once per instance
when a request carries `x-forwarded-for` and `trustedProxies` is unset.

**Next.js:** middleware has no socket address, so `fencepost()` from
`@fencepost/node/next` picks the platform preset itself when `trustedProxies`
is unset: `["vercel"]` on Vercel (`VERCEL=1`, a Vercel system environment
variable) and `["netlify"]` on Netlify (`NETLIFY=true`, or the `Netlify`
global of its edge runtime). Anywhere else it warns once and sends **no
client IP** (decide then scores on the other signals) until you set it, for
example `["loopback"]` behind a reverse proxy on the same host, or
`["cloudflare"]` with the origin locked to Cloudflare. An explicit
`trustedProxies` always wins over detection.

### Route patterns

```
/blog            exact
/blog/:slug      one segment
/blog/:path*     zero or more segments (also matches /blog)
/docs/:rest+     one or more segments
/docs/*          one or more segments
/api/*/items     '*' mid-pattern = exactly one segment
```

Paths are normalised before anything looks at them, the same way in every
SDK ([`packages/testdata/paths.json`](../testdata/paths.json)): percent-escapes
are decoded (except `%2F`, `%25`, `%3F`, `%23` and control characters), runs of
`/` collapse and `.` / `..` segments are resolved, so `/%62log/x`, `//blog//x`
and `/a/../blog/x` are all `/blog/x`. Route patterns match that path
case-insensitively (`/BLOG/x` is under `/blog/*`). The decision API gets the
same normalised path (a Web Bot Auth signed request keeps the exact path its
signature covers), and the verdict cache and events use it too.

## The six behaviours

1. **extract** — compact feature set from the inbound request: ip (see
   [Client IP and proxies](#client-ip-and-proxies)), ua, selected headers in order as
   `[name, value]` pairs (`accept`, `accept-language`, `accept-encoding`,
   `referer`, `sec-fetch-*`, the Web Bot Auth `signature*` headers and the
   pay-per-crawl `crawler-max-price` / `crawler-exact-price`), path, method,
   and the fencepost token
   (`X-Fencepost-Token` header or `_fencepost` cookie) if present.
2. **fast-path** — UA+IP checked against cached operator/search-engine tables
   (`GET /v1/tables/{version}`). A confident match — UA token **and** IP
   inside the family's published ranges, or a raw-tool UA like
   `python-requests`/`curl`/`Go-http-client`/`Scrapy` — returns a verdict
   locally from the policy snapshot shipped with the license, with no network
   call. CIDR matching (IPv4 + IPv6) is implemented in-SDK. When in doubt
   (impersonators, unverifiable entries, search engines needing rDNS), it
   falls through to the API.
3. **decide** — `POST /v1/decide` with `Authorization: Bearer <license-jwt>`
   and body `{site, rid, ip, method, path, ua, hdr, ja4, tok}` (+ `h2` when
   there is an [HTTP/2 fingerprint](#http2-fingerprint)). **Hard 25 ms
   timeout.** Verdicts are cached per `ip`, `ua`, method and normalised path (never across routes: route rules, honeypots and challenge/charge routes depend on the path) for `ttl` seconds in a bounded
   LRU (max 10k entries); a `ttl` of 0 and every pay-per-crawl decision are
   never cached. On timeout or error the configured `onError` applies.
4. **enforce** — `allow`: pass · `limit`: 429 + `Retry-After` · `cache`: pass
   with `X-Fencepost-Cache-Hint` (serving snapshots is the platform's job in
   v1) · `tarpit`: delay ≤ 5 s then pass · `block`: 403 (or policy-provided
   status) with a short plain-text body including the request id. When the
   effective mode is `monitor` the SDK **never** enforces — it records only.
   Every enforced response carries `X-Fencepost-Request-Id`.
5. **report** — sampled async events to `POST /v1/events`: batched, flushed
   every 5 s or at 50 events, fire-and-forget, never throws. 1-in-10 sample
   for plain allows; every non-allow and every flagged allow is reported
   (see [Events and privacy](#events-and-privacy)).
6. **refresh-license** — on boot and every 6 h, `GET /v1/license` with the
   secret key returns `{jwt, tables}` (+ policy snapshot), cached in memory
   (and on disk via `cachePath`). A 402 turns the SDK into a **no-op**
   (fail-open, warned once per hour). If the API is unreachable, the cached
   jwt+tables keep working until jwt expiry (24 h), then the SDK no-ops.
   One fetch (license and tables together) gets **10 s**; a hanging license
   API never leaves the SDK waiting on it. While no license has been
   obtained at all (the API was down when the process started and nothing is
   cached), the fetch is retried with a capped backoff instead: after 5 s,
   then doubling, at most 5 min apart, each wait ±20 % — so a start-up race
   never costs 6 h of filtering, and a fleet does not retry in step.

### Keep-alive (idle sites)

The dashboard marks a site **stale** when decide has heard nothing from its
SDK for over 10 minutes. A site with no traffic makes no decide calls, so the
SDK sends `POST /v1/heartbeat` (license JWT, no body, 204) about every
5 minutes (±10 % jitter) — and only when no decide call or event batch went
out in that time, so a busy site sends none. The timer is unref'd (it never
keeps the process alive), the call has its own 5 s budget, runs off the
request path and fails silently (`status().keepAlive.lastError`).

| where the SDK runs | keep-alive |
| --- | --- |
| a long-lived Node.js server (`createFencepost` in Express, Fastify, `node:http`, Next.js middleware with `runtime: "nodejs"`) | on |
| Next.js middleware on the edge runtime under a self-hosted `next start` | `unavailable` by default (the SDK cannot tell it from Vercel Edge); set `keepAlive: true` |
| Vercel Edge / Next.js middleware on Vercel, Cloudflare Workers, AWS Lambda, Cloud Functions | `unavailable`: no background timer runs between requests. The site reports while it serves traffic, so an idle site shows stale; that is expected there |

`keepAlive: false` switches it off everywhere.

## HTTP/2 fingerprint

The decision API can score the client's HTTP/2 fingerprint in the Akamai
format (SETTINGS, WINDOW_UPDATE, PRIORITY, pseudo-header order — Black Hat
EU 2017, "Passive Fingerprinting of HTTP/2 Clients"):

```
1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p
```

A browser User-Agent on a Go, curl, httpx or node fingerprint is strong
evidence of impersonation. It is only ever evidence in the score, never a
block by itself, and it is sent as `h2` only when there is one. Two sources:

| source | what you get | how |
| --- | --- | --- |
| Fronting proxy header | full fingerprint | The proxy computes it and sets a request header; the SDK forwards it after a shape check. Default header `x-h2-fingerprint`, set `h2: { header: "..." }` to rename, `false` to disable. |
| Native `node:http2` | partial: SETTINGS and pseudo-header order only | When the request came in over `node:http2`, pass `stream: req.stream, rawHeaders: req.rawHeaders` (or the `Http2ServerRequest` itself) to `handle()`. |

Node exposes the SETTINGS the client sent only as effective values
(`session.remoteSettings`), not their order or which were sent at their
default, and does not expose WINDOW_UPDATE or PRIORITY frames at all. The
native capture therefore sends the non-default settings sorted by id with
`*` for the two parts it cannot see, e.g.
`1:65536;2:0;4:6291456;6:262144|*|*|m,a,s,p`, and the API compares it on
those parts only.

`h2: { native }` decides when the native capture is used: `"auto"`
(default) only when the request has no `x-forwarded-for`, `forwarded`,
`via` or `x-real-ip` header — behind a proxy Node sees the proxy's HTTP/2
stack, not the client's, so the proxy header is used instead; `"always"`;
or `"off"`. Plain `node:http` (HTTP/1.1) requests have no native
fingerprint.

```ts
import http2 from "node:http2";

const fp = createFencepost({ key: process.env.FENCEPOST_KEY, h2: { header: "x-h2-fingerprint" } });

http2.createSecureServer({ key, cert, allowHTTP1: true }, async (req, res) => {
  const decision = await fp.handle({
    ip: req.socket.remoteAddress,
    method: req.method,
    path: req.url,
    headers: req.headers,
    stream: req.stream, // node:http2 only: native capture
    rawHeaders: req.rawHeaders,
  });
  // ... enforce decision.plan as above
});
```

Proxies: [nginx-ssl-fingerprint](https://github.com/phuslu/nginx-ssl-fingerprint)
exposes `$http2_fingerprint` in this format
(`proxy_set_header X-H2-Fingerprint $http2_fingerprint;`). Make sure the
proxy **overwrites** the header: if it only passes it through, a client can
set it. We found no built-in equivalent in Caddy, Envoy, Cloudflare or
Fastly. Every capture path fails open: a missing or malformed value is
simply not sent.

## Fail-open guarantees

- `handle()` **never rejects**; every internal failure resolves to an allow.
- Event reporting is fire-and-forget and never blocks or throws.
- License problems (402, expiry, unreachable API) degrade to a pass-through
  no-op with an hourly warning — your site stays up, unfiltered.
- Requests outside `routes` are passed through with zero processing.

## Events and privacy

Behaviour 5 posts rows as `{"events":[...]}`. Each row holds exactly these
fields:

| field | content |
| --- | --- |
| `rid` | request id (also sent as `X-Fencepost-Request-Id`) |
| `ts` | epoch milliseconds |
| `site` | the `site` option, when set |
| `ip`, `ua` | client IP and User-Agent, as extracted (behaviour 1) |
| `path`, `method` | request path and method |
| `verdict`, `source`, `mode`, `family`, `verified`, `score`, `flagged` | from the decision |
| `charged` | pay-per-crawl (beta) decisions only: `true` for a charged allow, `false` otherwise |
| `referer_host` | host of a cross-site `Referer`, or `""` |
| `sample_rate` | requests this row stands for: `10` for a sampled allow, `1` otherwise |

- **Referer: host only, cross-site only.** `referer_host` is the hostname of
  an `http(s)` `Referer`, lowercased, without port, trailing dot or leading
  `www.`. It is `""` when the header is missing, unparsable, not http(s), or
  points at the request's own host (`x-forwarded-host`, else `host`), since
  same-site navigation is not a referral. The path, query, fragment, scheme,
  port and userinfo are never put in an event. (The `referer` header is still
  one of the `hdr` pairs on the decide call, behaviour 3.)
- **Sampling.** One plain allow in ten is kept, with `sample_rate: 10`.
  Every non-allow, every flagged allow and every charged allow is kept, with
  `sample_rate: 1`.
  Request counts multiply each row by its `sample_rate`.
- **What the decision API keeps.** `/v1/events` maps each row before it
  reaches the analytics store: `ip` becomes its /24 (IPv4) or /48 (IPv6)
  network prefix and `ua` a 64-bit hash (the first 8 bytes of its SHA-256),
  so the raw IP and User-Agent never reach analytics. `path` loses any query
  or fragment, `site` is replaced by the site of the license that posted the
  batch (a row cannot claim another site), `referer_host` is reduced to a
  bare host again and `sample_rate` is clamped to 1..1000. `source` is kept
  only as a fast-path bit; `flagged` is not stored.

## Pay-per-crawl (beta)

When a site's policy charges verified AI crawlers, the decision API answers
with HTTP 402 and a price, and lets a crawler through once it declares it
will pay (`crawler-max-price` or `crawler-exact-price`, forwarded in `hdr`).
Nothing is settled: "charged" means "would be billed". The SDK applies the
decision like this:

| decision | enforce | monitor |
| --- | --- | --- |
| `block` + `status: 402` | respond 402 with the allowlisted `headers` (`crawler-price`, `crawler-error`) and decide's `body`, plus `X-Fencepost-Request-Id` | pass, nothing added |
| `allow` + `charged: true` | pass and add the allowlisted `headers` (`crawler-charged`) to the response | pass, nothing added |

The `headers` map comes from the network, so only safe entries are applied:
names matching `^crawler-[a-z0-9-]{1,48}$` (case-insensitive; the only names
the decision API documents), values of at most 256 printable ASCII
characters (no CR, LF or NUL), at most 8 entries. Anything else, such as
`Set-Cookie`, `Location` or `Content-Type`, is dropped. Decide's `body` is
used when it is at most 2048 bytes (UTF-8) without NUL, with the request id
appended; otherwise the 402 carries the default `Access denied.` text. A
charge decision is never cached. With the Next.js wrapper a charged allow
continues as `NextResponse.next()` with `crawler-charged` set.

## Bot-free analytics (opt-in)

GA4 and Plausible count page loads that ran their tag. Both already drop
bots on known lists, and most crawlers never run JavaScript, so what still
inflates them is automation driving a real browser (headless Chrome and
similar). Fencepost scores those requests on the server, before the page is
rendered. Two ways to use that, neither of which sends anything to your
analytics vendor by itself:

1. **Compare, don't change** (no SDK change needed): download
   `GET /api/v1/export/human-traffic?range=7d&granularity=day&format=csv`
   from the control plane and put `human_requests` next to your analytics'
   pageviews per page and day. This is the honest default.
2. **Tag automated page loads in the browser** (this section, off by default):
   the SDK hands the page a coarse flag, and your existing tag labels or skips
   automated loads.

```ts
import { analyticsSnippet, createFencepost } from "@fencepost/node";

const fp = createFencepost({ key: process.env.FENCEPOST_KEY, exposeTrafficClass: true });

app.get("/blog/:slug", async (req, res) => {
  const d = await fp.handle({ method: req.method, path: req.url, headers: req.headers });
  // ...apply d.plan as usual, then render. Print the flag BEFORE the analytics tag:
  res.send(`<head>${analyticsSnippet(d, { nonce: res.locals.cspNonce })}
    <script async src="https://www.googletagmanager.com/gtag/js?id=G-XXXX"></script>
    <script nonce="...">
      window.dataLayer = window.dataLayer || [];
      function gtag(){dataLayer.push(arguments);}
      gtag('js', new Date());
      // GA4: label every event, then register "fp_traffic" as an event-scoped
      // custom dimension and exclude "automated" in reports / comparisons.
      gtag('config', 'G-XXXX', { fp_traffic: window.fencepostTraffic || 'unclassified' });
    </script>
    <!-- Plausible: skip automated loads entirely, or record them as a custom
         property (customProperties: { fp_traffic: window.fencepostTraffic })
         and filter on it. -->
  </head>...`);
});
```

What it does and does not do:

- `exposeTrafficClass: false` (the default) means no flag, no header, and
  `analyticsSnippet()` returns `""`.
- When on, a **pass** decision the SDK actually classified (fast path, cache
  or decide API) gets `decision.trafficClass` = `"human"` (no family and score
  below 20, the same rule as the dashboard) or `"automated"`, plus the response
  header `x-fencepost-traffic`. A request the SDK could not classify (bypassed
  route, no key, decide unreachable, kill switch) carries no flag, so the page
  never claims "human" without evidence. Enforced responses (403/429) carry
  nothing because they never render your page.
- Only that coarse flag is exposed. Scores, families, reasons and request ids
  never reach the page, and events reported to Fencepost are unchanged.
- `analyticsSnippet()` writes a fixed `<script>window.fencepostTraffic="…";</script>`
  and refuses any global name that is not a plain identifier and any nonce
  outside the base64 characters.

Before turning it on:

- **Caching.** The flag is per request. A page cached by a CDN or a shared
  cache would serve one visitor's flag to everyone. Use it only on HTML that is
  rendered per request (`Cache-Control: private` or `no-store`), or read the
  `x-fencepost-traffic` header in a log pipeline instead of the page.
- **It tells a bot that it was detected.** A bot operator can read the flag
  and tune their bot until it flips to `"human"`. That is why it is coarse and
  off by default. If that matters for your site, stay with option 1.
- **It labels, it does not delete.** GA4 and Plausible keep the automated page
  loads (unless your tag skips them); you filter them out at report time. Data
  collected before you turned it on is unchanged.
- **Next.js:** the `fencepost()` middleware wrapper does not forward the flag
  to your pages in this release; use the core API in a custom server or route
  handler, or option 1.

Other SDKs: the same pattern applies. Classify only decisions with a real
source, expose only `human` / `automated`, keep it behind an off-by-default
option, and never put it on cached responses.

Sources (checked 2026-10-15):
[GA4 known bot-traffic exclusion](https://support.google.com/analytics/answer/9888366)
(always on, cannot be turned off or measured);
[GA4 Measurement Protocol](https://developers.google.com/analytics/devguides/collection/protocol/ga4)
("augment … not replace" tagging; it sends events, it cannot remove them);
[GA4 Data API runReport](https://developers.google.com/analytics/devguides/reporting/data/v1/basics)
and its [schema](https://developers.google.com/analytics/devguides/reporting/data/v1/api-schema)
(`pagePath`, `date`, `dateHour`);
[Plausible Events API](https://plausible.io/docs/events-api)
(records events, applies its own bot filtering, `x-plausible-dropped`);
[Plausible Stats API v2](https://plausible.io/docs/stats-api) (read-only;
`event:page`, `time:day`, `time:hour`);
[Plausible custom properties for pageviews](https://plausible.io/docs/custom-props/for-pageviews);
[Plausible exclusion flag](https://plausible.io/docs/excluding-localstorage);
[Plausible's bot-filtering test against GA4](https://plausible.io/blog/testing-bot-traffic-filtering-google-analytics)
(GA4 recorded simulated bot traffic including headless browsers; vendor test).

## Cloudflare Worker

A standalone copy-paste template (not a published package) lives in
[`templates/cloudflare-worker/`](./templates/cloudflare-worker/README.md).

## Development

```sh
pnpm --filter @fencepost/node lint
pnpm --filter @fencepost/node test
pnpm --filter @fencepost/node build
```

## Client challenge

When the site policy enables it, the decision API can answer with
`challenge_required` for traffic it is unsure about. The SDK then serves a
small self-contained proof-of-work page: the browser hashes until it finds a
suffix whose SHA-256 begins with N zero bits (milliseconds of work), stores
the solved token in the `_fencepost` cookie and reloads once. The cookie
travels back as `tok` on later decisions, where a valid proof lowers the
automation score.

The guards matter more than the mechanism:

- only HTML navigations are ever challenged — never an API call, never an
  asset, so a fetch() or a script tag is untouched;
- at most once per navigation, enforced by a query marker, so a client that
  cannot solve it cannot be trapped in a reload loop;
- monitor mode never interrupts;
- any failure (no token, no WebCrypto, a malformed payload) falls through to
  the original request.

It raises the cost of scraping. It is not a CAPTCHA and does not claim to
stop a determined adversary.

The page's return address is always a path on your own site (a target such as
`//evil.com` or `/\evil.com` returns to `/`), and its inline configuration is
escaped for the script element (`<`, `>`, `&`, U+2028, U+2029), so no request
path can inject markup or redirect elsewhere.
