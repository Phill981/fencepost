# fencepost (Ruby)

Fencepost SDK for Ruby (3.0+): Rack middleware for Rails, Sinatra, Hanami,
Roda and anything else built on Rack. Fencepost is a hosted AI-scraper
filtering service. This SDK is an open-source shell: it extracts request
features, asks the Fencepost decision API, and enforces the verdict
(`allow | limit | cache | tarpit | block`). All the intelligence (tables,
weights, policy) comes from the server and is unlocked by a license JWT.

- **Zero dependencies.** Standard library only (`net/http`, `ipaddr`,
  `json`). The gem does not even depend on `rack`.
- **Fails open, always.** The SDK never raises on your request path, and
  reporting never blocks a request.


> **Behaviour change (unreleased).** Without `trusted_proxies` the client IP is
> now the socket peer only; no `X-Forwarded-For` or platform header is read.
> Behind a proxy, load balancer or CDN, set `trusted_proxies` (see
> [Client IP and proxies](#client-ip-and-proxies)), or every visitor gets your
> proxy's address. Verdicts are also cached per route now, and paths are
> normalised. Details: [CHANGELOG](CHANGELOG.md).

## Install

```ruby
# Gemfile
gem "fencepost"
```

## Usage

### Rails

```ruby
# config/application.rb
config.middleware.use Fencepost::Middleware,
  key: ENV["FENCEPOST_KEY"],
  mode: ENV.fetch("FENCEPOST_MODE", "monitor"),
  routes: ["/blog/:path*", "/docs/*"]
```

Behind a load balancer or CDN that sets `X-Forwarded-For`, add
`trusted_proxies:` (see [Client IP and proxies](#client-ip-and-proxies)). Rails'
own `ActionDispatch::RemoteIp` does not change `REMOTE_ADDR`, so the SDK
does not see its result.

### Sinatra

```ruby
require "sinatra"
require "fencepost"

use Fencepost::Middleware, key: ENV["FENCEPOST_KEY"], routes: ["/blog/:path*"]

get("/blog/:slug") { "post #{params[:slug]}" }
```

### Hanami

```ruby
# config/app.rb
config.middleware.use Fencepost::Middleware, key: ENV["FENCEPOST_KEY"]
```

### Plain Rack

```ruby
# config.ru
require "fencepost"
use Fencepost::Middleware, key: ENV["FENCEPOST_KEY"], mode: "monitor"
run MyApp
```

A runnable app lives in [`examples/config.ru`](./examples/config.ru):

```sh
FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 FENCEPOST_TRUSTED_PROXIES=loopback \
  rackup -I lib examples/config.ru -p 9292
curl -A 'GPTBot/1.1' -H 'X-Forwarded-For: 203.0.113.10' localhost:9292/blog/x
```

### One client, several stacks

`Fencepost::Middleware.new(app, client: fp)` shares one
`Fencepost::Client` (one license, one verdict cache, one event queue). Any
other keyword is a client option.

### Decision only

If your framework wants the decision but not the enforcement:

```ruby
fp = Fencepost::Client.new(key: ENV["FENCEPOST_KEY"])

d = fp.decide(env)                  # never raises; waits at most 25 ms for the API
if (response = fp.apply(env, d))    # a Rack triple for 403/429/402/challenge,
  return response                   # or nil after waiting out a tarpit
end
status, headers, body = app.call(env)
d.plan.headers.each { |k, v| headers[k.downcase] = v }
```

`decide` reports a tarpit as `d.plan.delay` (seconds) and does not sleep.
`apply` does the waiting, and the middleware is `decide` followed by
`apply`. The middleware also stores the decision in
`env["fencepost.decision"]` for your app.

| `Decision` field | meaning |
| --- | --- |
| `verdict` | `allow` \| `limit` \| `cache` \| `tarpit` \| `block` |
| `request_id` | ulid-like id, sent to the API as `rid` and echoed in `X-Fencepost-Request-Id` |
| `mode` | effective mode: the decision API's, else the configured one (`monitor` never enforces; `off` when switched off) |
| `enforced` | whether `plan` reflects enforcement |
| `source` | `fastpath` \| `cache` \| `api` \| `error` \| `noop` \| `bypass` \| `off` |
| `plan` | `Plan(kind: "pass"\|"respond", headers, status, body, delay)` |
| `flagged` | set when `on_error: "allow-flagged"` kicked in |
| `charged` | pay-per-crawl (beta): `nil` unless a charge decision, `true` for a charged allow |
| `score`, `family`, `verified`, `ttl`, `reason` | as returned by the API |

Response header names are written in lower case (Rack 3 requires it; Rack 2
accepts it; HTTP header names are case-insensitive).

## Configuration

| option | default | description |
| --- | --- | --- |
| `key` | — | Fencepost secret key. If it is missing, the SDK warns once and does nothing. |
| `api_url` | `$FENCEPOST_API_URL` or `https://api.fencepost.dev` | API base URL. |
| `site` | — | Site identifier sent with decide and event calls. |
| `mode` | `"monitor"` | `"monitor"` (record only, never interrupt) or `"enforce"` (act on verdicts) is the default for decisions that carry no mode of their own (fast-path, fail-open): whenever the decision API returns a mode, the route rule's mode set in the dashboard, the SDK follows it. `"off"` is the kill switch: the SDK does nothing, with no API calls, no events and no headers. Any other value means `"monitor"`. |
| `routes` | all | Route patterns. Requests that match none pass with **no** processing. Matched case-insensitively against the normalised path (`/%62log/x`, `//blog//x` and `/a/../blog/x` are `/blog/x`). |
| `on_error` | `"allow"` | What to do when decide times out or fails: `"allow"`, or `"allow-flagged"`, which adds `X-Fencepost-Flagged: 1`. |
| `tarpit_delay` | `2` | Tarpit delay in seconds, capped at 5. |
| `trusted_proxies` | `nil` | Proxies whose `X-Forwarded-For` entries are believed: CIDRs, addresses, `"loopback"`, `"private"`, or a platform (`"cloudflare"`, `"vercel"`, `"fly"`, `"netlify"`). See [Client IP and proxies](#client-ip-and-proxies). |
| `trust_proxy` | `false` | Legacy shorthand for `trusted_proxies: %w[loopback private]` (walked from the right; it no longer takes the leftmost entry); ignored when `trusted_proxies` is set. |
| `max_cache_entries` | `10000` | Upper bound on the verdict LRU (keyed by `ip`, `ua`, method and normalised path). |
| `ready_timeout` | `0.5` | Seconds the first requests wait for the boot license. |
| `flush_interval` | `5` | Event batch flush interval in seconds. |
| `license_refresh` | `21600` | License refresh interval in seconds (6 h). |
| `license_retry` | `5` | First retry delay (seconds) while no license was obtained yet; doubles per try, at most 5 min apart, ±20 %. |
| `keep_alive` | `nil` | Idle keep-alive (README "Keep-alive (idle sites)"): `nil` = on, except in a serverless function; `true` forces it on, `false` switches it off. |
| `keep_alive_interval` | `300` | Seconds between keep-alives. |
| `logger` | `Kernel#warn` | A `Logger` (gets `#warn`) or any callable taking one string. |

### Mode precedence and the kill switch

The dashboard's per-route mode is the source of truth: a decision from the
API carries the matched route rule's mode (or the site default), and the SDK
follows it, so you flip a route from monitor to enforce in the dashboard
with no redeploy. `mode` is only the default for decisions that carry none:
fast-path verdicts and fail-open decisions. This is the same rule as the
Node, Python and Go SDKs.

`mode: "off"` takes Fencepost out of the path entirely: the middleware calls
your app directly, no license thread starts, and there are no decide calls,
no events and no headers. It is the emergency switch: wire it to an env var
(`mode: ENV.fetch("FENCEPOST_MODE", "monitor")`), then set
`FENCEPOST_MODE=off` and restart.

### Client IP and proxies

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
2. A peer (`REMOTE_ADDR`) outside the trusted ranges is the client; its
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

```ruby
trusted_proxies: ["loopback"]          # puma behind nginx on the same host
trusted_proxies: ["private"]           # a load balancer in your VPC
trusted_proxies: ["cloudflare"]        # origin only reachable via Cloudflare
trusted_proxies: %w[fly private]
trusted_proxies: []                    # trust nothing: always REMOTE_ADDR
```

**Unset (`nil`, the default): the socket peer only.** No header is read.
**Changed:** the legacy `trust_proxy: true` is now shorthand for
`trusted_proxies: %w[loopback private]`, walked from the right; it used to
take the leftmost `X-Forwarded-For` entry, which any client can set.
`trust_proxy` is ignored once `trusted_proxies` is set. The SDK logs one warning when a request
carries `X-Forwarded-For` and `trusted_proxies` is nil.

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

### Threads and forking servers

`Fencepost::Client` is thread-safe (Puma, Falcon threads, Sidekiq). Its
background threads (license refresh, event flushing, keep-alive) start lazily on the
first request **in each process**: the client remembers the pid, so a
preloading server (Puma cluster with `preload_app!`, Unicorn, Passenger)
needs no `on_worker_boot` hook. Call `fp.start` yourself to fetch the
license at boot instead. Events still queued are flushed `at_exit` (waiting
at most 2 s); `fp.close` does the same explicitly.

## The six behaviours

1. **extract**: builds a compact feature set from the Rack env. It holds the
   ip (see [Client IP and proxies](#client-ip-and-proxies)), the ua, and
   selected headers as ordered `[name, value]` pairs: `accept`,
   `accept-language`, `accept-encoding`, `referer`, `sec-fetch-*`, the Web
   Bot Auth headers `signature`, `signature-input`, `signature-agent`, and
   the pay-per-crawl `crawler-max-price` / `crawler-exact-price`. It also
   holds the path as sent (`SCRIPT_NAME + PATH_INFO`), the method, and the
   Fencepost token from the `X-Fencepost-Token` header or the `_fencepost`
   cookie.
2. **fast-path**: matches the UA and IP against the cached operator tables,
   with CIDR matching (IPv4 and IPv6, IPv4-mapped addresses unmapped) done
   locally by `IPAddr`. A confident match is decided locally from the policy
   snapshot that ships with the license, with no network call. Confident
   means a UA token **and** an IP inside the family's published ranges, or a
   raw-tool UA such as `curl`, `python-requests` or `Go-http-client` (never
   marked verified). Everything else goes to the API: impersonators (token
   match, IP outside the ranges), families with no policy entry, and **any
   UA that names a search engine**. Some operators are both an AI family and
   a search engine (Bingbot, Applebot), and the API resolves that tie in the
   search engine's favour.
3. **decide**: `POST /v1/decide` with `Authorization: Bearer <license-jwt>`
   and the body `{site, rid, ip, method, path, ua, authority, hdr, ja4, tok}`.
   The call has a **hard 25 ms deadline** (`Timeout.timeout` plus socket
   timeouts, over a kept-alive connection pool). Verdicts are cached per
   `ip`, `ua`, method and normalised path (never across routes) for `ttl` seconds in a bounded LRU. A `ttl` of 0, challenged
   verdicts and pay-per-crawl decisions are never cached. On a timeout or an
   error, `on_error` applies.
4. **enforce**: `allow` passes. `limit` returns 429 with `Retry-After`
   (the ttl, or 60). `cache` passes and adds `X-Fencepost-Cache-Hint`;
   serving snapshots is the platform's job in v1. `tarpit` sleeps (at most
   5 s) and then passes. `block` returns 403, or the server or policy status
   (402 included), with a short plain-text body that includes the request
   id. Every response the SDK touches carries `X-Fencepost-Request-Id`. When
   the effective mode is `monitor` the SDK **never** enforces.
5. **report**: events are sent from a background thread to
   `POST /v1/events` as `{"events":[...]}`. They are batched and flushed
   every 5 s or at 50 events. One allow in ten is sampled; every non-allow,
   every flagged allow and every charged allow is sent. The queue is bounded
   (1000): when it is full, events are dropped rather than blocking a
   request.
6. **refresh-license**: `GET /v1/license` with the secret key runs on first
   use and then every 6 h, in a background thread; the license lives in
   memory. It returns `{jwt, tables}` (plus a policy snapshot). When
   `tables` is a version string, the document is fetched from
   `GET /v1/tables/{version}` (gzip). A **402** makes the SDK a no-op: it
   fails open and warns at most once per hour. If the API is unreachable,
   the cached jwt and tables keep working until the jwt expires (its `exp`,
   or 24 h), and then the SDK becomes a no-op. One fetch gets 10 s. While no
   license has been obtained at all (the API was down at start), the fetch
   is retried after 5 s, doubling, at most 5 min apart, each wait ±20 %,
   instead of waiting for the 6 h refresh.

### Keep-alive (idle sites)

The dashboard marks a site **stale** when decide has heard nothing from its
SDK for over 10 minutes. A site without traffic makes no decide calls, so a
background thread sends `POST /v1/heartbeat` (license jwt, no body) about
every 5 minutes (±10 %), only when no decide call or event batch went out in
that time. It has a 5 s budget, never touches the request path, fails
silently, stops with `fp.close` and never holds the process at exit. Like the
other threads it starts on the first request in each process; call
`fp.start` at boot (e.g. Puma `on_worker_boot`) so a worker that has not
served a request yet reports too. `keep_alive: false` switches it off; it is
off on its own in a serverless function (`AWS_LAMBDA_FUNCTION_NAME` /
`FUNCTION_TARGET`, frozen between invocations: an idle site shows stale
there, which is expected). `fp.keep_alive_reason` says why it is off.

## Fail-open guarantees

- `decide`, `apply` and the SDK part of the middleware rescue everything
  except process control (`SignalException`, `SystemExit`, `NoMemoryError`
  and an *outer* `Timeout.timeout` firing). Any internal error turns into an
  allow and the request goes on. Exceptions raised by **your** app are not
  swallowed.
- Background threads rescue too, so they can never crash the process.
- Event reporting is fire-and-forget. A slow or dead events endpoint never
  slows a request.
- License problems (402, expiry, unreachable API) degrade to a pass-through
  no-op with an hourly warning. Your site stays up, unfiltered.
- Requests outside `routes` pass with zero processing.
- `close` is idempotent. A closed client passes everything.

## Events and privacy

Each row posted to `/v1/events` holds exactly these fields, the same as the
Go SDK sends:

| field | content |
| --- | --- |
| `rid` | request id (also sent as `X-Fencepost-Request-Id`) |
| `ts` | epoch milliseconds |
| `site` | the `site` option, when set |
| `ip`, `ua` | client IP and User-Agent, as extracted (behaviour 1) |
| `path`, `method` | request path (no query) and method |
| `verdict`, `source`, `mode`, `family`, `verified`, `score`, `flagged` | from the decision |
| `charged` | pay-per-crawl (beta) decisions only: `true` for a charged allow, `false` otherwise |
| `referer_host` | host of a cross-site `Referer`, or `""` |
| `sample_rate` | requests this row stands for: `10` for a sampled allow, `1` otherwise |

- **Referer: host only, cross-site only.** `referer_host` is the hostname of
  the `Referer` (lowercased, port and leading `www.` dropped) and only when it
  differs from the request host (`X-Forwarded-Host`, else `Host`). The path,
  query, scheme and userinfo are never kept.
- **What the decision API keeps.** `/v1/events` reduces `ip` to its /24 or
  /48 prefix and `ua` to a 64-bit hash before anything reaches analytics; see
  [`services/decide`](../../services/decide/README.md#event-ingestion-post-v1events).

## Pay-per-crawl (beta)

When a site's policy charges verified AI crawlers, the decision API answers
with HTTP 402 and a price, and lets a crawler through once it declares it
will pay (`crawler-max-price` or `crawler-exact-price`, forwarded in `hdr`).
Nothing is settled: "charged" means "would be billed".

| decision | enforce | monitor |
| --- | --- | --- |
| `block` + `status: 402` | respond 402 with the allowlisted `headers` (`crawler-price`, `crawler-error`) and decide's `body`, plus `X-Fencepost-Request-Id` | pass, nothing added |
| `allow` + `charged: true` | pass and add the allowlisted `headers` (`crawler-charged`) to the response | pass, nothing added |

The `headers` map comes from the network, so only safe entries are applied:
names matching `Fencepost::PayCrawl::DECIDE_HEADER_NAME_PATTERN`,
`^crawler-[a-z0-9-]{1,48}$` (case-insensitive), values of at most 256
printable ASCII characters (no CR, LF or NUL), at most 8 entries. Anything
else, such as `Set-Cookie`, `Location` or `Content-Type`, is dropped.
Decide's `body` is used when it is at most 2048 bytes without NUL, with the
request id appended; otherwise the 402 carries the default `Access denied.`
text. A charge decision is never cached.

## Client challenge

When the site policy enables it, the decision API can answer
`challenge_required` for traffic it is unsure about. The SDK then serves a
small self-contained proof-of-work page, byte-for-byte the page of the Go
SDK (the test suite compares against it). The browser stores the solved
token in the `_fencepost` cookie and reloads once; the cookie goes back to
the API as `tok`.

- Only HTML navigations are challenged (`Accept` includes `text/html`).
  API calls and assets (`.js`, `.css`, images, fonts, `.json`, …) never are.
- At most once per navigation: the reload carries the `__fp_c` query marker
  and a request with the marker is never challenged again. The return
  address keeps the original query.
- Monitor mode never serves the challenge, and a challenged verdict is never
  cached.

The page's return address is always a path on your own site (a target such as
`//evil.com` or `/\evil.com` returns to `/`), and its inline configuration is
escaped for the script element (`<`, `>`, `&`, U+2028, U+2029), so no request
path can inject markup or redirect elsewhere.

## Web Bot Auth

Signed crawlers (RFC 9421) are verified by the decision API. The SDK
forwards `signature`, `signature-input` and `signature-agent` verbatim in
`hdr`, and **only when the request is signed** (it carries
`Signature-Input`) it also sends `authority` (the `Host`) and appends
`?query` to `path`. Unsigned traffic keeps sending the bare path, because
query strings can carry personal data.

## Development

```sh
bundle install
bundle exec rake test      # Minitest against a stub HTTP server, stdlib only
ruby -wc lib/fencepost/*.rb
../../scripts/audit-ruby.sh   # bundler-audit on freshly resolved dependencies (CI job audit-ruby)
```
