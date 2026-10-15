import type { DocPage } from '../types';

// Verbatim from packages/sdk-node/templates/cloudflare-worker/README.md;
// docs.test.ts fails when they drift.

export const WRANGLER_TOML = `name = "my-site-fencepost"
main = "src/index.ts"
compatibility_date = "2025-01-01"

[vars]
FENCEPOST_API_URL = "https://api.fencepost.dev"
FENCEPOST_MODE = "monitor"          # default for decisions without a mode; "off" = kill switch
# FENCEPOST_ONERROR = "allow"       # or "allow-flagged"
# FENCEPOST_ROUTES = "/blog/*,/docs/:path*"
# FENCEPOST_SITE = "example.com"`;

export const WRANGLER_SECRET = `wrangler secret put FENCEPOST_KEY`;
export const WRANGLER_DEPLOY = `wrangler deploy`;

export const WORKER_MODE = {
	head: ['value', 'behaviour'],
	rows: [
		[
			'`monitor` (default)',
			'Record only, never interrupt — for decisions that carry no mode of their own.'
		],
		['`enforce`', 'Act on verdicts — for decisions that carry no mode of their own.'],
		[
			'`off`',
			'Kill switch: every request is forwarded untouched. No API calls, no events, no headers.'
		]
	]
};

export const WORKER_BEHAVIOUR = {
	head: ['Behaviour', 'Implementation'],
	rows: [
		[
			'extract',
			'ip (`cf-connecting-ip`), ua, selected headers in order, path, method, fencepost token/cookie'
		],
		[
			'fast-path',
			'raw-tool UAs (curl, python-requests, Go-http-client, Scrapy, ...) decided locally from the license policy snapshot; everything else asks the API'
		],
		['decide', '`POST /v1/decide`, hard 25 ms timeout; on timeout/error: allow (fail-open)'],
		[
			'enforce',
			"allow → pass · limit → 429 + Retry-After · cache → pass + `X-Fencepost-Cache-Hint` · tarpit → delay ≤ 5 s then pass · block → 403 (or policy status). In `monitor` mode (the decision's, or `FENCEPOST_MODE` when it has none): never enforce, record only"
		],
		[
			'report',
			'batched events (`{"events":[…]}`, flushed at 50 rows or after 5 s) to `POST /v1/events` via `ctx.waitUntil`, fire-and-forget. Sampling: 1 in 10 plain allows, kept with `sample_rate: 10`; every non-allow and every flagged allow (`FENCEPOST_ONERROR = "allow-flagged"`) with `sample_rate: 1`. Each row carries `verified` (the decision\'s flag, `false` when absent) and `referer_host`: only the host of a **cross-site** Referer (lower-cased, `www.` stripped; `""` when absent, not http(s), or same-site) — never the path, query or full URL'
		],
		[
			'refresh-license',
			'`GET /v1/license` cached per isolate for 6 h; 402 → no-op (warn once/hour); unreachable → cached jwt until expiry (24 h), then no-op'
		]
	]
};

export const cloudflareWorker: DocPage = {
	slug: 'cloudflare-worker',
	title: 'Cloudflare Worker',
	group: 'Install',
	lead: 'A standalone, copy-paste Worker for sites without a code path to change. It is a template, not a published package, and implements the same six behaviours as `@fencepost/node`.',
	sources: ['packages/sdk-node/templates/cloudflare-worker/README.md'],
	sections: [
		{
			heading: '1. Copy the template',
			id: 'copy',
			blocks: [
				{
					type: 'p',
					text: 'Copy `worker.ts` from `packages/sdk-node/templates/cloudflare-worker/` into your Worker project (e.g. `src/index.ts`).'
				}
			]
		},
		{
			heading: '2. Configure wrangler.toml',
			id: 'configure',
			blocks: [{ type: 'code', lang: 'toml', code: WRANGLER_TOML, title: 'wrangler.toml' }]
		},
		{
			heading: '3. Add your secret key',
			id: 'secret',
			blocks: [{ type: 'code', lang: 'sh', code: WRANGLER_SECRET }]
		},
		{
			heading: '4. Deploy',
			id: 'deploy',
			blocks: [
				{ type: 'code', lang: 'sh', code: WRANGLER_DEPLOY },
				{
					type: 'p',
					text: 'Run the Worker in front of your origin (route it on your zone). Requests the Worker passes through are forwarded with `fetch(request)`.'
				}
			]
		},
		{
			heading: 'Mode',
			blocks: [
				{ type: 'table', ...WORKER_MODE },
				{
					type: 'p',
					text: 'Whenever the decision API returns a mode (the route rule’s mode, or the site default, set in the dashboard), the Worker follows it; `FENCEPOST_MODE` only applies to decisions without one, such as fast-path and fail-open decisions. So you turn on enforcement in the dashboard, with no redeploy. Any other value falls back to `monitor`.'
				},
				{
					type: 'note',
					text: 'Emergency switch: set `FENCEPOST_MODE = "off"` and redeploy to take Fencepost out of the path entirely.'
				}
			]
		},
		{
			heading: 'Behaviour',
			blocks: [
				{ type: 'table', ...WORKER_BEHAVIOUR },
				{
					type: 'note',
					tone: 'warn',
					text: '**Events** carry `verified`, the cross-site `referer_host` (host only) and `sample_rate` (`10` for a sampled allow, `1` otherwise), like the Node and Python SDKs. See [Privacy & data](/docs/privacy#sampling).'
				}
			]
		},
		{
			heading: 'Fail-open guarantee',
			blocks: [
				{
					type: 'p',
					text: 'The Worker never throws on the request path. Any internal failure — license unavailable, decide timeout, malformed response — results in the request being forwarded to your origin untouched.'
				}
			]
		}
	]
};
