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
		['`Mode`', 'effective mode (`monitor` never enforces)'],
		['`Enforced`', 'whether `Plan` reflects enforcement'],
		['`Source`', '`fastpath` | `cache` | `api` | `error` | `noop` | `bypass`'],
		['`Plan`', '`{Kind: pass|respond, Headers, Status, Body, Delay}`'],
		['`Flagged`', 'set when `OnError: "allow-flagged"` kicked in'],
		['`Score`, `Family`, `Verified`, `TTL`, `Reason`', 'as returned by the API']
	]
};

export const GO_EXAMPLE = `FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 \\
  go run ./examples/basic -addr :8080 -trust-proxy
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
			'`"monitor"` records but never enforces. `"enforce"` acts on verdicts. The server can relax a decision to monitor, but it can never escalate a local monitor.'
		],
		['`Routes`', 'all', 'Route patterns. Requests that match none pass with **no** processing.'],
		[
			'`OnError`',
			'`"allow"`',
			'What to do when decide times out or fails: `"allow"`, or `"allow-flagged"`, which adds `X-Fencepost-Flagged: 1`.'
		],
		['`TarpitDelay`', '`2s`', 'Tarpit delay, capped at 5 s.'],
		[
			'`TrustProxy`',
			'`false`',
			'Take the client IP from the leftmost `X-Forwarded-For` entry (see below).'
		],
		['`MaxCacheEntries`', '`10000`', 'Upper bound on the per-`ip+ua` verdict LRU.'],
		[
			'`ReadyTimeout`',
			'`500ms`',
			'How long the first requests after `New` wait for the boot license.'
		],
		['`FlushInterval`', '`5s`', 'Event batch flush interval.'],
		['`LicenseRefresh`', '`6h`', 'License refresh interval.'],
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
		['`referer_host`', 'host of a cross-site `Referer`, or `""`'],
		['`sample_rate`', 'requests this row stands for: `10` for a sampled allow, `1` otherwise']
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
					text: 'Start with `Mode: "monitor"`: verdicts are recorded and nothing is enforced. See [Getting started](/docs/getting-started).'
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
					type: 'note',
					tone: 'warn',
					text: 'The client IP is the socket peer (`r.RemoteAddr`) by default. Set `TrustProxy: true` only behind a proxy you control that sets `X-Forwarded-For`: any client can write that header, and trusting it lets anyone claim an IP inside a crawler’s published ranges. (The Python SDK trusts `X-Forwarded-For` by default; the Go SDK deliberately does not.)'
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
					text: 'One plain allow in ten is kept; every non-allow and every flagged allow is kept. The decision API reduces `ip` to its /24 or /48 prefix and `ua` to a hash before anything is stored, and pins the row to the license’s site. Details in [Privacy & data](/docs/privacy#event-rows).'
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
