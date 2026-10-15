import type { DocPage } from '../types';

// Verbatim from packages/sdk-node/templates/cloudflare-worker/README.md;
// docs.test.ts fails when they drift.

export const WRANGLER_TOML = `name = "my-site-fencepost"
main = "src/index.ts"
compatibility_date = "2025-01-01"

[vars]
FENCEPOST_API_URL = "https://api.fencepost.dev"
FENCEPOST_MODE = "monitor"          # switch to "enforce" when ready
# FENCEPOST_ONERROR = "allow"       # or "allow-flagged"
# FENCEPOST_ROUTES = "/blog/*,/docs/:path*"
# FENCEPOST_SITE = "example.com"`;

export const WRANGLER_SECRET = `wrangler secret put FENCEPOST_KEY`;
export const WRANGLER_DEPLOY = `wrangler deploy`;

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
			'allow → pass · limit → 429 + Retry-After · cache → pass + `X-Fencepost-Cache-Hint` · tarpit → delay ≤ 5 s then pass · block → 403 (or policy status). In `monitor` mode: never enforce, record only'
		],
		[
			'report',
			'batched events to `POST /v1/events` via `ctx.waitUntil` — 1-in-10 sample for allows, every non-allow; fire-and-forget'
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
			heading: 'Behaviour',
			blocks: [
				{ type: 'table', ...WORKER_BEHAVIOUR },
				{
					type: 'note',
					tone: 'warn',
					text: '**Not yet:** the template’s events carry no `referer_host` and no `sample_rate`, unlike the Node and Python SDKs. Visits from AI assistants are not counted for a Worker site, and its sampled allows count once instead of ten times. See [Privacy & data](/docs/privacy#sampling).'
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
