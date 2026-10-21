import type { DocPage } from '../types';

// Snippets and tables below are verbatim copies of packages/sdk-node/README.md;
// docs.test.ts fails when they drift from the README.

export const NEXT_INSTALL = `pnpm add @fencepost/node   # or npm / yarn`;

export const NEXT_MIDDLEWARE = `// middleware.ts
import { fencepost } from "@fencepost/node/next";

export default fencepost({
  key: process.env.FENCEPOST_KEY,
  mode: "monitor", // flip routes to enforce in the dashboard, no redeploy
  routes: ["/blog/:path*"],
  onError: "allow",
  trustedProxies: ["vercel"], // see "Client IP and proxies"
});

export const config = { matcher: ["/((?!_next|static).*)"] };`;

export const NODE_CORE = `import { createFencepost } from "@fencepost/node";

const fp = createFencepost({
  key: process.env.FENCEPOST_KEY,
  mode: "enforce",
  routes: ["/blog/:path*", "/docs/*"],
  onError: "allow",
});

// e.g. in an http/express/fastify handler:
const decision = await fp.handle({
  ip: req.socket.remoteAddress, // the peer; see "Client IP and proxies"
  method: req.method,
  path: req.url,
  headers: req.headers,
});

if (decision.plan.kind === "respond") {
  res.writeHead(decision.plan.status ?? 403, decision.plan.headers);
  res.end(decision.plan.body);
} else {
  for (const [k, v] of Object.entries(decision.plan.headers)) res.setHeader(k, v);
  next(); // pass through (any tarpit delay was already awaited)
}

// on shutdown:
fp.close();`;

export const ROUTE_PATTERNS = `/blog            exact
/blog/:slug      one segment
/blog/:path*     zero or more segments (also matches /blog)
/docs/:rest+     one or more segments
/docs/*          one or more segments
/api/*/items     '*' mid-pattern = exactly one segment`;

export const NODE_CONFIG = {
	head: ['option', 'default', 'description'],
	rows: [
		['`key`', '—', 'Fencepost secret key. Missing ⇒ warn once and no-op.'],
		['`apiUrl`', '`$FENCEPOST_API_URL` or `https://api.fencepost.dev`', 'API base URL.'],
		['`site`', '—', 'Site identifier sent with decide/event calls.'],
		[
			'`mode`',
			'`"monitor"`',
			'`"monitor"` (record only, never interrupt) or `"enforce"` (act on verdicts) is the default for decisions that carry no mode of their own (fast-path, fail-open): whenever the decision API returns a mode, the route rule\'s mode set in the dashboard, the SDK follows it. `"off"` is the kill switch: the SDK does nothing, with no API calls, no events and no headers. Any other value means `"monitor"`.'
		],
		[
			'`routes`',
			'all',
			'Route patterns; non-matching requests are allowed with **no** processing. Matched case-insensitively against the normalised path (`/%62log/x`, `//blog//x` and `/a/../blog/x` are `/blog/x`).'
		],
		[
			'`onError`',
			'`"allow"`',
			'On decide timeout/error: `"allow"` or `"allow-flagged"` (adds `X-Fencepost-Flagged: 1`).'
		],
		[
			'`cachePath`',
			'—',
			'Optional file path to persist the license/tables cache (written owner-only, `0600`, via a temp file and rename: it holds the license JWT).'
		],
		['`tarpitMs`', '`2000`', 'Tarpit delay, capped at 5000 ms.'],
		[
			'`maxCacheEntries`',
			'`10000`',
			'Bound of the verdict LRU cache (keyed by `ip`, `ua`, method and normalised path).'
		],
		[
			'`exposeTrafficClass`',
			'`false`',
			'Bot-free analytics: put a coarse `human` / `automated` flag on pass decisions (`decision.trafficClass`, `x-fencepost-traffic` header). See [Bot-free analytics](#bot-free-analytics-opt-in).'
		],
		[
			'`trustedProxies`',
			'unset (socket address only; Next.js: Vercel/Netlify detected)',
			'Proxies whose `x-forwarded-for` entries are believed: CIDRs, addresses, `"loopback"`, `"private"`, or a platform (`"cloudflare"`, `"vercel"`, `"fly"`, `"netlify"`). See [Client IP and proxies](#client-ip-and-proxies).'
		],
		[
			'`keepAlive`',
			'auto',
			'Idle keep-alive (README "Keep-alive (idle sites)"): on in a long-lived Node.js process, off in edge runtimes, Cloudflare Workers and serverless functions. `true` forces it on, `false` switches it off.'
		],
		[
			'`onDecision`',
			'—',
			'`(decision, context) => void`, called after every decision (bypassed, no-op and kill-switch ones too) with the request facts it was made from. See [Status and the decision hook](#status-and-the-decision-hook).'
		]
	]
};

export const NODE_DECISION = {
	head: ['field', 'meaning'],
	rows: [
		['`verdict`', '`allow` | `limit` | `cache` | `tarpit` | `block`'],
		['`requestId`', 'ulid-like id, also sent to the API and echoed in `X-Fencepost-Request-Id`'],
		[
			'`mode`',
			"effective mode: the decision API's, else the configured one (`monitor` never enforces; `off` when switched off)"
		],
		['`enforced`', 'whether `plan` reflects enforcement'],
		['`source`', '`fastpath` | `cache` | `api` | `error` | `noop` | `bypass` | `off`'],
		['`plan`', '`{ kind: "pass" | "respond", headers, status?, body?, delayMs? }`'],
		['`flagged`', 'set when `onError: "allow-flagged"` kicked in'],
		['`charged`', 'pay-per-crawl (beta): set on charge decisions only, `true` for a charged allow']
	]
};

export const NODE_EVENTS = {
	head: ['field', 'content'],
	rows: [
		['`rid`', 'request id (also sent as `X-Fencepost-Request-Id`)'],
		['`ts`', 'epoch milliseconds'],
		['`site`', 'the `site` option, when set'],
		['`ip`, `ua`', 'client IP and User-Agent, as extracted (behaviour 1)'],
		['`path`, `method`', 'request path and method'],
		['`verdict`, `source`, `mode`, `family`, `verified`, `score`, `flagged`', 'from the decision'],
		[
			'`charged`',
			'pay-per-crawl (beta) decisions only: `true` for a charged allow, `false` otherwise'
		],
		['`referer_host`', 'host of a cross-site `Referer`, or `""`'],
		['`sample_rate`', 'requests this row stands for: `10` for a sampled allow, `1` otherwise']
	]
};

export const NODE_PAYCRAWL = {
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

export const nextjs: DocPage = {
	slug: 'nextjs',
	title: 'Next.js',
	group: 'Install',
	lead: 'The `@fencepost/node` SDK ships a Next.js middleware wrapper. Zero runtime dependencies, Node 18+, ESM and CJS.',
	sources: ['packages/sdk-node/README.md'],
	sections: [
		{
			heading: 'Install',
			blocks: [{ type: 'code', lang: 'sh', code: NEXT_INSTALL }]
		},
		{
			heading: 'Add the middleware',
			blocks: [
				{ type: 'code', lang: 'ts', code: NEXT_MIDDLEWARE, title: 'middleware.ts' },
				{
					type: 'p',
					text: '`next` is only needed as your app’s own dependency — the wrapper is typed against a minimal structural interface and the package compiles without it.'
				},
				{
					type: 'note',
					text: 'Keep `FENCEPOST_KEY` server-side. Deploy with `mode: "monitor"`, then flip routes to enforce in the dashboard once you trust the verdicts, with no redeploy — see [Getting started](/docs/getting-started#enforce).'
				}
			]
		},
		{
			heading: 'Configuration',
			blocks: [
				{ type: 'table', ...NODE_CONFIG },
				{
					type: 'p',
					text: 'The dashboard’s per-route mode is the source of truth: whenever a decision from the API carries a mode (the matched route rule’s, or the site default), the SDK follows it, and `mode` only applies to decisions without one — fast-path verdicts, cached verdicts without a mode, fail-open decisions.'
				},
				{
					type: 'note',
					text: 'Emergency switch: `mode: "off"` takes Fencepost out of the path entirely — no license fetch, no decide calls, no events, no headers. Wire it to an env var (`mode: process.env.FENCEPOST_MODE === "off" ? "off" : "monitor"`), then set `FENCEPOST_MODE=off` and redeploy or restart.'
				},
				{
					type: 'p',
					text: 'All intelligence — tables, weights, policy — comes from the server against a license JWT. The SDK holds no detection logic of its own.'
				}
			]
		},
		{
			heading: 'Client IP and proxies',
			blocks: [
				{
					type: 'p',
					text: '`trustedProxies` lists the proxies whose `X-Forwarded-For` entries are believed: CIDRs or addresses, `loopback`, `private`, or a platform whose client-IP header is authoritative (`cloudflare` → `CF-Connecting-IP`, `vercel` → `X-Vercel-Forwarded-For`, `fly` → `Fly-Client-IP`, `netlify` → `X-Nf-Client-Connection-Ip`). A peer (the `ip` passed to `handle`) outside the trusted ranges is the client; otherwise `X-Forwarded-For` is walked from the right and the first untrusted address wins. Platform headers count only from the platform’s published ranges, through a trusted proxy, or when there is no socket address. Exact rules, presets and the shared test vectors: [Proxies and forwarded headers](/docs/connectivity#proxies).'
				},
				{
					type: 'code',
					lang: 'ts',
					code: `trustedProxies: ["loopback"]            // nginx on the same host
trustedProxies: ["private"]             // a load balancer in your VPC
trustedProxies: ["cloudflare"]          // origin only reachable via Cloudflare
trustedProxies: ["vercel"]              // Next.js on Vercel
trustedProxies: []                      // trust nothing: always the peer`
				},
				{
					type: 'note',
					tone: 'warn',
					text: '**Changed default.** Unset, the client IP is the socket address only (the `ip` you pass) and no header is read; the SDK warns once per instance when a request carries `x-forwarded-for`. Next.js middleware has no socket address, so `fencepost()` from `@fencepost/node/next` picks the platform preset itself on Vercel (`VERCEL=1`) and Netlify (`NETLIFY=true` or its edge runtime) and otherwise warns once and sends **no client IP** until you set `trustedProxies` (e.g. `["loopback"]` behind a reverse proxy on the same host). Before, the leftmost `x-forwarded-for` entry was used, which any client can set. With `trustedProxies` and no socket the walk starts at the rightmost entry; `[]` trusts nothing.'
				}
			]
		},
		{
			heading: 'Route patterns',
			blocks: [
				{ type: 'code', lang: 'text', code: ROUTE_PATTERNS },
				{ type: 'p', text: 'Requests outside `routes` are passed through with zero processing.' }
			]
		},
		{
			heading: 'Core API (any Node server)',
			blocks: [
				{
					type: 'p',
					text: 'Outside Next.js, create an instance and call `handle()` from your own request handler.'
				},
				{ type: 'code', lang: 'ts', code: NODE_CORE }
			]
		},
		{
			heading: 'Decision shape',
			blocks: [
				{ type: 'p', text: '`handle()` resolves (never rejects) with:' },
				{ type: 'table', ...NODE_DECISION }
			]
		},
		{
			heading: 'Status and the decision hook',
			blocks: [
				{
					type: 'p',
					text: '`fp.status()` (also on the Next.js middleware function) returns a snapshot of what the SDK knows, for a status page or a log line, and never throws: `license.state` (`off`, `no-key`, `loading`, `ok`, `payment-required`, `rejected`, `unreachable`, `expired`) with the safe JWT claims and the last error, `tablesVersion`, `policySnapshot`, the `decide` counters (`calls`, `errors`, `timeouts`, `lastLatencyMs`, `lastError`), the `events` counters (`queued`, `recorded`, `sent`, `batches`, `failed`, `dropped`), `decisions` by source and `lastError`.'
				},
				{
					type: 'p',
					text: '`onDecision(decision, context)` runs after every `handle()`, bypassed routes, no-key no-ops and the kill switch included, with `context` = `{ path, method, ip, ua, latencyMs, decideLatencyMs? }`. It is not awaited and anything it throws is swallowed. The [install testbed](/docs/getting-started#testbed) is built on these two.'
				}
			]
		},
		{
			heading: 'What the SDK does',
			blocks: [
				{
					type: 'list',
					ordered: true,
					items: [
						'**extract** — ip (see [Client IP and proxies](#client-ip-and-proxies)), ua, selected headers in order (`accept`, `accept-language`, `accept-encoding`, `referer`, `sec-fetch-*`, the Web Bot Auth `signature*` headers and the pay-per-crawl `crawler-max-price` / `crawler-exact-price`), path, method, and the fencepost token (`X-Fencepost-Token` header or `_fencepost` cookie) if present.',
						'**fast-path** — UA+IP checked against cached operator/search-engine tables. A confident match (UA token **and** IP inside the family’s published ranges, or a raw-tool UA like `python-requests`/`curl`/`Go-http-client`/`Scrapy`) returns a verdict locally with no network call. When in doubt it falls through to the API.',
						'**decide** — `POST /v1/decide` with a **hard 25 ms timeout**. Verdicts are cached per `ip`, `ua`, method and normalised path for `ttl` seconds in a bounded LRU (max 10k entries); a `ttl` of 0 and every pay-per-crawl decision are never cached. On timeout or error the configured `onError` applies.',
						'**enforce** — `allow`: pass · `limit`: 429 + `Retry-After` · `cache`: pass with `X-Fencepost-Cache-Hint` · `tarpit`: delay ≤ 5 s then pass · `block`: 403 (or policy-provided status) with a short plain-text body including the request id. When the effective mode is `monitor` the SDK never enforces.',
						'**report** — sampled async events to `POST /v1/events`, flushed every 5 s or at 50 events. 1-in-10 sample for plain allows; every non-allow and every flagged allow is reported. See [Events and privacy](#events-and-privacy).',
						'**refresh-license** — on boot and every 6 h, `GET /v1/license` returns a JWT and tables version. A 402 turns the SDK into a no-op (warned once per hour). If the API is unreachable, the cached JWT and tables keep working until JWT expiry (24 h), then the SDK no-ops. While no license was obtained at all, the fetch is retried every 30 s.'
					]
				}
			]
		},
		{
			heading: 'Events and privacy',
			blocks: [
				{ type: 'p', text: 'Each event row holds exactly these fields:' },
				{ type: 'table', ...NODE_EVENTS },
				{
					type: 'list',
					items: [
						'`referer_host` is only the host of an `http(s)` Referer — lowercased, no port, no leading `www.` — and `""` when the Referer points at the request’s own host. The path and query of the Referer never go into an event.',
						'One plain allow in ten is kept with `sample_rate: 10`; every non-allow, every flagged allow and every charged allow is kept with `sample_rate: 1`.',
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
				{ type: 'table', ...NODE_PAYCRAWL },
				{
					type: 'note',
					tone: 'warn',
					text: 'Only safe entries of decide’s `headers` map are applied: names matching `^crawler-[a-z0-9-]{1,48}$` (case-insensitive), values of at most 256 printable ASCII characters (no CR, LF or NUL), at most 8 entries — `Set-Cookie`, `Location`, `Content-Type` and anything else are dropped. Decide’s `body` is used when it is at most 2048 bytes (UTF-8), with the request id appended; otherwise the default text. A charge decision is never cached. With the Next.js wrapper a charged allow continues as `NextResponse.next()` with `crawler-charged` set.'
				}
			]
		},
		{
			heading: 'Bot-free analytics (opt-in)',
			id: 'bot-free-analytics-opt-in',
			blocks: [
				{
					type: 'p',
					text: 'Off by default. With `exposeTrafficClass: true` every pass decision carries a coarse `trafficClass` (`human` / `automated`), also sent as the `x-fencepost-traffic` header, and `analyticsSnippet(decision)` prints it for your analytics tag. Setup for GA4 and Plausible, and the comparison that needs no SDK change at all: the [bot-free analytics guide](/resources/bot-free-analytics).'
				}
			]
		},
		{
			heading: 'Fail-open guarantees',
			blocks: [
				{
					type: 'list',
					items: [
						'`handle()` **never rejects**; every internal failure resolves to an allow.',
						'Event reporting is fire-and-forget and never blocks or throws.',
						'License problems (402, expiry, unreachable API) degrade to a pass-through no-op with an hourly warning — your site stays up, unfiltered.',
						'Requests outside `routes` are passed through with zero processing.'
					]
				}
			]
		}
	]
};
