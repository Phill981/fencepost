# fencepost/fencepost (PHP)

Fencepost SDK for PHP (8.1+): a PSR-15 middleware for Slim, Mezzio and any
PSR-15 pipeline, recipes for Laravel and Symfony, and a plain-PHP guard for
scripts with no framework. Fencepost is a hosted AI-scraper filtering
service. This SDK is an open-source shell: it extracts request features,
asks the Fencepost decision API, and enforces the verdict
(`allow | limit | cache | tarpit | block`). All the intelligence (tables,
weights, policy) comes from the server and is unlocked by a license JWT.

- **No third-party runtime code.** The only requirements are the PSR
  interface packages PSR-15 needs (`psr/http-message`,
  `psr/http-server-middleware`, `psr/http-factory`). HTTP goes through
  `ext-curl`, or PHP streams when curl is missing.
- **Fails open, always.** The SDK never throws on your request path, and
  reporting never delays a response.


> **Behaviour change (unreleased).** Without `trustedProxies` the client IP is
> now the socket peer only; no `X-Forwarded-For` or platform header is read.
> Behind a proxy, load balancer or CDN, set `trustedProxies` (see
> [Client IP and proxies](#client-ip-and-proxies)), or every visitor gets your
> proxy's address. Verdicts are also cached per route now, and paths are
> normalised. Details: [CHANGELOG](CHANGELOG.md).

## Install

```sh
composer require fencepost/fencepost
```

## Usage

### Slim (PSR-15)

```php
use Fencepost\Client;
use Fencepost\Middleware;
use Slim\Factory\AppFactory;

$app = AppFactory::create();
$fp = new Client([
    'key' => getenv('FENCEPOST_KEY'),
    'mode' => getenv('FENCEPOST_MODE') ?: 'monitor',
    'routes' => ['/blog/:path*', '/docs/*'],
]);
$app->add(new Middleware($fp, $app->getResponseFactory()));
```

`Middleware` takes the client, any PSR-17 `ResponseFactoryInterface` and,
optionally, a `StreamFactoryInterface`. The decision reaches your handler as
the `fencepost.decision` request attribute. Mezzio and Laminas pipelines
take it the same way (`$app->pipe(...)`).

### Laravel

Laravel middleware is not PSR-15, so wrap the client in a small middleware
class of your own. `decideServer()` reads the same `$_SERVER`-shaped array
Laravel and Symfony keep in `$request->server`:

```php
// app/Http/Middleware/Fencepost.php
namespace App\Http\Middleware;

use Closure;
use Fencepost\Client;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Response;

class Fencepost
{
    public function __construct(private Client $fp) {}

    public function handle(Request $request, Closure $next): Response
    {
        $d = $this->fp->decideServer($request->server->all(), $request->cookies->all());
        if ($d->isRespond()) {
            return response($d->plan->body, $d->plan->status, $d->plan->headers);
        }
        if ($d->plan->delay > 0) {
            usleep((int) (min($d->plan->delay, 5) * 1e6)); // tarpit
        }
        $response = $next($request);
        foreach ($d->plan->headers as $k => $v) {
            $response->headers->set($k, $v);
        }
        return $response;
    }
}

// AppServiceProvider::register()
$this->app->singleton(\Fencepost\Client::class, fn () => new \Fencepost\Client([
    'key' => env('FENCEPOST_KEY'),
    'mode' => env('FENCEPOST_MODE', 'monitor'),
    'routes' => ['/blog/:path*'],
    'trustedProxies' => ['private'], // behind a load balancer you control
]));

// bootstrap/app.php (Laravel 11+)
->withMiddleware(fn ($m) => $m->prepend(\App\Http\Middleware\Fencepost::class))
```

### Symfony

The same pattern as an event subscriber on `kernel.request` (priority high
enough to run before the router) plus `kernel.response` for the pass
headers:

```php
public function onKernelRequest(RequestEvent $event): void
{
    $r = $event->getRequest();
    $d = $this->fp->decideServer($r->server->all(), $r->cookies->all());
    $r->attributes->set('fencepost.decision', $d);
    if ($d->isRespond()) {
        $event->setResponse(new Response($d->plan->body, $d->plan->status, $d->plan->headers));
    } elseif ($d->plan->delay > 0) {
        usleep((int) (min($d->plan->delay, 5) * 1e6));
    }
}

public function onKernelResponse(ResponseEvent $event): void
{
    $d = $event->getRequest()->attributes->get('fencepost.decision');
    foreach ($d?->plan->headers ?? [] as $k => $v) {
        $event->getResponse()->headers->set($k, $v);
    }
}
```

With `symfony/psr-http-message-bridge` you can use `Fencepost\Middleware`
directly instead.

### Plain PHP

```php
require 'vendor/autoload.php';

$fp = new Fencepost\Client(['key' => getenv('FENCEPOST_KEY')]);
if (Fencepost\Guard::protect($fp)) {
    exit; // Fencepost already sent the response (403/429/402/challenge)
}
// ... your page
```

Call it before any output. `Guard::protect()` decides from `$_SERVER` and
`$_COOKIE`, sends an enforced response itself and returns `true`, or waits
out a tarpit, adds the pass headers with `header()` and returns `false`.

Runnable examples for `php -S` live in [`examples/`](./examples):

```sh
FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 FENCEPOST_TRUSTED_PROXIES=loopback \
  php -S 127.0.0.1:8081 examples/plain.php
curl -A 'GPTBot/1.1' -H 'X-Forwarded-For: 203.0.113.10' localhost:8081/blog/x
```

### Decision only

```php
$d = $fp->decide($psrRequest);   // or $fp->decideServer($_SERVER, $_COOKIE)
```

`decide()` never throws and waits at most 25 ms for the API. It reports a
tarpit as `$d->plan->delay` (seconds) and does not sleep.

| `Decision` property | meaning |
| --- | --- |
| `verdict` | `allow` \| `limit` \| `cache` \| `tarpit` \| `block` |
| `requestId` | ulid-like id, sent to the API as `rid` and echoed in `X-Fencepost-Request-Id` |
| `mode` | effective mode: the decision API's, else the configured one (`monitor` never enforces; `off` when switched off) |
| `enforced` | whether `plan` reflects enforcement |
| `source` | `fastpath` \| `cache` \| `api` \| `error` \| `noop` \| `bypass` \| `off` |
| `plan` | `Plan {kind: pass\|respond, headers, status, body, delay}` |
| `flagged` | set when `onError: "allow-flagged"` kicked in |
| `charged` | pay-per-crawl (beta): `null` unless a charge decision, `true` for a charged allow |
| `score`, `family`, `verified`, `ttl`, `reason` | as returned by the API |

## Configuration

| key | default | description |
| --- | --- | --- |
| `key` | — | Fencepost secret key. If it is missing, the SDK warns once and does nothing. |
| `apiUrl` | `$FENCEPOST_API_URL` or `https://api.fencepost.dev` | API base URL. |
| `site` | — | Site identifier sent with decide and event calls. |
| `mode` | `"monitor"` | `"monitor"` (record only, never interrupt) or `"enforce"` (act on verdicts) is the default for decisions that carry no mode of their own (fast-path, fail-open): whenever the decision API returns a mode, the route rule's mode set in the dashboard, the SDK follows it. `"off"` is the kill switch: the SDK does nothing, with no API calls, no events and no headers. Any other value means `"monitor"`. |
| `routes` | all | Route patterns. Requests that match none pass with **no** processing. Matched case-insensitively against the normalised path (`/%62log/x`, `//blog//x` and `/a/../blog/x` are `/blog/x`). |
| `onError` | `"allow"` | What to do when decide times out or fails: `"allow"`, or `"allow-flagged"`, which adds `X-Fencepost-Flagged: 1`. |
| `tarpitMs` | `2000` | Tarpit delay, capped at 5000. |
| `trustedProxies` | unset | Proxies whose `X-Forwarded-For` entries are believed: CIDRs, addresses, `'loopback'`, `'private'`, or a platform (`'cloudflare'`, `'vercel'`, `'fly'`, `'netlify'`). See [Client IP and proxies](#client-ip-and-proxies). |
| `trustProxy` | `false` | Legacy shorthand for `'trustedProxies' => ['loopback', 'private']` (walked from the right; it no longer takes the leftmost entry); ignored when `trustedProxies` is set. |
| `maxCacheEntries` | `10000` | Upper bound on the in-process verdict LRU (keyed by `ip`, `ua`, method and normalised path). |
| `readyTimeoutMs` | `500` | Budget of the inline first license fetch. |
| `flushIntervalMs` | `5000` | Event batch interval for `flush()` in long-lived workers. |
| `licenseRefreshMs` | `21600000` | License refresh interval (6 h). |
| `store` | `"auto"` | Where the license lives between requests: `"auto"` (APCu when enabled, else a file), `"apcu"`, `"file"`, `"memory"`, or a `Fencepost\Store\Store`. |
| `cacheDir` | `sys_get_temp_dir()/fencepost` | Directory of the file store. |
| `transport` | `CurlTransport`, else `StreamTransport` | A `Fencepost\Transport`. |
| `logger` | `error_log()` | A callable taking one string, or an object with `warning()` (any PSR-3 logger). |
| `autoFlush` | `true` | Send events and run a due license refresh at the end of the request. |
| `finishRequest` | `true` | Call `fastcgi_finish_request()` (or `litespeed_finish_request()`) first, so that work happens after the client has its response. |

### Mode precedence and the kill switch

The dashboard's per-route mode is the source of truth: a decision from the
API carries the matched route rule's mode (or the site default), and the SDK
follows it, so you flip a route from monitor to enforce in the dashboard
with no redeploy. `mode` is only the default for decisions that carry none:
fast-path verdicts and fail-open decisions. This is the same rule as the
Node, Python, Go and Ruby SDKs.

`mode: "off"` takes Fencepost out of the path entirely: the middleware calls
your handler directly, `Guard::protect()` returns `false` at once, no
license is fetched, and there are no decide calls, no events and no
headers. Wire it to an env var (`'mode' => getenv('FENCEPOST_MODE') ?:
'monitor'`) and set `FENCEPOST_MODE=off` in an emergency.

### Client IP and proxies

The fast path checks a crawler's IP against its operator's published ranges,
so the client IP must be one a client cannot pick. `X-Forwarded-For` is
client-controlled: every proxy appends the address it saw, so only the
entries your own proxies added are trustworthy, and those are on the right.

`trustedProxies` lists those proxies. Entries:

| entry | means |
| --- | --- |
| `'10.0.0.0/8'`, `'2001:db8::/32'`, `'198.51.100.7'` | a CIDR or a single address |
| `'loopback'` | `127.0.0.0/8`, `::1/128` |
| `'private'` | `10/8`, `172.16/12`, `192.168/16`, `100.64/10`, `169.254/16`, `fc00::/7`, `fe80::/10` |
| `'cloudflare'` | the platform header `CF-Connecting-IP` is the client |
| `'vercel'` | `X-Vercel-Forwarded-For` is the client |
| `'fly'` | `Fly-Client-IP` is the client |
| `'netlify'` | `X-Nf-Client-Connection-Ip` is the client |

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

```php
'trustedProxies' => ['loopback'],         // php-fpm behind nginx on the same host
'trustedProxies' => ['private'],          // a load balancer in your VPC
'trustedProxies' => ['cloudflare'],       // origin only reachable via Cloudflare
'trustedProxies' => ['fly', 'private'],
'trustedProxies' => [],                   // trust nothing: always REMOTE_ADDR
```

**Unset (the default): the socket peer (`REMOTE_ADDR`) only.** No header is
read. **Changed:** the legacy `'trustProxy' => true` is now
shorthand for `'trustedProxies' => ['loopback', 'private']`, walked from the
right; it used to take the leftmost `X-Forwarded-For` entry, which any client
can set. `trustProxy` is ignored once `trustedProxies` is set. The SDK logs one warning per `Client` when a
request carries `X-Forwarded-For` and `trustedProxies` is unset (under
PHP-FPM that is once per worker process that sees one).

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

## The PHP request lifecycle

The other SDKs run in one long-lived process with background threads or
goroutines. Classic PHP (PHP-FPM, mod_php) starts every request from
scratch and has no background thread, so this SDK splits the work by when
it can run:

| work | Go / Ruby / Node | PHP |
| --- | --- | --- |
| license fetch on first use | background, requests wait ≤ 500 ms | inline on the first request only, bounded by `readyTimeoutMs`; on failure the request passes and the fetch is retried at the end of that request with the full 10 s budget; other requests back off for 1 min, then 2 and 4, at most 5 min (±20 %) |
| license refresh (6 h) | background ticker | never inline: at the end of a request (after `fastcgi_finish_request()`), one worker at a time (store lock); a failed refresh retries after 5 min |
| license storage | memory | APCu (shared by the pool) or a `0600` JSON file in `cacheDir`, so the pool fetches once, not per request. The file holds the license JWT, tables and policy, never the secret key |
| event batching | background, every 5 s or 50 | buffered during the request and posted at its end, after the response has been sent (batches of ≤ 50, 2 s timeout); long-lived workers call `flush()` (see below) |
| 1-in-10 allow sampling | process counter (1st, 11th, …) | APCu counter shared by the pool when available; otherwise each allow is kept with probability 1/10, which keeps `sample_rate`-weighted totals unbiased |
| verdict cache | in-process LRU | in-process LRU, written through to APCu when available (a FPM process forgets its LRU after each request) |
| idle keep-alive (an idle site must not show "stale") | background, every 5 min when nothing else reached decide | no timer: call `$fp->keepAlive()` from cron or a scheduler, see below |
| decide connection | kept alive | a new connection per request under FPM (PHP 8.5+ reuses it across requests through a persistent curl share handle); kept alive within a long-lived worker |

The end-of-request work runs from a shutdown function that registers itself
last, so your own shutdown functions still run before
`fastcgi_finish_request()` is called. Under PHP-FPM the client sees its
response before any Fencepost network call; under `php -S` and other SAPIs
without `fastcgi_finish_request()` the post happens before the connection
closes.

**Long-lived workers** (RoadRunner, FrankenPHP worker mode, Swoole,
ReactPHP): keep one `Client` for the worker's life and call `$fp->flush()`
after each response. It sends a batch only when 50 events are queued or 5 s
have passed (the Go SDK's rule), so it costs nothing on most requests.
`$fp->close()` flushes everything. Pass `'store' => 'memory'` if you do not
want APCu or a file.

**Keep-alive for idle sites.** The dashboard marks a site **stale** when
decide has heard nothing from its SDK for over 10 minutes, and a PHP site
without traffic makes no call. `$fp->keepAlive()` loads the license
(fetching it when there is none or a refresh is due), sends
`POST /v1/heartbeat` with the license JWT (5 s budget) and returns whether
decide accepted it; it never throws. Run it every 5 minutes:

```php
// Laravel (routes/console.php)
Schedule::call(fn () => app(\Fencepost\Client::class)->keepAlive())->everyFiveMinutes();
```

```cron
*/5 * * * * php -r 'require "/srv/app/vendor/autoload.php"; (new Fencepost\Client(["key" => getenv("FENCEPOST_KEY")]))->keepAlive();'
```

Without it, an idle PHP site shows stale until its next request; a site
that gets a request at least every 10 minutes does not need it. The CLI has
no APCu by default, so cron uses the file store and keeps its own license.

**The 25 ms budget** covers DNS, connect and TLS. When each FPM request opens
a new connection to a distant API, the handshake alone can exceed it and the
SDK fails open (`source: error`). Run with PHP 8.5+ (persistent curl share),
a long-lived worker, or an API endpoint close to your servers.

## The six behaviours

1. **extract**: builds a compact feature set from the request. It holds the
   ip (see [Client IP and proxies](#client-ip-and-proxies)), the ua, and
   selected headers as ordered `[name, value]` pairs: `accept`,
   `accept-language`, `accept-encoding`, `referer`, `sec-fetch-*`, the Web
   Bot Auth headers `signature`, `signature-input`, `signature-agent`, and
   the pay-per-crawl `crawler-max-price` / `crawler-exact-price`. It also
   holds the path as sent, the method, and the Fencepost token from the
   `X-Fencepost-Token` header or the `_fencepost` cookie.
2. **fast-path**: matches the UA and IP against the cached operator tables,
   with CIDR matching (IPv4 and IPv6, IPv4-mapped addresses unmapped) done
   locally with `inet_pton`. A confident match is decided locally from the
   policy snapshot that ships with the license, with no network call.
   Confident means a UA token **and** an IP inside the family's published
   ranges, or a raw-tool UA such as `curl`, `python-requests` or
   `Go-http-client` (never marked verified). Everything else goes to the
   API: impersonators (token match, IP outside the ranges), families with no
   policy entry, and **any UA that names a search engine**. Some operators
   are both an AI family and a search engine (Bingbot, Applebot), and the API
   resolves that tie in the search engine's favour.
3. **decide**: `POST /v1/decide` with `Authorization: Bearer <license-jwt>`
   and the body `{site, rid, ip, method, path, ua, authority, hdr, ja4, tok}`.
   The call has a **hard 25 ms deadline** (`CURLOPT_TIMEOUT_MS`). Verdicts
   are cached per `ip`, `ua`, method and normalised path (never across routes) for `ttl` seconds. A `ttl` of 0, challenged
   verdicts and pay-per-crawl decisions are never cached. On a timeout or an
   error, `onError` applies.
4. **enforce**: `allow` passes. `limit` returns 429 with `Retry-After`
   (the ttl, or 60). `cache` passes and adds `X-Fencepost-Cache-Hint`;
   serving snapshots is the platform's job in v1. `tarpit` sleeps (at most
   5 s) and then passes. `block` returns 403, or the server or policy status
   (402 included), with a short plain-text body that includes the request
   id. Every response the SDK touches carries `X-Fencepost-Request-Id`. When
   the effective mode is `monitor` the SDK **never** enforces.
5. **report**: events go to `POST /v1/events` as `{"events":[...]}`, at the
   end of the request (see the lifecycle above). One allow in ten is
   sampled; every non-allow, every flagged allow and every charged allow is
   sent. The buffer is bounded (1000).
6. **refresh-license**: `GET /v1/license` with the secret key on first use
   and then every 6 h. It returns `{jwt, tables}` (plus a policy snapshot).
   When `tables` is a version string, the document is fetched from
   `GET /v1/tables/{version}` (gzip). A **402** makes the SDK a no-op: it
   fails open and warns at most once per hour across the pool. If the API is
   unreachable, the cached jwt and tables keep working until the jwt expires
   (its `exp`, or 24 h), and then the SDK becomes a no-op.

## Fail-open guarantees

- `decide()`, `decideServer()`, the middleware, `Guard::protect()`,
  `flush()` and the shutdown work catch every `Throwable`. Any internal
  error turns into an allow and the request goes on. Exceptions thrown by
  **your** handler are not swallowed.
- Event reporting never delays a response. A slow or dead events endpoint
  costs at most 2 s of worker time after the response has been sent.
- License problems (402, expiry, unreachable API, an unwritable store)
  degrade to a pass-through no-op with an hourly warning. Your site stays
  up, unfiltered.
- Requests outside `routes` pass with zero processing.
- `close()` is idempotent. A closed client passes everything.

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
names matching `Fencepost\PayCrawl::DECIDE_HEADER_NAME_PATTERN`,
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
`hdr` (repeated lines joined with `, `), and **only when the request is
signed** (it carries `Signature-Input`) it also sends `authority` (the
`Host`) and appends `?query` to `path`. Unsigned traffic keeps sending the
bare path, because query strings can carry personal data.

## Development

```sh
composer install
vendor/bin/phpunit                         # in-process fake API + a php -S fake for the transports
for f in src/*.php src/Store/*.php tests/*.php examples/*.php; do php -l "$f"; done
../../scripts/audit-php.sh                 # composer audit on a fresh resolution (CI job audit-php)
```
