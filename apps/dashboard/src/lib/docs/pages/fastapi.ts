import type { DocPage } from '../types';

// PY_QUICKSTART is a verbatim copy of packages/sdk-python/README.md (Quickstart);
// docs.test.ts fails when it drifts.

export const PY_QUICKSTART = `import os
from fencepost.asgi import FencepostMiddleware

app.add_middleware(
    FencepostMiddleware,
    key=os.environ["FENCEPOST_KEY"],
    mode="enforce",                      # or "monitor": record, never enforce
    routes=["/blog/*", "/docs/*"],       # omit to cover every route
    on_error="allow",                    # or "allow-flagged"
    api_url="https://decide.fencepost.dev",
)`;

export const PY_ENFORCE = {
	head: ['verdict', 'behaviour'],
	rows: [
		['`allow`', 'pass through untouched'],
		['`limit`', '`429` + `Retry-After`'],
		['`cache`', 'pass + `X-Fencepost-Cache-Hint` response header'],
		['`tarpit`', 'delay (hard-capped at 5 s), then pass'],
		['`block`', '`403` (or server-provided status) with a short plain body']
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
		['`referer_host`', 'host of a cross-site `Referer`, or `""`'],
		['`sample_rate`', 'requests this row stands for: `10` for a sampled allow, `1` otherwise']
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
					text: 'For a first rollout pass `mode="monitor"`: verdicts are recorded and nothing is enforced. See [Getting started](/docs/getting-started).'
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
							'`"enforce"`',
							'`"monitor"` records, never enforces; `"enforce"` acts on verdicts.'
						],
						['`routes`', 'every route', 'Route patterns to cover, e.g. `"/blog/*"`.'],
						[
							'`on_error`',
							'`"allow"`',
							'On decide timeout or error: `"allow"` or `"allow-flagged"`.'
						],
						['`api_url`', '`"https://decide.fencepost.dev"`', 'Decision API base URL.'],
						['`site`', '`None`', 'Site identifier.']
					]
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
						'**extract** — client IP (leftmost `X-Forwarded-For`, else the socket peer), User-Agent, a small ordered set of headers (`accept*`, `referer`, `sec-fetch-*`), path and method. No bodies, no cookies, no auth headers.',
						'**fast-path** — UA + IP check against cached crawler tables fetched by version from the API. CIDR matching is stdlib `ipaddress`, IPv4 and IPv6. Raw tooling UAs (`curl`, `python-requests`, `Scrapy`, …) are classified locally as unverified automation.',
						'**decide** — `POST /v1/decide` with a **hard 25 ms budget**. Verdicts are cached per ip+ua for the server-provided TTL (bounded, max 10k entries). On error or timeout the request proceeds per `on_error`.',
						'**enforce** — see the table below. Responses the SDK generates or annotates carry `X-Fencepost-Request-Id`. In monitor mode (local or server-side) nothing is ever enforced.',
						'**report** — sampled events (1-in-10 allows, every non-allow) are batched to `POST /v1/events` in the background: flushed every 5 seconds or at 50 events. See [Events and privacy](#events-and-privacy).',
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
						'One allow in ten is kept (`allow_sample_rate`, default 10) with `sample_rate` set to that N; every non-allow is kept with `sample_rate: 1`. Unlike the Node and Go SDKs, a flagged allow is sampled like any other allow.',
						'The decision API reduces `ip` to its /24 or /48 prefix and `ua` to a hash before anything is stored, and pins the row to the license’s site. Details in [Privacy & data](/docs/privacy#event-rows).'
					]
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
