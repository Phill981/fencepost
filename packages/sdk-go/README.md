# fencepost (Go)

Fencepost SDK for Go (1.23+): `net/http` middleware. Fencepost is a hosted
AI-scraper filtering service. This SDK is an open-source shell: it extracts
request features, asks the Fencepost decision API, and enforces the verdict
(`allow | limit | cache | tarpit | block`). All the intelligence (tables,
weights, policy) comes from the server and is unlocked by a license JWT.

- **Zero dependencies.** Standard library only (`net/http`, `net/netip`).
- **Fails open, always.** The SDK never panics or returns an error on your
  request path, and reporting never blocks a request.


> **Behaviour change (unreleased).** Without `TrustedProxies` the client IP is
> now the socket peer only; no `X-Forwarded-For` or platform header is read.
> Behind a proxy, load balancer or CDN, set `TrustedProxies` (see
> [Client IP and proxies](#client-ip-and-proxies)), or every visitor gets your
> proxy's address. Verdicts are also cached per route now, and paths are
> normalised. Details: [CHANGELOG](CHANGELOG.md).

## Install

```sh
go get github.com/fencepost-dev/fencepost/packages/sdk-go
```

## Usage

```go
fp := fencepost.New(fencepost.Config{Key: os.Getenv("FENCEPOST_KEY"), Mode: "monitor",
	Routes: []string{"/blog/:path*"}})
defer fp.Close()

http.ListenAndServe(":8080", fp.Middleware(mux))
```

`Middleware` has the standard `func(http.Handler) http.Handler` shape, so it
plugs straight into chi (`r.Use(fp.Middleware)`), gorilla/mux, and anything
else built on `net/http`. Your module needs no extra dependency.

### Decision only

If your framework wants the decision but not the enforcement:

```go
d := fp.Decide(r)         // never panics; waits at most 25 ms for the API
if fp.Apply(w, r, d) {    // writes 403/429/challenge, or waits out a tarpit
	return                // and sets headers, then returns false
}
next.ServeHTTP(w, r)
```

`Decide` reports a tarpit as `d.Plan.Delay` and does not sleep. `Apply`
does the waiting, and `Middleware` is `Decide` followed by `Apply`.

| `Decision` field | meaning |
| --- | --- |
| `Verdict` | `allow` \| `limit` \| `cache` \| `tarpit` \| `block` |
| `RequestID` | ulid-like id, sent to the API as `rid` and echoed in `X-Fencepost-Request-Id` |
| `Mode` | effective mode: the decision API's, else the configured one (`monitor` never enforces; `off` when switched off) |
| `Enforced` | whether `Plan` reflects enforcement |
| `Source` | `fastpath` \| `cache` \| `api` \| `error` \| `noop` \| `bypass` \| `off` |
| `Plan` | `{Kind: pass\|respond, Headers, Status, Body, Delay}` |
| `Flagged` | set when `OnError: "allow-flagged"` kicked in |
| `Charged` | pay-per-crawl (beta): `nil` unless a charge decision, `true` for a charged allow |
| `Score`, `Family`, `Verified`, `TTL`, `Reason` | as returned by the API |

A runnable server lives in [`examples/basic`](./examples/basic/main.go):

```sh
FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 \
  go run ./examples/basic -addr :8080 -trusted-proxies loopback
curl -A 'GPTBot/1.1' -H 'X-Forwarded-For: 203.0.113.9' localhost:8080/blog/hello
```

## Configuration

| field | default | description |
| --- | --- | --- |
| `Key` | — | Fencepost secret key. If it is missing, the SDK warns once and does nothing. |
| `APIURL` | `$FENCEPOST_API_URL` or `https://api.fencepost.dev` | API base URL. |
| `Site` | — | Site identifier sent with decide and event calls. |
| `Mode` | `"monitor"` | `"monitor"` (record only, never interrupt) or `"enforce"` (act on verdicts) is the default for decisions that carry no mode of their own (fast-path, fail-open): whenever the decision API returns a mode, the route rule's mode set in the dashboard, the SDK follows it. `"off"` is the kill switch: the SDK does nothing, with no API calls, no events and no headers. Any other value means `"monitor"`. |
| `Routes` | all | Route patterns. Requests that match none pass with **no** processing. Matched case-insensitively against the normalised path (`/%62log/x`, `//blog//x` and `/a/../blog/x` are `/blog/x`). |
| `OnError` | `"allow"` | What to do when decide times out or fails: `"allow"`, or `"allow-flagged"`, which adds `X-Fencepost-Flagged: 1`. |
| `TarpitDelay` | `2s` | Tarpit delay, capped at 5 s. |
| `TrustedProxies` | `nil` | Proxies whose `X-Forwarded-For` entries are believed: CIDRs, addresses, `"loopback"`, `"private"`, or a platform (`"cloudflare"`, `"vercel"`, `"fly"`, `"netlify"`). See [Client IP and proxies](#client-ip-and-proxies). |
| `TrustProxy` | `false` | Legacy shorthand for `TrustedProxies: []string{"loopback", "private"}` (walked from the right; it no longer takes the leftmost entry); ignored when `TrustedProxies` is set. |
| `MaxCacheEntries` | `10000` | Upper bound on the verdict LRU (keyed by `ip`, `ua`, method and normalised path). |
| `ReadyTimeout` | `500ms` | How long the first requests after `New` wait for the boot license. |
| `FlushInterval` | `5s` | Event batch flush interval. |
| `LicenseRefresh` | `6h` | License refresh interval. |
| `LicenseRetry` | `5s` | First retry delay while no license was obtained yet; doubles per try, at most 5 min apart, ±20 %. |
| `DisableKeepAlive` | `false` | Switch off the idle keep-alive (README "Keep-alive (idle sites)"). |
| `KeepAliveInterval` | `5m` | Interval of the idle keep-alive. |
| `HTTPClient` | pooled client | Client for API calls. Each call carries its own deadline. |
| `Logf` | `log.Printf` | Where warnings go. |

### Mode precedence and the kill switch

The dashboard's per-route mode is the source of truth: a decision from the
API carries the matched route rule's mode (or the site default), and the SDK
follows it, so you flip a route from monitor to enforce in the dashboard
with no redeploy. `Mode` is only the default for decisions that carry none:
fast-path verdicts and fail-open decisions. This is the same rule as the
Node and Python SDKs.

`Mode: "off"` takes Fencepost out of the path entirely: `Middleware`
returns `next` itself, no license goroutine starts, and there are no decide
calls, no events and no headers. It is the emergency switch: wire it to an
env var (`Mode: os.Getenv("FENCEPOST_MODE")`, where unset means
`"monitor"`), then set `FENCEPOST_MODE=off` and restart.

### Client IP and proxies

The fast path checks a crawler's IP against its operator's published ranges,
so the client IP must be one a client cannot pick. `X-Forwarded-For` is
client-controlled: every proxy appends the address it saw, so only the
entries your own proxies added are trustworthy, and those are on the right.

`TrustedProxies` lists those proxies. Entries:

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
2. A peer (`r.RemoteAddr`) outside the trusted ranges is the client; its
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

```go
TrustedProxies: []string{"loopback"}           // nginx on the same host
TrustedProxies: []string{"private"}            // a load balancer in your VPC
TrustedProxies: []string{"cloudflare"}         // origin only reachable via Cloudflare
TrustedProxies: []string{"fly", "private"}
TrustedProxies: []string{}                     // trust nothing: always r.RemoteAddr
```

**Unset (`nil`, the default): the socket peer only.** No header is read.
**Changed:** the legacy `TrustProxy: true` is now shorthand for
`TrustedProxies: []string{"loopback", "private"}`, walked from the right; it
used to take the leftmost `X-Forwarded-For` entry, which any client can set.
`TrustProxy` is ignored once `TrustedProxies` is set. The SDK logs one warning through `Logf` when a
request carries `X-Forwarded-For` and `TrustedProxies` is nil.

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

1. **extract**: builds a compact feature set from the request. It holds the
   ip (see [Client IP and proxies](#client-ip-and-proxies)), the ua, and selected
   headers as ordered `[name, value]` pairs: `accept`, `accept-language`,
   `accept-encoding`, `referer`, `sec-fetch-*`, and the Web Bot Auth headers
   `signature`, `signature-input`, `signature-agent`, and the pay-per-crawl
   `crawler-max-price` / `crawler-exact-price`. It also holds the
   escaped path, the method, and the Fencepost token from the
   `X-Fencepost-Token` header or the `_fencepost` cookie.
2. **fast-path**: matches the UA and IP against the cached operator tables,
   with CIDR matching (IPv4 and IPv6) done locally by `net/netip`. A
   confident match is decided locally from the policy snapshot that ships
   with the license, with no network call. Confident means a UA token **and**
   an IP inside the family's published ranges, or a raw-tool UA such as
   `curl`, `python-requests` or `Go-http-client`. Everything else goes to the
   API: impersonators (token match, IP outside the ranges), families with no
   policy entry, and **any UA that names a search engine**. Some operators
   are both an AI family and a search engine (Bingbot, Applebot), and the API
   resolves that tie in the search engine's favour.
3. **decide**: `POST /v1/decide` with `Authorization: Bearer <license-jwt>`
   and the body `{site, rid, ip, method, path, ua, hdr, ja4, tok, authority}`.
   The call has a **hard 25 ms deadline** (`context.WithTimeout`). Verdicts
   are cached per `ip`, `ua`, method and normalised path (never across routes) for `ttl` seconds in a bounded LRU. A `ttl` of 0,
   challenged verdicts and pay-per-crawl decisions are never cached. On a timeout or an error, `OnError` applies.
4. **enforce**: `allow` passes. `limit` returns 429 with `Retry-After`
   (the ttl, or 60). `cache` passes and adds `X-Fencepost-Cache-Hint`;
   serving snapshots is the platform's job in v1. `tarpit` waits (at most
   5 s) and then passes. `block` returns 403, or the server or policy status,
   with a short plain-text body that includes the request id. Every enforced
   response carries `X-Fencepost-Request-Id`. When the effective mode is
   `monitor` the SDK **never** enforces.
5. **report**: events are sent asynchronously to `POST /v1/events` as
   `{"events":[...]}`. They are batched and flushed every 5 s or at 50
   events. One allow in ten is sampled; every non-allow, every flagged
   allow and every charged allow is sent. The queue is bounded: when it is full, events are dropped
   rather than blocking a request.
6. **refresh-license**: `GET /v1/license` with the secret key runs at start
   and then every 6 h. It returns `{jwt, tables}` (plus a policy snapshot).
   When `tables` is a version string, the document is fetched from
   `GET /v1/tables/{version}` (gzip). A **402** makes the SDK a no-op: it
   fails open and warns at most once per hour. If the API is unreachable,
   the cached jwt and tables keep working until the jwt expires (its `exp`,
   or 24 h), and then the SDK becomes a no-op. One fetch (tables included)
   gets 10 s. While no license has been obtained at all (the API was down at
   start), the fetch is retried after 5 s, doubling, at most 5 min apart,
   each wait ±20 %, instead of waiting for the 6 h refresh.

### Keep-alive (idle sites)

The dashboard marks a site **stale** when decide has heard nothing from its
SDK for over 10 minutes. A site without traffic makes no decide calls, so a
goroutine sends `POST /v1/heartbeat` (license jwt, no body) about every
5 minutes (±10 %), only when no decide call or event batch went out in that
time. It has a 5 s deadline, never touches the request path, fails silently,
stops on `Close` and never keeps the program alive. It is off with
`DisableKeepAlive`, and on its own in AWS Lambda and Cloud Functions
(`AWS_LAMBDA_FUNCTION_NAME` / `FUNCTION_TARGET`): the process is frozen
between invocations there, so an idle site shows stale; that is expected.

## Fail-open guarantees

- `Decide`, `Apply` and the SDK part of `Middleware` run under `recover()`.
  Any internal panic or error turns into an allow and the request goes on.
  Panics raised by **your** handler are not swallowed.
- Background goroutines (license refresh, event flushing) recover too, so
  they can never crash the process.
- Event reporting is fire-and-forget. A slow or dead events endpoint never
  slows a request.
- License problems (402, expiry, unreachable API) degrade to a pass-through
  no-op with an hourly warning. Your site stays up, unfiltered.
- Requests outside `Routes` pass with zero processing.
- `Close()` is idempotent. A closed client passes everything.

## Events and privacy

Behaviour 5 posts rows as `{"events":[...]}`. Each row holds exactly these
fields:

| field | content |
| --- | --- |
| `rid` | request id (also sent as `X-Fencepost-Request-Id`) |
| `ts` | epoch milliseconds |
| `site` | `Config.Site`, when set |
| `ip`, `ua` | client IP and User-Agent, as extracted (behaviour 1) |
| `path`, `method` | request path and method |
| `verdict`, `source`, `mode`, `family`, `verified`, `score`, `flagged` | from the decision |
| `charged` | pay-per-crawl (beta) decisions only: `true` for a charged allow, `false` otherwise |
| `referer_host` | host of a cross-site `Referer`, or `""` |
| `sample_rate` | requests this row stands for: `10` for a sampled allow, `1` otherwise |

- **Referer: host only, cross-site only.** `referer_host` is the hostname of
  the `Referer` (lowercased, port and leading `www.` dropped) and only when it
  differs from the request host (`X-Forwarded-Host`, else `Host`). The path,
  query, scheme and userinfo are never kept.
- **Sampling.** One plain allow in ten is kept, with `sample_rate: 10`.
  Every non-allow, every flagged allow and every charged allow is kept, with
  `sample_rate: 1`.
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
| `allow` + `charged: true` | pass and add the allowlisted `headers` (`crawler-charged`) to the response (`Plan.Headers`, set by `Apply`) | pass, nothing added |

The `headers` map comes from the network, so only safe entries are applied:
names matching `DecideHeaderNamePattern`, `^crawler-[a-z0-9-]{1,48}$`
(case-insensitive; the only names the decision API documents), values of at
most 256 printable ASCII characters (no CR, LF or NUL), at most 8 entries.
Anything else, such as `Set-Cookie`, `Location` or `Content-Type`, is
dropped. Decide's `body` is used when it is at most 2048 bytes without NUL,
with the request id appended; otherwise the 402 carries the default
`Access denied.` text. A charge decision is never cached.

## Client challenge

When the site policy enables it, the decision API can answer
`challenge_required` for traffic it is unsure about. The SDK then serves a
small self-contained proof-of-work page. It is the same page as in the Node
and Python SDKs, with no external assets. The browser hashes until it finds
a suffix whose SHA-256 begins with N zero bits, stores the solved token in
the `_fencepost` cookie and reloads once. On the next request the cookie
goes back to the API as `tok`, where a valid proof lowers the automation
score.

- Only HTML navigations are challenged (`Accept` includes `text/html`).
  API calls and assets (`.js`, `.css`, images, fonts, `.json`, …) never are.
- A challenge happens at most once per navigation. The reload carries the
  `__fp_c` query marker, and a request with the marker is never challenged
  again, so a client that cannot solve it is never stuck in a loop.
- Monitor mode never serves the challenge.
- A challenged verdict is never cached, so each navigation gets its own token.
- Any failure building the page passes the request through.

It raises the cost of scraping. It is not a CAPTCHA and does not claim to
stop a determined adversary.

The page's return address is always a path on your own site (a target such as
`//evil.com` or `/\evil.com` returns to `/`), and its inline configuration is
escaped for the script element (`<`, `>`, `&`, U+2028, U+2029), so no request
path can inject markup or redirect elsewhere.

## Web Bot Auth

Signed crawlers (RFC 9421 HTTP Message Signatures, the IETF webbotauth
drafts) are verified by the decision API, not by the SDK. The SDK forwards
what verification needs:

- `signature`, `signature-input` and `signature-agent` go in `hdr`
  verbatim. Repeated lines are joined with `, `.
- **Only when the request is signed** (it carries `Signature-Input`), it
  also sends `authority` (the `Host` the server saw) and appends `?query`
  to `path`. Unsigned traffic keeps sending the bare path, because query
  strings can carry personal data.

## Development

```sh
go vet ./...
go test -race ./...
go build ./...
```
