import type { DocPage } from '../types';

// Snippets and tables below are verbatim copies of packages/sdk-go/README.md;
// docs.test.ts fails when they drift from the README.

export const GO_INSTALL = `go get github.com/fencepost-dev/fencepost/packages/sdk-go`;

export const GO_USAGE = `fp := fencepost.New(fencepost.Config{Key: os.Getenv("FENCEPOST_KEY"), Mode: "monitor",
	Routes: []string{"/blog/:path*"}})
defer fp.Close()

http.ListenAndServe(":8080", fp.Middleware(mux))`;

export const GO_DECIDE = `d := fp.Decide(r)         // never panics; waits at most 25 ms for the API
if fp.Apply(w, r, d) {    // writes 403/429/challenge, or waits out a tarpit
	return                // and sets headers, then returns false
}
next.ServeHTTP(w, r)`;

export const GO_DECISION = {
	head: ['`Decision` field', 'meaning'],
	rows: [
		['`Verdict`', '`allow` | `limit` | `cache` | `tarpit` | `block`'],
		[
			'`RequestID`',
			'ulid-like id, sent to the API as `rid` and echoed in `X-Fencepost-Request-Id`'
		],
		[
			'`Mode`',
			"effective mode: the decision API's, else the configured one (`monitor` never enforces; `off` when switched off)"
		],
		['`Enforced`', 'whether `Plan` reflects enforcement'],
		['`Source`', '`fastpath` | `cache` | `api` | `error` | `noop` | `bypass` | `off`'],
		['`Plan`', '`{Kind: pass|respond, Headers, Status, Body, Delay}`'],
		['`Flagged`', 'set when `OnError: "allow-flagged"` kicked in'],
		[
			'`Charged`',
			'pay-per-crawl (beta): `nil` unless a charge decision, `true` for a charged allow'
		],
		['`Score`, `Family`, `Verified`, `TTL`, `Reason`', 'as returned by the API']
	]
};

export const GO_EXAMPLE = `FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 \\
  go run ./examples/basic -addr :8080 -trusted-proxies loopback
curl -A 'GPTBot/1.1' -H 'X-Forwarded-For: 203.0.113.9' localhost:8080/blog/hello`;

export const GO_CONFIG = {
	head: ['field', 'default', 'description'],
	rows: [
		['`Key`', '—', 'Fencepost secret key. If it is missing, the SDK warns once and does nothing.'],
		['`APIURL`', '`$FENCEPOST_API_URL` or `https://api.fencepost.dev`', 'API base URL.'],
		['`Site`', '—', 'Site identifier sent with decide and event calls.'],
		[
			'`Mode`',
			'`"monitor"`',
			'`"monitor"` (record only, never interrupt) or `"enforce"` (act on verdicts) is the default for decisions that carry no mode of their own (fast-path, fail-open): whenever the decision API returns a mode, the route rule\'s mode set in the dashboard, the SDK follows it. `"off"` is the kill switch: the SDK does nothing, with no API calls, no events and no headers. Any other value means `"monitor"`.'
		],
		[
			'`Routes`',
			'all',
			'Route patterns. Requests that match none pass with **no** processing. Matched case-insensitively against the normalised path (`/%62log/x`, `//blog//x` and `/a/../blog/x` are `/blog/x`).'
		],
		[
			'`OnError`',
			'`"allow"`',
			'What to do when decide times out or fails: `"allow"`, or `"allow-flagged"`, which adds `X-Fencepost-Flagged: 1`.'
		],
		['`TarpitDelay`', '`2s`', 'Tarpit delay, capped at 5 s.'],
		[
			'`TrustedProxies`',
			'`nil`',
			'Proxies whose `X-Forwarded-For` entries are believed: CIDRs, addresses, `"loopback"`, `"private"`, or a platform (`"cloudflare"`, `"vercel"`, `"fly"`, `"netlify"`). See [Client IP and proxies](#client-ip-and-proxies).'
		],
		[
			'`TrustProxy`',
			'`false`',
			'Legacy shorthand for `TrustedProxies: []string{"loopback", "private"}` (walked from the right; it no longer takes the leftmost entry); ignored when `TrustedProxies` is set.'
		],
		[
			'`MaxCacheEntries`',
			'`10000`',
			'Upper bound on the verdict LRU (keyed by `ip`, `ua`, method and normalised path).'
		],
		[
			'`ReadyTimeout`',
			'`500ms`',
			'How long the first requests after `New` wait for the boot license.'
		],
		['`FlushInterval`', '`5s`', 'Event batch flush interval.'],
		['`LicenseRefresh`', '`6h`', 'License refresh interval.'],
		[
			'`LicenseRetry`',
			'`5s`',
			'First retry delay while no license was obtained yet; doubles per try, at most 5 min apart, ±20 %.'
		],
		[
			'`DisableKeepAlive`',
			'`false`',
			'Switch off the idle keep-alive (README "Keep-alive (idle sites)").'
		],
		['`KeepAliveInterval`', '`5m`', 'Interval of the idle keep-alive.'],
		['`HTTPClient`', 'pooled client', 'Client for API calls. Each call carries its own deadline.'],
		['`Logf`', '`log.Printf`', 'Where warnings go.']
	]
};

export const GO_ROUTES = `/blog            exact
/blog/:slug      one segment
/blog/:path*     zero or more segments (also matches /blog)
/docs/:rest+     one or more segments
/docs/*          one or more segments
/api/*/items     '*' mid-pattern = exactly one segment`;

export const GO_EVENTS = {
	head: ['field', 'content'],
	rows: [
		['`rid`', 'request id (also sent as `X-Fencepost-Request-Id`)'],
		['`ts`', 'epoch milliseconds'],
		['`site`', '`Config.Site`, when set'],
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

export const GO_PAYCRAWL = {
	head: ['decision', 'enforce', 'monitor'],
	rows: [
		[
			'`block` + `status: 402`',
			"respond 402 with the allowlisted `headers` (`crawler-price`, `crawler-error`) and decide's `body`, plus `X-Fencepost-Request-Id`",
			'pass, nothing added'
		],
		[
			'`allow` + `charged: true`',
			'pass and add the allowlisted `headers` (`crawler-charged`) to the response (`Plan.Headers`, set by `Apply`)',
			'pass, nothing added'
		]
	]
};

export const go: DocPage = {
	slug: 'go',
	title: 'Go (net/http)',
	group: 'Install',
	lead: '`net/http` middleware for Go 1.23+, standard library only. It plugs into chi, gorilla/mux and anything else built on `net/http`.',
	sources: [
		'packages/sdk-go/README.md',
		'packages/sdk-go/fencepost.go',
		'packages/sdk-go/events.go'
	],
	sections: [
		{
			heading: 'Install',
			blocks: [{ type: 'code', lang: 'sh', code: GO_INSTALL }]
		},
		{
			heading: 'Add the middleware',
			id: 'usage',
			blocks: [
				{ type: 'code', lang: 'go', code: GO_USAGE },
				{
					type: 'p',
					text: '`Middleware` has the standard `func(http.Handler) http.Handler` shape, so it plugs straight into chi (`r.Use(fp.Middleware)`), gorilla/mux, and anything else built on `net/http`.'
				},
				{
					type: 'note',
					text: 'Start with `Mode: "monitor"`, then flip routes to enforce in the dashboard once you trust the verdicts, with no redeploy: the decision API’s mode always wins over `Mode`. See [Getting started](/docs/getting-started#enforce).'
				}
			]
		},
		{
			heading: 'Decision only',
			blocks: [
				{
					type: 'p',
					text: 'If your framework wants the decision but not the enforcement, call `Decide` and `Apply` yourself. `Decide` reports a tarpit as `d.Plan.Delay` and does not sleep; `Apply` does the waiting. `Middleware` is `Decide` followed by `Apply`.'
				},
				{ type: 'code', lang: 'go', code: GO_DECIDE },
				{ type: 'table', ...GO_DECISION },
				{
					type: 'p',
					text: 'A runnable server lives in `packages/sdk-go/examples/basic`:'
				},
				{ type: 'code', lang: 'sh', code: GO_EXAMPLE }
			]
		},
		{
			heading: 'Configuration',
			blocks: [
				{ type: 'table', ...GO_CONFIG },
				{
					type: 'p',
					text: 'The dashboard’s per-route mode is the source of truth: whenever a decision from the API carries a mode (the matched route rule’s, or the site default), the SDK follows it, and `Mode` only applies to decisions without one — fast-path verdicts and fail-open decisions. This is the same rule as the Node and Python SDKs.'
				},
				{
					type: 'note',
					text: 'Emergency switch: wire `Mode` to an env var (`Mode: os.Getenv("FENCEPOST_MODE")`, where unset means `"monitor"`), then set `FENCEPOST_MODE=off` and restart. `Middleware` then returns `next` itself: no license goroutine, no decide calls, no events, no headers.'
				}
			]
		},
		{
			heading: 'Client IP and proxies',
			blocks: [
				{
					type: 'p',
					text: '`TrustedProxies` lists the proxies whose `X-Forwarded-For` entries are believed: CIDRs or addresses, `loopback`, `private`, or a platform whose client-IP header is authoritative (`cloudflare` → `CF-Connecting-IP`, `vercel` → `X-Vercel-Forwarded-For`, `fly` → `Fly-Client-IP`, `netlify` → `X-Nf-Client-Connection-Ip`). A peer (`r.RemoteAddr`) outside the trusted ranges is the client; otherwise `X-Forwarded-For` is walked from the right and the first untrusted address wins. Exact rules, presets and the shared test vectors: [Proxies and forwarded headers](/docs/connectivity#proxies).'
				},
				{
					type: 'code',
					lang: 'go',
					code: `TrustedProxies: []string{"loopback"}           // nginx on the same host
TrustedProxies: []string{"private"}            // a load balancer in your VPC
TrustedProxies: []string{"cloudflare"}         // origin only reachable via Cloudflare
TrustedProxies: []string{"fly", "private"}
TrustedProxies: []string{}                     // trust nothing: always r.RemoteAddr`
				},
				{
					type: 'note',
					tone: 'warn',
					text: 'Unset (`nil`, the default): the socket peer only, no header is read. **Changed:** the legacy `TrustProxy: true` now means `loopback` + `private` walked from the right; it used to take the leftmost `X-Forwarded-For` entry, which any client can set. Platform headers count only from the platform’s published ranges, through a trusted proxy, or when there is no socket address. The SDK logs one warning through `Logf` when a request carries `X-Forwarded-For` and `TrustedProxies` is nil. An empty non-nil slice trusts nothing.'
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
				{ type: 'p', text: 'Each event row holds exactly these fields:' },
				{ type: 'table', ...GO_EVENTS },
				{
					type: 'note',
					tone: 'warn',
					text: '**Referer and sampling** follow the same rules as the Node and Python SDKs: only the host of a cross-site `Referer` is kept, and a sampled allow carries `sample_rate: 10` so counts stay weighted. See [Privacy & data](/docs/privacy#sampling).'
				},
				{
					type: 'p',
					text: 'One plain allow in ten is kept; every non-allow, every flagged allow and every charged allow is kept. The decision API reduces `ip` to its /24 or /48 prefix and `ua` to a hash before anything is stored, and pins the row to the license’s site. Details in [Privacy & data](/docs/privacy#event-rows).'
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
				{ type: 'table', ...GO_PAYCRAWL },
				{
					type: 'note',
					tone: 'warn',
					text: 'Only safe entries of decide’s `headers` map are applied: names matching `^crawler-[a-z0-9-]{1,48}$` (case-insensitive), values of at most 256 printable ASCII characters (no CR, LF or NUL), at most 8 entries — `Set-Cookie`, `Location`, `Content-Type` and anything else are dropped. Decide’s `body` is used when it is at most 2048 bytes (UTF-8), with the request id appended; otherwise the default text. A charge decision is never cached. The name pattern is exported as `DecideHeaderNamePattern`.'
				}
			]
		},
		{
			heading: 'Fail-open guarantees',
			blocks: [
				{
					type: 'list',
					items: [
						'`Decide`, `Apply` and the SDK part of `Middleware` run under `recover()`: any internal panic or error turns into an allow. Panics raised by **your** handler are not swallowed.',
						'Background goroutines (license refresh, event flushing) recover too, so they can never crash the process.',
						'Event reporting is fire-and-forget; a full queue drops events rather than blocking a request.',
						'License problems (402, expiry, unreachable API) degrade to a pass-through no-op with an hourly warning.',
						'Requests outside `Routes` pass with zero processing. `Close()` is idempotent; a closed client passes everything.'
					]
				}
			]
		}
	]
};
