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
			'ip (`cf-connecting-ip` only, the `cloudflare` trusted-proxy preset; `X-Forwarded-For` is never read), ua, selected headers in order (including the pay-per-crawl `crawler-max-price` / `crawler-exact-price`), the normalised path (`packages/testdata/paths.json`: `/%62log/x`, `//blog//x` and `/a/../blog/x` are `/blog/x`; signed requests send the exact path), method, fencepost token/cookie. `FENCEPOST_ROUTES` matches the normalised path case-insensitively'
		],
		[
			'fast-path',
			'raw-tool UAs (curl, python-requests, Go-http-client, Scrapy, ...) decided locally from the license policy snapshot; everything else asks the API'
		],
		['decide', '`POST /v1/decide`, hard 25 ms timeout; on timeout/error: allow (fail-open)'],
		[
			'enforce',
			"allow → pass · limit → 429 + Retry-After · cache → pass + `X-Fencepost-Cache-Hint` · tarpit → delay ≤ 5 s then pass · block → 403 (or policy status; a pay-per-crawl 402 carries `crawler-price` and decide's `body`) · a charged allow passes with `crawler-charged`. In `monitor` mode (the decision's, or `FENCEPOST_MODE` when it has none): never enforce, record only"
		],
		[
			'report',
			'batched events (`{"events":[…]}`, flushed at 50 rows or after 5 s) to `POST /v1/events` via `ctx.waitUntil`, fire-and-forget. Sampling: 1 in 10 plain allows, kept with `sample_rate: 10`; every non-allow, every charged allow and every flagged allow (`FENCEPOST_ONERROR = "allow-flagged"`) with `sample_rate: 1`. Charge decisions add `charged` (`true` for a charged allow). Each row carries `verified` (the decision\'s flag, `false` when absent) and `referer_host`: only the host of a **cross-site** Referer (lower-cased, `www.` stripped; `""` when absent, not http(s), or same-site) — never the path, query or full URL'
		],
		[
			'refresh-license',
			'`GET /v1/license` cached per isolate for 6 h, each fetch aborted after 5 s; the first requests of an isolate wait for it at most 500 ms together, then pass through while it carries on; a failed fetch is retried at most every 30 s; 402 → no-op (warn once/hour); unreachable → cached jwt until expiry (24 h), then no-op'
		]
	]
};

export const WORKER_PAYCRAWL = {
	head: ['decision', 'enforce', 'monitor'],
	rows: [
		[
			'`block` + `status: 402`',
			"respond 402 with the allowlisted `headers` (`crawler-price`, `crawler-error`) and decide's `body`, plus `X-Fencepost-Request-Id`",
			'pass, nothing added'
		],
		[
			'`allow` + `charged: true`',
			'forward to the origin and add the allowlisted `headers` (`crawler-charged`) to its response',
			'pass, nothing added'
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
			heading: 'Pay-per-crawl (beta)',
			id: 'pay-per-crawl',
			blocks: [
				{
					type: 'p',
					text: 'When a site’s policy charges verified AI crawlers, the decision API answers with HTTP 402 and a price, and lets a crawler through once it declares it will pay (`crawler-max-price` or `crawler-exact-price`, forwarded in `hdr`). Nothing is settled: “charged” means “would be billed”.'
				},
				{ type: 'table', ...WORKER_PAYCRAWL },
				{
					type: 'note',
					tone: 'warn',
					text: 'Only safe entries of decide’s `headers` map are applied: names matching `^crawler-[a-z0-9-]{1,48}$` (case-insensitive), values of at most 256 printable ASCII characters (no CR, LF or NUL), at most 8 entries — `Set-Cookie`, `Location`, `Content-Type` and anything else are dropped. Decide’s `body` is used when it is at most 2048 bytes (UTF-8), with the request id appended; otherwise the default text. A charge decision is never cached. The Worker keeps no verdict cache, so every charge decision reaches decide.'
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
