import type { DocPage } from '../types';
import { GO_ROUTES } from './go';

// Snippets and tables below are verbatim copies of packages/sdk-php/README.md;
// docs.test.ts fails when they drift from the README. The route-pattern block
// is identical to the Go README's, so the page reuses GO_ROUTES (also checked).

export const PHP_INSTALL = `composer require fencepost/fencepost`;

export const PHP_SLIM = `use Fencepost\\Client;
use Fencepost\\Middleware;
use Slim\\Factory\\AppFactory;

$app = AppFactory::create();
$fp = new Client([
    'key' => getenv('FENCEPOST_KEY'),
    'mode' => getenv('FENCEPOST_MODE') ?: 'monitor',
    'routes' => ['/blog/:path*', '/docs/*'],
]);
$app->add(new Middleware($fp, $app->getResponseFactory()));`;

export const PHP_LARAVEL = `// app/Http/Middleware/Fencepost.php
namespace App\\Http\\Middleware;

use Closure;
use Fencepost\\Client;
use Illuminate\\Http\\Request;
use Symfony\\Component\\HttpFoundation\\Response;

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
$this->app->singleton(\\Fencepost\\Client::class, fn () => new \\Fencepost\\Client([
    'key' => env('FENCEPOST_KEY'),
    'mode' => env('FENCEPOST_MODE', 'monitor'),
    'routes' => ['/blog/:path*'],
    'trustedProxies' => ['private'], // behind a load balancer you control
]));

// bootstrap/app.php (Laravel 11+)
->withMiddleware(fn ($m) => $m->prepend(\\App\\Http\\Middleware\\Fencepost::class))`;

export const PHP_SYMFONY = `public function onKernelRequest(RequestEvent $event): void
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
}`;

export const PHP_PLAIN = `require 'vendor/autoload.php';

$fp = new Fencepost\\Client(['key' => getenv('FENCEPOST_KEY')]);
if (Fencepost\\Guard::protect($fp)) {
    exit; // Fencepost already sent the response (403/429/402/challenge)
}
// ... your page`;

export const PHP_EXAMPLE = `FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 FENCEPOST_TRUSTED_PROXIES=loopback \\
  php -S 127.0.0.1:8081 examples/plain.php
curl -A 'GPTBot/1.1' -H 'X-Forwarded-For: 203.0.113.10' localhost:8081/blog/x`;

export const PHP_DECIDE = `$d = $fp->decide($psrRequest);   // or $fp->decideServer($_SERVER, $_COOKIE)`;

export const PHP_DECISION = {
	head: ['`Decision` property', 'meaning'],
	rows: [
		['`verdict`', '`allow` | `limit` | `cache` | `tarpit` | `block`'],
		[
			'`requestId`',
			'ulid-like id, sent to the API as `rid` and echoed in `X-Fencepost-Request-Id`'
		],
		[
			'`mode`',
			"effective mode: the decision API's, else the configured one (`monitor` never enforces; `off` when switched off)"
		],
		['`enforced`', 'whether `plan` reflects enforcement'],
		['`source`', '`fastpath` | `cache` | `api` | `error` | `noop` | `bypass` | `off`'],
		['`plan`', '`Plan {kind: pass|respond, headers, status, body, delay}`'],
		['`flagged`', 'set when `onError: "allow-flagged"` kicked in'],
		[
			'`charged`',
			'pay-per-crawl (beta): `null` unless a charge decision, `true` for a charged allow'
		],
		['`score`, `family`, `verified`, `ttl`, `reason`', 'as returned by the API']
	]
};

export const PHP_CONFIG = {
	head: ['key', 'default', 'description'],
	rows: [
		['`key`', '—', 'Fencepost secret key. If it is missing, the SDK warns once and does nothing.'],
		['`apiUrl`', '`$FENCEPOST_API_URL` or `https://api.fencepost.dev`', 'API base URL.'],
		['`site`', '—', 'Site identifier sent with decide and event calls.'],
		[
			'`mode`',
			'`"monitor"`',
			'`"monitor"` (record only, never interrupt) or `"enforce"` (act on verdicts) is the default for decisions that carry no mode of their own (fast-path, fail-open): whenever the decision API returns a mode, the route rule\'s mode set in the dashboard, the SDK follows it. `"off"` is the kill switch: the SDK does nothing, with no API calls, no events and no headers. Any other value means `"monitor"`.'
		],
		[
			'`routes`',
			'all',
			'Route patterns. Requests that match none pass with **no** processing. Matched case-insensitively against the normalised path (`/%62log/x`, `//blog//x` and `/a/../blog/x` are `/blog/x`).'
		],
		[
			'`onError`',
			'`"allow"`',
			'What to do when decide times out or fails: `"allow"`, or `"allow-flagged"`, which adds `X-Fencepost-Flagged: 1`.'
		],
		['`tarpitMs`', '`2000`', 'Tarpit delay, capped at 5000.'],
		[
			'`trustedProxies`',
			'unset',
			"Proxies whose `X-Forwarded-For` entries are believed: CIDRs, addresses, `'loopback'`, `'private'`, or a platform (`'cloudflare'`, `'vercel'`, `'fly'`, `'netlify'`). See [Client IP and proxies](#client-ip-and-proxies)."
		],
		[
			'`trustProxy`',
			'`false`',
			"Legacy shorthand for `'trustedProxies' => ['loopback', 'private']` (walked from the right; it no longer takes the leftmost entry); ignored when `trustedProxies` is set."
		],
		[
			'`maxCacheEntries`',
			'`10000`',
			'Upper bound on the in-process verdict LRU (keyed by `ip`, `ua`, method and normalised path).'
		],
		['`readyTimeoutMs`', '`500`', 'Budget of the inline first license fetch.'],
		['`flushIntervalMs`', '`5000`', 'Event batch interval for `flush()` in long-lived workers.'],
		['`licenseRefreshMs`', '`21600000`', 'License refresh interval (6 h).'],
		[
			'`store`',
			'`"auto"`',
			'Where the license lives between requests: `"auto"` (APCu when enabled, else a file), `"apcu"`, `"file"`, `"memory"`, or a `Fencepost\\Store\\Store`.'
		],
		['`cacheDir`', '`sys_get_temp_dir()/fencepost`', 'Directory of the file store.'],
		['`transport`', '`CurlTransport`, else `StreamTransport`', 'A `Fencepost\\Transport`.'],
		[
			'`logger`',
			'`error_log()`',
			'A callable taking one string, or an object with `warning()` (any PSR-3 logger).'
		],
		[
			'`autoFlush`',
			'`true`',
			'Send events and run a due license refresh at the end of the request.'
		],
		[
			'`finishRequest`',
			'`true`',
			'Call `fastcgi_finish_request()` (or `litespeed_finish_request()`) first, so that work happens after the client has its response.'
		]
	]
};

export const PHP_LIFECYCLE = {
	head: ['work', 'Go / Ruby / Node', 'PHP'],
	rows: [
		[
			'license fetch on first use',
			'background, requests wait ≤ 500 ms',
			'inline on the first request only, bounded by `readyTimeoutMs`; on failure the request passes and the fetch is retried at the end of that request with the full 10 s budget; other requests back off for 1 min, then 2 and 4, at most 5 min (±20 %)'
		],
		[
			'license refresh (6 h)',
			'background ticker',
			'never inline: at the end of a request (after `fastcgi_finish_request()`), one worker at a time (store lock); a failed refresh retries after 5 min'
		],
		[
			'license storage',
			'memory',
			'APCu (shared by the pool) or a `0600` JSON file in `cacheDir`, so the pool fetches once, not per request. The file holds the license JWT, tables and policy, never the secret key'
		],
		[
			'event batching',
			'background, every 5 s or 50',
			'buffered during the request and posted at its end, after the response has been sent (batches of ≤ 50, 2 s timeout); long-lived workers call `flush()` (see below)'
		],
		[
			'1-in-10 allow sampling',
			'process counter (1st, 11th, …)',
			'APCu counter shared by the pool when available; otherwise each allow is kept with probability 1/10, which keeps `sample_rate`-weighted totals unbiased'
		],
		[
			'verdict cache',
			'in-process LRU',
			'in-process LRU, written through to APCu when available (a FPM process forgets its LRU after each request)'
		],
		[
			'idle keep-alive (an idle site must not show "stale")',
			'background, every 5 min when nothing else reached decide',
			'no timer: call `$fp->keepAlive()` from cron or a scheduler, see below'
		],
		[
			'decide connection',
			'kept alive',
			'a new connection per request under FPM (PHP 8.5+ reuses it across requests through a persistent curl share handle); kept alive within a long-lived worker'
		]
	]
};

export const PHP_EVENTS = {
	head: ['field', 'content'],
	rows: [
		['`rid`', 'request id (also sent as `X-Fencepost-Request-Id`)'],
		['`ts`', 'epoch milliseconds'],
		['`site`', 'the `site` option, when set'],
		['`ip`, `ua`', 'client IP and User-Agent, as extracted (behaviour 1)'],
		['`path`, `method`', 'request path (no query) and method'],
		['`verdict`, `source`, `mode`, `family`, `verified`, `score`, `flagged`', 'from the decision'],
		[
			'`charged`',
			'pay-per-crawl (beta) decisions only: `true` for a charged allow, `false` otherwise'
		],
		['`referer_host`', 'host of a cross-site `Referer`, or `""`'],
		['`sample_rate`', 'requests this row stands for: `10` for a sampled allow, `1` otherwise']
	]
};

export const PHP_PAYCRAWL = {
	head: ['decision', 'enforce', 'monitor'],
	rows: [
		[
			'`block` + `status: 402`',
			"respond 402 with the allowlisted `headers` (`crawler-price`, `crawler-error`) and decide's `body`, plus `X-Fencepost-Request-Id`",
			'pass, nothing added'
		],
		[
			'`allow` + `charged: true`',
			'pass and add the allowlisted `headers` (`crawler-charged`) to the response',
			'pass, nothing added'
		]
	]
};

export const php: DocPage = {
	slug: 'php',
	title: 'PHP (PSR-15)',
	group: 'Install',
	lead: 'A PSR-15 middleware for PHP 8.1+ (Slim, Mezzio and any PSR-15 pipeline), recipes for Laravel and Symfony, and a plain-PHP guard for scripts with no framework.',
	sources: [
		'packages/sdk-php/README.md',
		'packages/sdk-php/src/Client.php',
		'packages/sdk-php/src/Middleware.php',
		'packages/sdk-php/src/Guard.php',
		'packages/sdk-php/src/Store/FileStore.php'
	],
	sections: [
		{
			heading: 'Install',
			blocks: [
				{ type: 'code', lang: 'sh', code: PHP_INSTALL },
				{
					type: 'p',
					text: '**No third-party runtime code.** The only requirements are the PSR interface packages PSR-15 needs (`psr/http-message`, `psr/http-server-middleware`, `psr/http-factory`). HTTP goes through `ext-curl`, or PHP streams when curl is missing. The SDK never throws on your request path, and reporting never delays a response.'
				}
			]
		},
		{
			heading: 'Slim and PSR-15',
			id: 'usage',
			blocks: [
				{ type: 'code', lang: 'php', code: PHP_SLIM, title: 'Slim' },
				{
					type: 'p',
					text: '`Middleware` takes the client, any PSR-17 `ResponseFactoryInterface` and, optionally, a `StreamFactoryInterface`. The decision reaches your handler as the `fencepost.decision` request attribute. Mezzio and Laminas pipelines take it the same way (`$app->pipe(...)`).'
				},
				{
					type: 'note',
					text: 'Start with `mode: "monitor"`, then flip routes to enforce in the dashboard once you trust the verdicts, with no redeploy: the decision API’s mode always wins over `mode`. See [Getting started](/docs/getting-started#enforce).'
				}
			]
		},
		{
			heading: 'Laravel',
			blocks: [
				{
					type: 'p',
					text: 'Laravel middleware is not PSR-15, so wrap the client in a small middleware class of your own. `decideServer()` reads the same `$_SERVER`-shaped array Laravel and Symfony keep in `$request->server`:'
				},
				{ type: 'code', lang: 'php', code: PHP_LARAVEL, title: 'Laravel' }
			]
		},
		{
			heading: 'Symfony',
			blocks: [
				{
					type: 'p',
					text: 'The same pattern as an event subscriber on `kernel.request` (priority high enough to run before the router) plus `kernel.response` for the pass headers:'
				},
				{ type: 'code', lang: 'php', code: PHP_SYMFONY, title: 'Symfony' },
				{
					type: 'p',
					text: 'With `symfony/psr-http-message-bridge` you can use `Fencepost\\Middleware` directly instead.'
				}
			]
		},
		{
			heading: 'Plain PHP',
			blocks: [
				{ type: 'code', lang: 'php', code: PHP_PLAIN },
				{
					type: 'p',
					text: 'Call it before any output. `Guard::protect()` decides from `$_SERVER` and `$_COOKIE`, sends an enforced response itself and returns `true`, or waits out a tarpit, adds the pass headers with `header()` and returns `false`.'
				},
				{
					type: 'p',
					text: 'Runnable examples for `php -S` live in `packages/sdk-php/examples`:'
				},
				{ type: 'code', lang: 'sh', code: PHP_EXAMPLE }
			]
		},
		{
			heading: 'Decision only',
			blocks: [
				{ type: 'code', lang: 'php', code: PHP_DECIDE },
				{
					type: 'p',
					text: '`decide()` never throws and waits at most 25 ms for the API. It reports a tarpit as `$d->plan->delay` (seconds) and does not sleep.'
				},
				{ type: 'table', ...PHP_DECISION }
			]
		},
		{
			heading: 'Configuration',
			blocks: [{ type: 'table', ...PHP_CONFIG }]
		},
		{
			heading: 'Mode precedence and the kill switch',
			id: 'mode',
			blocks: [
				{
					type: 'p',
					text: 'The dashboard’s per-route mode is the source of truth: a decision from the API carries the matched route rule’s mode (or the site default), and the SDK follows it, so you flip a route from monitor to enforce in the dashboard with no redeploy. `mode` is only the default for decisions that carry none: fast-path verdicts and fail-open decisions. This is the same rule as the Node, Python, Go and Ruby SDKs.'
				},
				{
					type: 'note',
					text: "Emergency switch: `mode: \"off\"` takes Fencepost out of the path entirely. The middleware calls your handler directly, `Guard::protect()` returns `false` at once, no license is fetched, and there are no decide calls, no events and no headers. Wire it to an env var (`'mode' => getenv('FENCEPOST_MODE') ?: 'monitor'`) and set `FENCEPOST_MODE=off` in an emergency."
				}
			]
		},
		{
			heading: 'Client IP and proxies',
			blocks: [
				{
					type: 'p',
					text: '`trustedProxies` lists the proxies whose `X-Forwarded-For` entries are believed: CIDRs or addresses, `loopback`, `private`, or a platform whose client-IP header is authoritative (`cloudflare` → `CF-Connecting-IP`, `vercel` → `X-Vercel-Forwarded-For`, `fly` → `Fly-Client-IP`, `netlify` → `X-Nf-Client-Connection-Ip`). A peer (`REMOTE_ADDR`) outside the trusted ranges is the client; otherwise `X-Forwarded-For` is walked from the right and the first untrusted address wins. Exact rules, presets and the shared test vectors: [Proxies and forwarded headers](/docs/connectivity#proxies).'
				},
				{
					type: 'code',
					lang: 'php',
					code: `'trustedProxies' => ['loopback'],         // php-fpm behind nginx on the same host
'trustedProxies' => ['private'],          // a load balancer in your VPC
'trustedProxies' => ['cloudflare'],       // origin only reachable via Cloudflare
'trustedProxies' => ['fly', 'private'],
'trustedProxies' => [],                   // trust nothing: always REMOTE_ADDR`
				},
				{
					type: 'note',
					tone: 'warn',
					text: 'Unset (the default): the socket peer only, no header is read. **Changed:** the legacy `trustProxy => true` now means `loopback` + `private` walked from the right; it used to take the leftmost `X-Forwarded-For` entry, which any client can set. Platform headers count only from the platform’s published ranges, through a trusted proxy, or when there is no socket address. The SDK logs one warning per `Client` when a request carries `X-Forwarded-For` and `trustedProxies` is unset. `[]` trusts nothing.'
				}
			]
		},
		{
			heading: 'Route patterns',
			blocks: [{ type: 'code', lang: 'text', code: GO_ROUTES }]
		},
		{
			heading: 'The PHP request lifecycle',
			id: 'lifecycle',
			blocks: [
				{
					type: 'p',
					text: 'The other SDKs run in one long-lived process with background threads or goroutines. Classic PHP (PHP-FPM, mod_php) starts every request from scratch and has no background thread, so this SDK splits the work by when it can run:'
				},
				{ type: 'table', ...PHP_LIFECYCLE },
				{
					type: 'p',
					text: 'In short: the license is fetched **inline once**, on the first request, and then shared through APCu or a `0600` file; the 6-hour refresh and the event post happen **after the response**, via `fastcgi_finish_request()`. The end-of-request work runs from a shutdown function that registers itself last, so your own shutdown functions still run before `fastcgi_finish_request()` is called. Under PHP-FPM the client sees its response before any Fencepost network call; under `php -S` and other SAPIs without `fastcgi_finish_request()` the post happens before the connection closes.'
				},
				{
					type: 'p',
					text: "**Long-lived workers** (RoadRunner, FrankenPHP worker mode, Swoole, ReactPHP): keep one `Client` for the worker’s life and call `$fp->flush()` after each response. It sends a batch only when 50 events are queued or 5 s have passed (the Go SDK’s rule), so it costs nothing on most requests. `$fp->close()` flushes everything. Pass `'store' => 'memory'` if you do not want APCu or a file."
				},
				{
					type: 'note',
					tone: 'warn',
					text: '**The 25 ms budget** covers DNS, connect and TLS. When each FPM request opens a new connection to a distant API, the handshake alone can exceed it and the SDK fails open (`source: error`). Run with PHP 8.5+ (persistent curl share), a long-lived worker, or an API endpoint close to your servers.'
				}
			]
		},
		{
			heading: 'Events and privacy',
			blocks: [
				{
					type: 'p',
					text: 'Each row posted to `/v1/events` holds exactly these fields, the same as the Go SDK sends:'
				},
				{ type: 'table', ...PHP_EVENTS },
				{
					type: 'note',
					tone: 'warn',
					text: '**Referer: host only, cross-site only.** `referer_host` is the hostname of the `Referer` (lowercased, port and leading `www.` dropped) and only when it differs from the request host (`X-Forwarded-Host`, else `Host`). The path, query, scheme and userinfo are never kept.'
				},
				{
					type: 'p',
					text: 'One plain allow in ten is sampled; every non-allow, every flagged allow and every charged allow is sent. The buffer is bounded (1000). The decision API reduces `ip` to its /24 or /48 prefix and `ua` to a 64-bit hash before anything reaches analytics. Details in [Privacy & data](/docs/privacy#event-rows).'
				}
			]
		},
		{
			heading: 'Pay-per-crawl (beta)',
			id: 'pay-per-crawl',
			blocks: [
				{
					type: 'p',
					text: 'When a site’s policy charges verified AI crawlers, the decision API answers with HTTP 402 and a price, and lets a crawler through once it declares it will pay (`crawler-max-price` or `crawler-exact-price`, forwarded in `hdr`). Nothing is settled: “charged” means “would be billed”.'
				},
				{ type: 'table', ...PHP_PAYCRAWL },
				{
					type: 'note',
					tone: 'warn',
					text: 'The `headers` map comes from the network, so only safe entries are applied: names matching `Fencepost\\PayCrawl::DECIDE_HEADER_NAME_PATTERN`, `^crawler-[a-z0-9-]{1,48}$` (case-insensitive), values of at most 256 printable ASCII characters (no CR, LF or NUL), at most 8 entries. Anything else, such as `Set-Cookie`, `Location` or `Content-Type`, is dropped. Decide’s `body` is used when it is at most 2048 bytes without NUL, with the request id appended; otherwise the 402 carries the default `Access denied.` text. A charge decision is never cached.'
				}
			]
		},
		{
			heading: 'Fail-open guarantees',
			blocks: [
				{
					type: 'list',
					items: [
						'`decide()`, `decideServer()`, the middleware, `Guard::protect()`, `flush()` and the shutdown work catch every `Throwable`. Any internal error turns into an allow and the request goes on. Exceptions thrown by **your** handler are not swallowed.',
						'Event reporting never delays a response. A slow or dead events endpoint costs at most 2 s of worker time after the response has been sent.',
						'License problems (402, expiry, unreachable API, an unwritable store) degrade to a pass-through no-op with an hourly warning. Your site stays up, unfiltered.',
						'Requests outside `routes` pass with zero processing. `close()` is idempotent; a closed client passes everything.'
					]
				}
			]
		}
	]
};
