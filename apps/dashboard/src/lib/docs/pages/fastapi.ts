import type { DocPage } from '../types';

// PY_QUICKSTART and the tables are verbatim copies of
// packages/sdk-python/README.md; docs.test.ts fails when they drift.

export const PY_QUICKSTART = `import os
from fencepost.asgi import FencepostMiddleware

app.add_middleware(
    FencepostMiddleware,
    key=os.environ["FENCEPOST_KEY"],
    mode="monitor",                      # the dashboard's per-route mode wins
    routes=["/blog/*", "/docs/*"],       # omit to cover every route
    on_error="allow",                    # or "allow-flagged"
    api_url="https://decide.fencepost.dev",
    trusted_proxies=["loopback"],        # see "Client IP and proxies"
)`;

export const PY_MODE = {
	head: ['`mode`', 'behaviour'],
	rows: [
		[
			'`"monitor"` (default)',
			'Record only, never interrupt, for decisions that carry no mode of their own.'
		],
		['`"enforce"`', 'Act on verdicts, for decisions that carry no mode of their own.'],
		[
			'`"off"`',
			'Kill switch: every request passes straight through. No API calls, no events, no headers.'
		]
	]
};

export const PY_ENFORCE = {
	head: ['verdict', 'behaviour'],
	rows: [
		['`allow`', 'pass through untouched (a charged pay-per-crawl allow gets `crawler-charged`)'],
		['`limit`', '`429` + `Retry-After`'],
		['`cache`', 'pass + `X-Fencepost-Cache-Hint` response header'],
		['`tarpit`', 'delay (hard-capped at 5 s), then pass'],
		[
			'`block`',
			"`403` (or server-provided status) with a short plain body; a pay-per-crawl `402` carries `crawler-price` and decide's body"
		]
	]
};

export const PY_EVENTS = {
	head: ['field', 'content'],
	rows: [
		['`rid`', 'request id (also sent as `X-Fencepost-Request-Id`)'],
		['`ts`', 'epoch seconds (float)'],
		['`site`', 'the `site` argument, or `null`'],
		['`ip`, `ua`', 'client IP and User-Agent, as extracted'],
		['`path`, `method`', 'request path and method'],
		[
			'`verdict`, `score`, `family`, `verified`, `mode`, `source`, `flagged`',
			'from the decision (`family` falls back to the fast-path family)'
		],
		['`raw_tool`', 'whether the fast path saw a raw-tool UA'],
		[
			'`charged`',
			'pay-per-crawl (beta) decisions only: `true` for a charged allow, `false` otherwise'
		],
		['`referer_host`', 'host of a cross-site `Referer`, or `""`'],
		['`sample_rate`', 'requests this row stands for: `10` for a sampled allow, `1` otherwise']
	]
};

export const PY_PAYCRAWL = {
	head: ['decision', 'enforce', 'monitor'],
	rows: [
		[
			'`block` + `status: 402`',
			"respond 402 with the allowlisted `headers` (`crawler-price`, `crawler-error`) and decide's `body`, plus `X-Fencepost-Request-Id`",
			'pass, nothing added'
		],
		[
			'`allow` + `charged: true`',
			"pass and add the allowlisted `headers` (`crawler-charged`) to the app's response",
			'pass, nothing added'
		]
	]
};

export const fastapi: DocPage = {
	slug: 'fastapi',
	title: 'FastAPI / ASGI',
	group: 'Install',
	lead: 'Pure-ASGI middleware for FastAPI, Starlette, Django ASGI, Litestar — anything that speaks ASGI. The only runtime dependency is `httpx`.',
	sources: ['packages/sdk-python/README.md', 'packages/sdk-python/src/fencepost/asgi.py'],
	sections: [
		{
			heading: 'Quickstart',
			blocks: [
				{ type: 'code', lang: 'python', code: PY_QUICKSTART },
				{ type: 'p', text: 'Requests outside `routes` pass through completely untouched.' },
				{
					type: 'note',
					text: 'For a first rollout keep `mode="monitor"` and flip routes to enforce in the dashboard once you trust the verdicts, with no redeploy. See [Getting started](/docs/getting-started#enforce).'
				}
			]
		},
		{
			heading: 'Mode',
			blocks: [
				{ type: 'table', ...PY_MODE },
				{
					type: 'p',
					text: 'Whenever the decision API returns a mode (the matched route rule’s mode, or the site default, set in the dashboard) the middleware follows it, and `mode` only applies to decisions without one, such as fail-open decisions. Any other value falls back to `"monitor"`.'
				},
				{
					type: 'note',
					text: 'Emergency switch: pass `mode=os.environ.get("FENCEPOST_MODE", "monitor")`, then set `FENCEPOST_MODE=off` and restart to take Fencepost out of the path entirely.'
				}
			]
		},
		{
			heading: 'Parameters',
			blocks: [
				{
					type: 'p',
					text: 'Keyword arguments of `FencepostMiddleware`, with the defaults from its signature:'
				},
				{
					type: 'table',
					head: ['argument', 'default', 'description'],
					rows: [
						['`key`', 'required', 'Fencepost secret key.'],
						[
							'`mode`',
							'`"monitor"`',
							'Default for decisions without a mode of their own: `"enforce"` or `"monitor"`. The decision API’s mode wins; `"off"` is the kill switch. See [Mode](#mode).'
						],
						[
							'`routes`',
							'every route',
							'Route patterns to cover, e.g. `"/blog/*"`. Matched case-insensitively against the normalised path (`/%62log/x`, `//blog//x` and `/a/../blog/x` are `/blog/x`).'
						],
						[
							'`on_error`',
							'`"allow"`',
							'On decide timeout or error: `"allow"` or `"allow-flagged"`.'
						],
						['`api_url`', '`"https://decide.fencepost.dev"`', 'Decision API base URL.'],
						['`site`', '`None`', 'Site identifier.'],
						[
							'`trusted_proxies`',
							'`None`',
							'Proxies whose `X-Forwarded-For` entries are believed. See [Client IP and proxies](#client-ip-and-proxies).'
						]
					]
				}
			]
		},
		{
			heading: 'Client IP and proxies',
			blocks: [
				{
					type: 'p',
					text: '`trusted_proxies` lists the proxies whose `X-Forwarded-For` entries are believed: CIDRs or addresses, `loopback`, `private`, or a platform whose client-IP header is authoritative (`cloudflare` → `CF-Connecting-IP`, `vercel` → `X-Vercel-Forwarded-For`, `fly` → `Fly-Client-IP`, `netlify` → `X-Nf-Client-Connection-Ip`). A peer (`scope["client"]`) outside the trusted ranges is the client; otherwise `X-Forwarded-For` is walked from the right and the first untrusted address wins. Exact rules, presets and the shared test vectors: [Proxies and forwarded headers](/docs/connectivity#proxies).'
				},
				{
					type: 'code',
					lang: 'python',
					code: `trusted_proxies=["loopback"]     # uvicorn behind nginx on the same host
trusted_proxies=["private"]      # a load balancer in your VPC
trusted_proxies=["cloudflare"]   # origin only reachable via Cloudflare
trusted_proxies=["fly", "private"]
trusted_proxies=[]               # trust nothing: always the socket peer`
				},
				{
					type: 'note',
					tone: 'warn',
					text: '**Changed default.** Unset (`None`), the client IP is the socket peer (`scope["client"]`) only and no header is read; before, the leftmost `X-Forwarded-For` entry won, which let any client pick its IP. The middleware logs one warning (logger `fencepost`) when a request carries `X-Forwarded-For`; behind a proxy set `trusted_proxies`. Platform headers count only from the platform’s published ranges, through a trusted proxy, or when there is no socket address. Uvicorn’s `--forwarded-allow-ips` rewrites only `scope["client"]`; with it in front, `trusted_proxies=[]` takes that peer as is.'
				}
			]
		},
		{
			heading: 'What it does',
			blocks: [
				{
					type: 'list',
					ordered: true,
					items: [
						'**extract** — client IP (see [Client IP and proxies](#client-ip-and-proxies)), User-Agent, a small ordered set of headers (`accept*`, `referer`, `sec-fetch-*`, the Web Bot Auth `signature*` headers and the pay-per-crawl `crawler-max-price` / `crawler-exact-price`), path and method. No bodies, no cookies, no auth headers.',
						'**fast-path** — UA + IP check against cached crawler tables fetched by version from the API. CIDR matching is stdlib `ipaddress`, IPv4 and IPv6. Raw tooling UAs (`curl`, `python-requests`, `Scrapy`, …) are classified locally as unverified automation.',
						'**decide** — `POST /v1/decide` with a **hard 25 ms budget**. Verdicts are cached per ip, ua, method and normalised path for the server-provided TTL (bounded, max 10k entries); a TTL of 0 and every pay-per-crawl decision are never cached. On error or timeout the request proceeds per `on_error`.',
						'**enforce** — see the table below. Responses the SDK generates or annotates carry `X-Fencepost-Request-Id`. When the effective mode is monitor (see [Mode](#mode)) nothing is ever enforced.',
						'**report** — sampled events (1-in-10 allows, every non-allow and every charged allow) are batched to `POST /v1/events` in the background: flushed every 5 seconds or at 50 events. See [Events and privacy](#events-and-privacy).',
						'**refresh-license** — on startup and every 6 hours the secret key is exchanged for a short-lived JWT and a tables version (`GET /v1/license`). On `402` the SDK becomes a no-op with an hourly warning log; if the API is unreachable, the cached JWT is used until it expires.'
					]
				},
				{ type: 'table', ...PY_ENFORCE }
			]
		},
		{
			heading: 'Events and privacy',
			blocks: [
				{ type: 'p', text: 'Each event row holds exactly these fields:' },
				{ type: 'table', ...PY_EVENTS },
				{
					type: 'list',
					items: [
						'`referer_host` is only the host of an `http(s)` Referer — lowercased, no port, no leading `www.` — and `""` when the Referer points at the request’s own host. The path and query of the Referer never go into an event.',
						'One allow in ten is kept (`allow_sample_rate`, default 10) with `sample_rate` set to that N; every non-allow and every charged allow is kept with `sample_rate: 1`. Unlike the Node and Go SDKs, a flagged allow is sampled like any other allow.',
						'The decision API reduces `ip` to its /24 or /48 prefix and `ua` to a hash before anything is stored, and pins the row to the license’s site. Details in [Privacy & data](/docs/privacy#event-rows).'
					]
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
				{ type: 'table', ...PY_PAYCRAWL },
				{
					type: 'note',
					tone: 'warn',
					text: 'Only safe entries of decide’s `headers` map are applied: names matching `^crawler-[a-z0-9-]{1,48}$` (case-insensitive), values of at most 256 printable ASCII characters (no CR, LF or NUL), at most 8 entries — `Set-Cookie`, `Location`, `Content-Type` and anything else are dropped. Decide’s `body` is used when it is at most 2048 bytes (UTF-8), with the request id appended; otherwise the default text. A charge decision is never cached.'
				}
			]
		},
		{
			heading: 'The one rule',
			blocks: [
				{
					type: 'p',
					text: '**The SDK never raises on the request path.** Timeouts, bad payloads, an unreachable API, an expired license, bugs in the middleware itself — every failure mode degrades to passing the request through to your app.'
				}
			]
		},
		{
			heading: 'Lifecycle',
			blocks: [
				{
					type: 'p',
					text: 'Background tasks (license refresh, event flushing) start on ASGI `lifespan.startup` — or lazily on the first matched request if your server doesn’t emit lifespan events — and are cancelled and flushed cleanly on `lifespan.shutdown`.'
				}
			]
		}
	]
};
