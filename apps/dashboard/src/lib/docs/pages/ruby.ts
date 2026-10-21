import type { DocPage } from '../types';
import { GO_ROUTES } from './go';

// Snippets and tables below are verbatim copies of packages/sdk-ruby/README.md;
// docs.test.ts fails when they drift from the README. The route-pattern block
// is identical to the Go README's, so the page reuses GO_ROUTES (also checked).

export const RB_INSTALL = `# Gemfile
gem "fencepost"`;

export const RB_RAILS = `# config/application.rb
config.middleware.use Fencepost::Middleware,
  key: ENV["FENCEPOST_KEY"],
  mode: ENV.fetch("FENCEPOST_MODE", "monitor"),
  routes: ["/blog/:path*", "/docs/*"]`;

export const RB_SINATRA = `require "sinatra"
require "fencepost"

use Fencepost::Middleware, key: ENV["FENCEPOST_KEY"], routes: ["/blog/:path*"]

get("/blog/:slug") { "post #{params[:slug]}" }`;

export const RB_HANAMI = `# config/app.rb
config.middleware.use Fencepost::Middleware, key: ENV["FENCEPOST_KEY"]`;

export const RB_RACK = `# config.ru
require "fencepost"
use Fencepost::Middleware, key: ENV["FENCEPOST_KEY"], mode: "monitor"
run MyApp`;

export const RB_EXAMPLE = `FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 FENCEPOST_TRUSTED_PROXIES=loopback \\
  rackup -I lib examples/config.ru -p 9292
curl -A 'GPTBot/1.1' -H 'X-Forwarded-For: 203.0.113.10' localhost:9292/blog/x`;

export const RB_DECIDE = `fp = Fencepost::Client.new(key: ENV["FENCEPOST_KEY"])

d = fp.decide(env)                  # never raises; waits at most 25 ms for the API
if (response = fp.apply(env, d))    # a Rack triple for 403/429/402/challenge,
  return response                   # or nil after waiting out a tarpit
end
status, headers, body = app.call(env)
d.plan.headers.each { |k, v| headers[k.downcase] = v }`;

export const RB_DECISION = {
	head: ['`Decision` field', 'meaning'],
	rows: [
		['`verdict`', '`allow` | `limit` | `cache` | `tarpit` | `block`'],
		[
			'`request_id`',
			'ulid-like id, sent to the API as `rid` and echoed in `X-Fencepost-Request-Id`'
		],
		[
			'`mode`',
			"effective mode: the decision API's, else the configured one (`monitor` never enforces; `off` when switched off)"
		],
		['`enforced`', 'whether `plan` reflects enforcement'],
		['`source`', '`fastpath` | `cache` | `api` | `error` | `noop` | `bypass` | `off`'],
		['`plan`', '`Plan(kind: "pass"|"respond", headers, status, body, delay)`'],
		['`flagged`', 'set when `on_error: "allow-flagged"` kicked in'],
		[
			'`charged`',
			'pay-per-crawl (beta): `nil` unless a charge decision, `true` for a charged allow'
		],
		['`score`, `family`, `verified`, `ttl`, `reason`', 'as returned by the API']
	]
};

export const RB_CONFIG = {
	head: ['option', 'default', 'description'],
	rows: [
		['`key`', '—', 'Fencepost secret key. If it is missing, the SDK warns once and does nothing.'],
		['`api_url`', '`$FENCEPOST_API_URL` or `https://api.fencepost.dev`', 'API base URL.'],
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
			'`on_error`',
			'`"allow"`',
			'What to do when decide times out or fails: `"allow"`, or `"allow-flagged"`, which adds `X-Fencepost-Flagged: 1`.'
		],
		['`tarpit_delay`', '`2`', 'Tarpit delay in seconds, capped at 5.'],
		[
			'`trusted_proxies`',
			'`nil`',
			'Proxies whose `X-Forwarded-For` entries are believed: CIDRs, addresses, `"loopback"`, `"private"`, or a platform (`"cloudflare"`, `"vercel"`, `"fly"`, `"netlify"`). See [Client IP and proxies](#client-ip-and-proxies).'
		],
		[
			'`trust_proxy`',
			'`false`',
			'Legacy shorthand for `trusted_proxies: %w[loopback private]` (walked from the right; it no longer takes the leftmost entry); ignored when `trusted_proxies` is set.'
		],
		[
			'`max_cache_entries`',
			'`10000`',
			'Upper bound on the verdict LRU (keyed by `ip`, `ua`, method and normalised path).'
		],
		['`ready_timeout`', '`0.5`', 'Seconds the first requests wait for the boot license.'],
		['`flush_interval`', '`5`', 'Event batch flush interval in seconds.'],
		['`license_refresh`', '`21600`', 'License refresh interval in seconds (6 h).'],
		[
			'`license_retry`',
			'`5`',
			'First retry delay (seconds) while no license was obtained yet; doubles per try, at most 5 min apart, ±20 %.'
		],
		[
			'`keep_alive`',
			'`nil`',
			'Idle keep-alive (README "Keep-alive (idle sites)"): `nil` = on, except in a serverless function; `true` forces it on, `false` switches it off.'
		],
		['`keep_alive_interval`', '`300`', 'Seconds between keep-alives.'],
		['`logger`', '`Kernel#warn`', 'A `Logger` (gets `#warn`) or any callable taking one string.']
	]
};

export const RB_EVENTS = {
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

export const RB_PAYCRAWL = {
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

export const ruby: DocPage = {
	slug: 'ruby',
	title: 'Ruby (Rack)',
	group: 'Install',
	lead: 'Rack middleware for Ruby 3.0+, standard library only. It plugs into Rails, Sinatra, Hanami, Roda and anything else built on Rack.',
	sources: [
		'packages/sdk-ruby/README.md',
		'packages/sdk-ruby/lib/fencepost/middleware.rb',
		'packages/sdk-ruby/lib/fencepost/client.rb',
		'packages/sdk-ruby/lib/fencepost/events.rb'
	],
	sections: [
		{
			heading: 'Install',
			blocks: [
				{ type: 'code', lang: 'ruby', code: RB_INSTALL },
				{
					type: 'p',
					text: '**Zero dependencies:** standard library only (`net/http`, `ipaddr`, `json`). The gem does not even depend on `rack`. The SDK never raises on your request path, and reporting never blocks a request.'
				}
			]
		},
		{
			heading: 'Add the middleware',
			id: 'usage',
			blocks: [
				{ type: 'code', lang: 'ruby', code: RB_RAILS, title: 'Rails' },
				{
					type: 'p',
					text: 'Behind a load balancer or CDN that sets `X-Forwarded-For`, add `trusted_proxies:` (see [Client IP and proxies](/docs/ruby#client-ip-and-proxies)). Rails’ own `ActionDispatch::RemoteIp` does not change `REMOTE_ADDR`, so the SDK does not see its result.'
				},
				{ type: 'code', lang: 'ruby', code: RB_SINATRA, title: 'Sinatra' },
				{ type: 'code', lang: 'ruby', code: RB_HANAMI, title: 'Hanami' },
				{ type: 'code', lang: 'ruby', code: RB_RACK, title: 'Plain Rack' },
				{
					type: 'p',
					text: 'A runnable app lives in `packages/sdk-ruby/examples/config.ru`:'
				},
				{ type: 'code', lang: 'sh', code: RB_EXAMPLE },
				{
					type: 'p',
					text: '**One client, several stacks:** `Fencepost::Middleware.new(app, client: fp)` shares one `Fencepost::Client` (one license, one verdict cache, one event queue). Any other keyword is a client option.'
				},
				{
					type: 'note',
					text: 'Start with `mode: "monitor"`, then flip routes to enforce in the dashboard once you trust the verdicts, with no redeploy: the decision API’s mode always wins over `mode`. See [Getting started](/docs/getting-started#enforce).'
				}
			]
		},
		{
			heading: 'Decision only',
			blocks: [
				{
					type: 'p',
					text: 'If your framework wants the decision but not the enforcement, call `decide` and `apply` yourself. `decide` reports a tarpit as `d.plan.delay` (seconds) and does not sleep; `apply` does the waiting. The middleware is `decide` followed by `apply`, and it also stores the decision in `env["fencepost.decision"]` for your app.'
				},
				{ type: 'code', lang: 'ruby', code: RB_DECIDE },
				{ type: 'table', ...RB_DECISION },
				{
					type: 'p',
					text: 'Response header names are written in lower case (Rack 3 requires it; Rack 2 accepts it; HTTP header names are case-insensitive).'
				}
			]
		},
		{
			heading: 'Configuration',
			blocks: [{ type: 'table', ...RB_CONFIG }]
		},
		{
			heading: 'Mode precedence and the kill switch',
			id: 'mode',
			blocks: [
				{
					type: 'p',
					text: 'The dashboard’s per-route mode is the source of truth: a decision from the API carries the matched route rule’s mode (or the site default), and the SDK follows it, so you flip a route from monitor to enforce in the dashboard with no redeploy. `mode` is only the default for decisions that carry none: fast-path verdicts and fail-open decisions. This is the same rule as the Node, Python and Go SDKs.'
				},
				{
					type: 'note',
					text: 'Emergency switch: `mode: "off"` takes Fencepost out of the path entirely. The middleware calls your app directly, no license thread starts, and there are no decide calls, no events and no headers. Wire it to an env var (`mode: ENV.fetch("FENCEPOST_MODE", "monitor")`), then set `FENCEPOST_MODE=off` and restart.'
				}
			]
		},
		{
			heading: 'Threads and forking servers',
			id: 'threads',
			blocks: [
				{
					type: 'p',
					text: '`Fencepost::Client` is thread-safe (Puma, Falcon threads, Sidekiq). Its two background threads (license refresh, event flushing) start lazily on the first request **in each process**: the client remembers the pid, so a preloading server (Puma cluster with `preload_app!`, Unicorn, Passenger) needs no `on_worker_boot` hook.'
				},
				{
					type: 'p',
					text: 'Call `fp.start` yourself to fetch the license at boot instead. Events still queued are flushed `at_exit` (waiting at most 2 s); `fp.close` does the same explicitly.'
				}
			]
		},
		{
			heading: 'Client IP and proxies',
			blocks: [
				{
					type: 'p',
					text: '`trusted_proxies` lists the proxies whose `X-Forwarded-For` entries are believed: CIDRs or addresses, `loopback`, `private`, or a platform whose client-IP header is authoritative (`cloudflare` → `CF-Connecting-IP`, `vercel` → `X-Vercel-Forwarded-For`, `fly` → `Fly-Client-IP`, `netlify` → `X-Nf-Client-Connection-Ip`). A peer (`REMOTE_ADDR`) outside the trusted ranges is the client; otherwise `X-Forwarded-For` is walked from the right and the first untrusted address wins. Exact rules, presets and the shared test vectors: [Proxies and forwarded headers](/docs/connectivity#proxies).'
				},
				{
					type: 'code',
					lang: 'ruby',
					code: `trusted_proxies: ["loopback"]          # puma behind nginx on the same host
trusted_proxies: ["private"]           # a load balancer in your VPC
trusted_proxies: ["cloudflare"]        # origin only reachable via Cloudflare
trusted_proxies: %w[fly private]
trusted_proxies: []                    # trust nothing: always REMOTE_ADDR`
				},
				{
					type: 'note',
					tone: 'warn',
					text: 'Unset (`nil`, the default): the socket peer only, no header is read. **Changed:** the legacy `trust_proxy: true` now means `loopback` + `private` walked from the right; it used to take the leftmost `X-Forwarded-For` entry, which any client can set. Platform headers count only from the platform’s published ranges, through a trusted proxy, or when there is no socket address. The SDK logs one warning when a request carries `X-Forwarded-For` and `trusted_proxies` is nil. `[]` trusts nothing.'
				}
			]
		},
		{
			heading: 'Route patterns',
			blocks: [{ type: 'code', lang: 'text', code: GO_ROUTES }]
		},
		{
			heading: 'Events and privacy',
			blocks: [
				{
					type: 'p',
					text: 'Each row posted to `/v1/events` holds exactly these fields, the same as the Go SDK sends:'
				},
				{ type: 'table', ...RB_EVENTS },
				{
					type: 'note',
					tone: 'warn',
					text: '**Referer: host only, cross-site only.** `referer_host` is the hostname of the `Referer` (lowercased, port and leading `www.` dropped) and only when it differs from the request host (`X-Forwarded-Host`, else `Host`). The path, query, scheme and userinfo are never kept.'
				},
				{
					type: 'p',
					text: 'One plain allow in ten is kept; every non-allow, every flagged allow and every charged allow is sent. The queue is bounded (1000): when it is full, events are dropped rather than blocking a request. The decision API reduces `ip` to its /24 or /48 prefix and `ua` to a 64-bit hash before anything reaches analytics. Details in [Privacy & data](/docs/privacy#event-rows).'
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
				{ type: 'table', ...RB_PAYCRAWL },
				{
					type: 'note',
					tone: 'warn',
					text: 'The `headers` map comes from the network, so only safe entries are applied: names matching `Fencepost::PayCrawl::DECIDE_HEADER_NAME_PATTERN`, `^crawler-[a-z0-9-]{1,48}$` (case-insensitive), values of at most 256 printable ASCII characters (no CR, LF or NUL), at most 8 entries. Anything else, such as `Set-Cookie`, `Location` or `Content-Type`, is dropped. Decide’s `body` is used when it is at most 2048 bytes without NUL, with the request id appended; otherwise the 402 carries the default `Access denied.` text. A charge decision is never cached.'
				}
			]
		},
		{
			heading: 'Fail-open guarantees',
			blocks: [
				{
					type: 'list',
					items: [
						'`decide`, `apply` and the SDK part of the middleware rescue everything except process control (`SignalException`, `SystemExit`, `NoMemoryError` and an outer `Timeout.timeout` firing). Any internal error turns into an allow and the request goes on. Exceptions raised by **your** app are not swallowed.',
						'Background threads rescue too, so they can never crash the process.',
						'Event reporting is fire-and-forget. A slow or dead events endpoint never slows a request.',
						'License problems (402, expiry, unreachable API) degrade to a pass-through no-op with an hourly warning. Your site stays up, unfiltered.',
						'Requests outside `routes` pass with zero processing. `close` is idempotent; a closed client passes everything.'
					]
				}
			]
		}
	]
};
