import type { DocPage } from '../types';

// Every claim here is lifted from the code named next to it. Keep the file
// references current when the behaviour moves; docs.test.ts checks the
// verbatim snippets and the troubleshooting coverage.

// Verbatim from services/decide/README.md (Run → quick round trip); checked in docs.test.ts.
export const DECIDE_ROUND_TRIP = `./bin/decide &
JWT=$(curl -s -H "Authorization: Bearer fp_test_dev" localhost:8080/v1/license | jq -r .jwt)
curl -s -H "Authorization: Bearer $JWT" localhost:8080/v1/decide -d '{
  "site":"site_dev","rid":"01J...","ip":"20.171.206.9","method":"GET",
  "path":"/blog/x","ua":"GPTBot/1.1","hdr":[["accept","*/*"]],"ja4":null,"tok":null}'
# {"verdict":"block","score":90,"family":"openai:gptbot","verified":true,
#  "ttl":60,"reason":"policy:route:/blog/*:ai_training","status":403,"mode":"enforce"}`;

// services/decide/internal/api/api.go: DecideRequest / DecideResponse.
export const DECIDE_REQUEST = `{
  "site": "site_…",                 // informational; the site comes from the JWT
  "rid": "01J…",                    // your request id, echoed into events
  "ip": "203.0.113.9",
  "method": "GET",
  "path": "/blog/x?ref=a",          // keep the query: Web Bot Auth may sign it
  "ua": "GPTBot/1.2",
  "hdr": [["accept", "*/*"], ["accept-language", "en"]],
  "ja4": null,                      // TLS fingerprint when your edge computes one
  "tok": null,                      // the visitor's _fencepost challenge token
  "authority": "www.example.com",   // optional: the Host your server saw
  "scheme": "https",                // optional, default https
  "h2": "1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p"   // optional
}`;

export const VERIFY_HEALTH = `export FENCEPOST_API_URL=https://api.fencepost.dev   # lab: http://localhost:8100
curl -s "$FENCEPOST_API_URL/healthz"
# {"ok":true}`;

export const VERIFY_LICENSE = `export FENCEPOST_KEY=fp_live_…      # Settings → Keys (or fp_test_dev in dev mode)
curl -s -H "Authorization: Bearer $FENCEPOST_KEY" "$FENCEPOST_API_URL/v1/license"
# {"jwt":"eyJhbGciOiJIUzI1NiIs…","tables":"v2026.10.15"}
#   401 {"error":"invalid key"}               → not an fp_live_/fp_test_ key
#   402 {"error":"subscription inactive"}     → unknown, expired or suspended key
#   503 {"error":"entitlements unavailable"}  → decide cannot reach the control plane
JWT=$(curl -s -H "Authorization: Bearer $FENCEPOST_KEY" "$FENCEPOST_API_URL/v1/license" | jq -r .jwt)`;

export const VERIFY_DECIDE = `curl -s -H "Authorization: Bearer $JWT" "$FENCEPOST_API_URL/v1/decide" -d '{
  "site":"","rid":"verify-1","ip":"203.0.113.9","method":"GET","path":"/",
  "ua":"curl/8.7.1","hdr":[["accept","*/*"]],"ja4":null,"tok":null}'
# {"verdict":"limit","score":…,"family":"unknown","verified":false,"ttl":60,
#  "reason":"policy:default:unverified_automation","status":200,"mode":"monitor"}
# A raw-tool UA scores ≥ 50; in monitor mode status is forced to 200.
# "reason":"error:…" with verdict allow means decide failed open: read its log.`;

export const VERIFY_EVENTS = `curl -s -o /dev/null -w '%{http_code}\\n' \\
  -H "Authorization: Bearer $JWT" -H "Content-Type: application/json" \\
  "$FENCEPOST_API_URL/v1/events" -d '{"events":[{
    "rid":"verify-1","ts":'$(date +%s000)',"path":"/","method":"GET","ip":"203.0.113.9",
    "ua":"curl/8.7.1","family":"unknown","score":55,"verdict":"limit","mode":"monitor",
    "source":"decide","sample_rate":1}]}'
# 202`;

export const VERIFY_TRAFFIC = `# the same row, read back through the control plane (session cookie or mgmt token)
curl -s -H "Authorization: Bearer $FENCEPOST_TOKEN" \\
  "https://<control-plane>/api/v1/sites/<site_id>/events?limit=5" | jq '.demo, .events[0]'
# false            ← a real store answered ("demo": true means no ClickHouse for this region)
# {"route":"/", "verdict":"limit", "family":"unknown", …}`;

export const connectivity: DocPage = {
	slug: 'connectivity',
	title: 'Connectivity & API',
	group: 'Reference',
	lead: 'What talks to what, the decision API on the wire, what every part needs to reach, the timeouts and caches between them, and how to tell which hop is broken.',
	sources: [
		'packages/testdata/client-ip.json',
		'services/decide/README.md',
		'services/decide/internal/api/api.go',
		'services/decide/internal/license/license.go',
		'services/decide/internal/policy/policy.go',
		'services/decide/internal/heartbeat/heartbeat.go',
		'apps/control/src/fencepost_control/services/heartbeat.py',
		'services/decide/internal/events/region.go',
		'services/decide/cmd/decide/main.go',
		'apps/control/README.md',
		'apps/control/src/fencepost_control/config.py',
		'apps/control/src/fencepost_control/main.py',
		'apps/control/src/fencepost_control/middleware.py',
		'apps/control/src/fencepost_control/api/auth.py',
		'apps/control/src/fencepost_control/api/internal.py',
		'apps/control/src/fencepost_control/api/dashboard.py',
		'apps/dashboard/src/lib/api/index.ts',
		'packages/sdk-node/README.md',
		'packages/sdk-python/README.md',
		'packages/sdk-go/README.md',
		'packages/sdk-ruby/README.md',
		'packages/sdk-php/README.md',
		'services/scorer/README.md',
		'sim/README.md'
	],
	sections: [
		{
			heading: 'What talks to what',
			id: 'what-talks-to-what',
			blocks: [
				{
					type: 'p',
					text: 'Fencepost is three deployable services and one browser app around your own servers. Your visitors never touch Fencepost; only your app’s SDK and the dashboard do, and they talk to different services with different credentials.'
				},
				{
					type: 'diagram',
					id: 'connectivity',
					alt: 'Connectivity between a visitor, your app with the SDK, the decision API, the control plane, the dashboard and the stores',
					caption:
						'Solid arrows are server-to-server calls that carry a secret (an SDK key, a license JWT or the internal token). Dashed arrows come from a browser. Ports are the lab’s; in production each service sits behind its own hostname.'
				},
				{ type: 'p', text: 'The same hops in words:' },
				{
					type: 'list',
					items: [
						'**Visitor → your app.** Plain web traffic. Fencepost is not a proxy or a CDN; it sees request metadata, never the request itself ([Privacy & data](/docs/privacy#metadata-only)).',
						'**Your app (SDK) → decide.** Server to server, outbound HTTPS. `GET /v1/license` trades the secret key for a 24 h JWT; `POST /v1/decide`, `GET /v1/tables/{version}` and `POST /v1/events` use the JWT. The key never leaves your server and never reaches a browser.',
						'**decide → control plane.** `GET /internal/v1/entitlements` (key → site, plan, status, region), `GET /internal/v1/policies/{site}` (the compiled policy), `POST /internal/v1/usage` and `POST /internal/v1/heartbeats` (when each site’s SDK last called, about once a minute). Authenticated with `X-Internal-Token`; the secret key being checked travels in the `X-Fencepost-Key` header, never in the URL.',
						'**decide → stores.** Redis for rate counters, behaviour and JA4 state, metering and the read-only reputation keys; ClickHouse and/or a Kafka topic for events, one sink per data region; the scorer consumes the topic, inserts into ClickHouse and writes `fp:rep:*` reputation back into Redis.',
						'**Dashboard SPA → control plane.** From the user’s browser to `PUBLIC_CONTROL_URL`: `/auth/*` for sign-in and sessions, `/api/v1/*` for everything else, with the session cookie and a CSRF token, subject to CORS. The status page also polls `GET /healthz` of both services.',
						'**control plane → stores.** Postgres for orgs, sites, keys, policies, sessions and usage; ClickHouse (per region) for stats and events, read only; Redis, optionally, for rate-limit counters shared across replicas.'
					]
				},
				{
					type: 'table',
					head: ['hop', 'address', 'credential', 'lab (`sim/`)'],
					rows: [
						[
							'SDK → decide',
							'`FENCEPOST_API_URL`, default `https://api.fencepost.dev` (Python: `api_url`, default `https://decide.fencepost.dev`)',
							'secret key on `/v1/license`; license JWT elsewhere',
							'`http://localhost:8100` (container `:8080`)'
						],
						[
							'decide → control',
							'`CONTROL_URL` (unset = dev mode with the fixed keys `fp_test_dev` / `fp_live_dev` and embedded policies)',
							'`X-Internal-Token` = `INTERNAL_TOKEN` = `FENCEPOST_INTERNAL_TOKEN`',
							'`http://control:8000`'
						],
						[
							'dashboard → control',
							'`PUBLIC_CONTROL_URL`, baked into the SPA at build time; unset = the SPA’s built-in mock',
							'session cookie + `X-CSRF-Token`, or `Authorization: Bearer fp_mgmt_…`',
							'`http://localhost:8080` → `http://localhost:8000`'
						],
						[
							'status page → decide, control',
							'`PUBLIC_DECIDE_URL`, `PUBLIC_CONTROL_URL`',
							'none (`/healthz` only)',
							'`http://localhost:8100`, `:8000`'
						],
						[
							'decide → Redis / ClickHouse / Kafka',
							'`REDIS_URL`, `CLICKHOUSE_URL[_EU|_US]`, `KAFKA_BROKERS` + `KAFKA_TOPIC[_EU|_US]`, `EVENTS_SINK`',
							'in the URL',
							'`redis:6379`, `clickhouse:8123`, `clickhouse-us:8123`, `redpanda:9092`'
						],
						[
							'control → Postgres / ClickHouse / Redis',
							'`FENCEPOST_DATABASE_URL`, `FENCEPOST_CLICKHOUSE_URL[_EU|_US]`, `FENCEPOST_REDIS_URL`',
							'in the URL',
							'`postgres:5432`, `clickhouse:8123`, `redis:6379`'
						],
						[
							'scorer → Kafka / ClickHouse / Redis',
							'`KAFKA_BROKERS`, `CLICKHOUSE_URL`, `REDIS_URL`, one scorer per `REGION`',
							'in the URL',
							'`/healthz` and `/metrics` on `:9100`'
						]
					]
				},
				{
					type: 'note',
					text: 'Decide sends CORS headers on `/healthz` only (`Access-Control-Allow-Origin: *`, no data, no credentials). Every other decide route is server-to-server by design: a browser cannot call `/v1/decide`, and the SDK key must not be shipped to one.'
				}
			]
		},
		{
			heading: 'Decision API: conventions',
			id: 'decision-api',
			blocks: [
				{
					type: 'p',
					text: 'Four routes plus `/healthz`, all JSON, all under `/v1`. Authentication is `Authorization: Bearer …`: the secret key (`fp_live_…` / `fp_test_…`) on `/v1/license`, the license JWT on the rest. A missing token is `401 {"error":"missing bearer token"}`, a bad or expired one `401 {"error":"invalid license token"}`. Request bodies are capped at 64 KB (`/v1/decide`) and 4 MB (`/v1/events`). The server reads headers within 5 s, a body within 10 s, writes within 15 s and keeps idle connections for 60 s.'
				},
				{
					type: 'table',
					head: ['route', 'auth', 'answers'],
					rows: [
						[
							'`GET /healthz`',
							'none',
							'`200 {"ok":true}`; the only route with CORS; not request-logged'
						],
						[
							'`GET /v1/license`',
							'secret key',
							'`200 {"jwt","tables"}`, `401`, `402`, `503`, `500`'
						],
						[
							'`POST /v1/decide`',
							'license JWT',
							'`200` with a decision (also when decide failed open), `400`, `401`'
						],
						[
							'`GET /v1/tables/{version}`',
							'license JWT',
							'`200`, gzipped tables JSON, `X-Fencepost-Tables`'
						],
						['`POST /v1/events`', 'license JWT', '`202` (queued), `400`, `401`']
					]
				},
				{
					type: 'p',
					text: 'Set `LOG_LEVEL=debug` to log one line per request (`http` with `method`, `path`, `status`, `dur_us`). The response fields are described in [How detection works](/docs/detection#the-score); this page is about the wire.'
				}
			]
		},
		{
			heading: 'GET /v1/license',
			id: 'license',
			blocks: [
				{
					type: 'p',
					text: 'Validates the key and issues an HS256 license JWT, valid **24 hours**, signed with `FENCEPOST_JWT_SECRET`. With `CONTROL_URL` set, decide asks `GET /internal/v1/entitlements` and caches the answer for 60 s, positive and negative alike, but never a transient upstream failure. Without `CONTROL_URL` (dev mode) only `fp_test_dev` and `fp_live_dev` are valid and map to `site_dev` on the growth plan.'
				},
				{
					type: 'table',
					head: ['status', 'body', 'meaning'],
					rows: [
						[
							'`200`',
							'`{"jwt": "…", "tables": "v…"}`',
							'`tables` is the version of the bot-family tables decide currently serves; fetch it with `GET /v1/tables/{version}`'
						],
						[
							'`401`',
							'`{"error":"missing secret key"}` / `{"error":"invalid key"}`',
							'no bearer, or a token that does not start with `fp_live_` / `fp_test_` (in dev mode: not one of the two dev keys)'
						],
						[
							'`402`',
							'`{"error":"subscription inactive"}`',
							'the control plane answered 404 (unknown or expired key, for example after a rotation’s 24 h overlap) or 402 (site suspended), or the site’s `status` is not `active`. The SDKs become a pass-through no-op on this'
						],
						[
							'`503`',
							'`{"error":"entitlements unavailable"}`',
							'the control plane did not answer, answered 5xx, sent a malformed body, or rejected the internal token (`internal token rejected` in the decide log)'
						],
						['`500`', '`{"error":"could not issue license"}`', 'signing failed (an empty secret)']
					]
				},
				{
					type: 'p',
					text: 'JWT claims: `site`, `plan`, `quota` (included decisions per month), `tables`, `region` (`eu` or `us`; a token without it means `eu`), `iss: fencepost-decide`, `sub` (the site), `iat`, `exp`. The SDKs decode `exp` locally to know when a cached license runs out and refresh every 6 h; a wrong clock on your server shifts both ([clocks](#dns-tls-and-clocks)).'
				}
			]
		},
		{
			heading: 'POST /v1/decide',
			id: 'decide',
			blocks: [
				{
					type: 'p',
					text: 'Scores one request and applies the site’s policy. The site is taken from the JWT; the `site` field in the body is informational. Only `ip`, `method`, `path`, `ua` and `hdr` carry evidence; everything else is optional and neutral when absent.'
				},
				{ type: 'code', lang: 'json', code: DECIDE_REQUEST, title: 'request body' },
				{
					type: 'table',
					head: ['field', 'type', 'meaning'],
					rows: [
						['`ip`', 'string', 'the client address; an invalid one simply yields no IP evidence'],
						[
							'`method`, `path`',
							'string',
							'`path` is matched against route rules, honeypots and challenge routes **without** its query string, so `/pricing?ref=x` matches a `/pricing` rule; send the query anyway for Web Bot Auth'
						],
						[
							'`ua`',
							'string',
							'User-Agent, matched against the bot-family tables (longest token wins)'
						],
						[
							'`hdr`',
							'`[[name, value], …]`',
							'the SDK’s selected headers in order (`accept*`, `referer`, `sec-fetch-*`, the `signature*` headers, `crawler-max-price` / `crawler-exact-price`); names are lower-cased server-side'
						],
						[
							'`ja4`',
							'string or null',
							'TLS fingerprint if your edge computes one ([JA4](/docs/detection#ja4))'
						],
						[
							'`tok`',
							'string or null',
							'the visitor’s `_fencepost` challenge token ([client challenge](/docs/detection#challenge))'
						],
						[
							'`authority`, `scheme`',
							'string, optional',
							'the `Host` your server saw and the scheme (default `https`); without `authority` no Web Bot Auth signature can verify'
						],
						[
							'`h2`',
							'string, optional',
							'HTTP/2 fingerprint in Akamai format; `*` marks parts a capture could not see ([HTTP/2 fingerprint](/docs/detection#http2))'
						]
					]
				},
				{
					type: 'table',
					head: ['response field', 'type', 'meaning'],
					rows: [
						[
							'`verdict`',
							'`allow` `limit` `cache` `tarpit` `block`',
							'never anything else; a pay-per-crawl payment demand is `block` + `status` 402'
						],
						[
							'`score`, `family`, `verified`',
							'int 0–100, string, bool',
							'`family` is `operator:bot`, `spoofed:<claimed>` or `unknown`'
						],
						[
							'`ttl`',
							'int seconds',
							'how long the SDK may cache this verdict per IP, UA, method and path: 60, or 0 for charge decisions (never cached)'
						],
						[
							'`reason`',
							'string',
							'`policy:<rule>` (e.g. `policy:route:/blog/*:ai_training`, `policy:default:unknown`), `allowlist:…`, or `error:<cause>` when decide failed open; charge decisions append `;charge:<outcome>`'
						],
						[
							'`status`',
							'int',
							'the HTTP status the SDK should send: 200 for allow / cache / tarpit, 429 limit, 403 block, 402 payment demand; **forced to 200 in monitor mode**'
						],
						[
							'`mode`',
							'`monitor` / `enforce`',
							'the matched route rule’s mode, else the site default; the SDK follows it ([mode semantics](#mode-semantics))'
						],
						[
							'`challenge_required`, `challenge`, `challenge_difficulty`',
							'bool, string, int (optional)',
							'serve the proof-of-work page on HTML navigations; the token is bound to the /24 or /48 and lasts 30 minutes'
						],
						[
							'`headers`, `body`, `charged`, `charge`',
							'map, string, bool, object (optional)',
							'pay-per-crawl (beta): response headers to set (only names matching `^crawler-[a-z0-9-]{1,48}$`), the 402 explanation, and `charge: {outcome, price_usd, currency, offer_usd?, beta: true}` ([Node SDK](/docs/nextjs#pay-per-crawl))'
						]
					]
				},
				{
					type: 'p',
					text: 'Statuses: `200` for every decision, including a failed-open one (`{"verdict":"allow","reason":"error:panic"}`, `mode: monitor`, status 200); `400 {"error":"bad request body"}` for unparsable JSON or a body over 64 KB; `401` for a missing or invalid JWT. Decide never answers 5xx on this route. The dev-mode round trip from the decide README:'
				},
				{ type: 'code', lang: 'sh', code: DECIDE_ROUND_TRIP },
				{
					type: 'p',
					text: 'Budget: a decision touches Redis for at most `REDIS_HOT_PATH_TIMEOUT` (10 ms by default); a store that has not answered adds no signal. The SDKs abandon the whole call after **25 ms** including the network, so run decide close to your app.'
				}
			]
		},
		{
			heading: 'GET /v1/tables/{version}',
			id: 'tables',
			blocks: [
				{
					type: 'p',
					text: 'The bot-family tables for the SDK’s fast path, gzipped (`Content-Encoding: gzip`). Decide always serves its **current** snapshot and names it in `X-Fencepost-Tables`; ask for `current` or any version. When the version you asked for is not the one served, the response also carries `X-Fencepost-Tables-Requested` with your value, so a client can tell the tables moved under it. The file reloads on `SIGHUP` or a changed mtime (polled every 60 s); a broken file never replaces a good snapshot.'
				}
			]
		},
		{
			heading: 'POST /v1/events',
			id: 'events',
			blocks: [
				{
					type: 'p',
					text: 'Fire-and-forget analytics. The body is the SDK envelope `{"events":[…]}`, a bare JSON array, or a single row object. The handler answers `202` immediately and queues the rows (8,192 per sink; overflow is dropped and counted), then the sink inserts them into ClickHouse (`events` table, async insert), publishes them to Kafka, or both, per `EVENTS_SINK`, always into the store of the site’s data region. `400 {"error":"bad json"}` / `{"error":"bad event batch"}` for a malformed body.'
				},
				{
					type: 'p',
					text: 'Every row is normalised first: `site_id` is overwritten with the license’s site, the IP becomes a /24 or /48 prefix, the User-Agent a hash, `sample_rate` is clamped to 1..1000. The full mapping is in [Privacy & data](/docs/privacy#event-rows). Nothing on this route is retried by the SDKs: a failed batch is gone.'
				}
			]
		},
		{
			heading: 'SDK behaviour on errors',
			id: 'sdk-failure-behaviour',
			blocks: [
				{
					type: 'p',
					text: 'Every SDK follows the same rule: **never fail the request**. The row that applies tells you what you will see.'
				},
				{
					type: 'table',
					head: ['what happens', 'what the SDK does', 'what you see'],
					rows: [
						[
							'`/v1/decide` takes longer than 25 ms, or the connection fails',
							'aborts and applies `onError`: `allow` (default) or `allow-flagged`',
							'the request passes; with `allow-flagged` it carries `X-Fencepost-Flagged: 1`; the decision’s mode is the SDK’s own `mode` option'
						],
						[
							'`/v1/decide` answers 400, 401 or 5xx',
							'treats it as an error: fail-open as above',
							'passes; nothing is cached'
						],
						[
							'`/v1/decide` answers 200 with an unknown verdict',
							'Node and Go fail open; Python passes the verdict through',
							'passes (Node, Go)'
						],
						[
							'`/v1/license` answers 402',
							'becomes a pass-through **no-op**, warning once per hour; drops its queued events (no JWT to send them with)',
							'`[fencepost] license check returned 402 (payment required); SDK is now a no-op (fail-open)` in your logs, nothing in the dashboard'
						],
						[
							'`/v1/license` answers 401, 503 or any other non-200',
							'keeps the cached license and tables (Node also reloads `cachePath` from disk) and retries on the next refresh',
							'filtering continues until the cached JWT expires (24 h), then the SDK becomes a no-op with an hourly warning'
						],
						[
							'the API is unreachable at start',
							'Node, Go, Ruby and PHP let the first requests wait at most 500 ms (the ready timeout) for a license, then pass; Python passes at once',
							'a short burst of unfiltered requests; the SDK keeps retrying every refresh (6 h) and on each restart'
						],
						[
							'`/v1/tables` fails',
							'keeps the previous tables, or runs without a fast path',
							'every request goes to `/v1/decide`; verdicts are unchanged'
						],
						[
							'the tables version in the license differs from what decide serves',
							'uses what it got (`X-Fencepost-Tables`)',
							'nothing; the fast path uses decide’s current snapshot'
						],
						[
							'`/v1/events` fails or is slow',
							'drops the batch; never retries, never blocks a request',
							'gaps in the Traffic screen; counts in the usage counters are unaffected (they come from decide’s metering)'
						]
					]
				},
				{
					type: 'p',
					text: 'Verdicts are cached per IP, User-Agent, method and normalised path for the response’s `ttl` (bounded to 10,000 entries), so a route flipped in the dashboard takes effect within the policy refresh (60 s) plus the cache (60 s). The kill switch is local: `mode: "off"` makes no API calls at all. Per-SDK details: [Node](/docs/nextjs#fail-open-guarantees), [Python](/docs/fastapi#the-one-rule), [Go](/docs/go#fail-open-guarantees), [Ruby](/docs/ruby), [PHP](/docs/php), [Cloudflare Worker](/docs/cloudflare-worker#fail-open-guarantee).'
				}
			]
		},
		{
			heading: 'Mode semantics',
			id: 'mode-semantics',
			blocks: [
				{
					type: 'list',
					items: [
						'**The decision’s `mode` wins.** It is the matched route rule’s mode, else the policy’s `default_mode`, set in the dashboard. In `monitor` decide already forces `status` to 200 and the SDK records the verdict without acting on it.',
						'**The SDK’s `mode` option is only a default** for decisions that carry no mode: fast-path verdicts (decided locally from the tables), fail-open decisions and, in Node, cached verdicts without one.',
						'**`off` is the local kill switch.** No license fetch, no decide calls, no events, no headers, whatever the policy says. Wire it to `FENCEPOST_MODE` so a restart is enough.',
						'Without a compiled policy on the control plane (`GET /internal/v1/policies/{site}` → 404 `No compiled policy for site`) decide uses its embedded default: monitor everywhere, `/blog/*` enforced against `ai_training`.'
					]
				},
				{
					type: 'p',
					text: 'Groups, actions, precedence and the challenge are described in [Policies](/docs/policies#monitor-vs-enforce).'
				}
			]
		},
		{
			heading: 'Egress, origins and cookies',
			id: 'egress',
			blocks: [
				{
					type: 'table',
					head: ['who', 'must reach', 'notes'],
					rows: [
						[
							'your app servers',
							'the decide host, TCP 443 outbound',
							'nothing inbound; no browser involvement; allow the host in egress firewalls and proxies. Node’s `cachePath` and PHP’s file store write to local disk only'
						],
						[
							'your users’ browsers',
							'the dashboard origin and `PUBLIC_CONTROL_URL`',
							'plus `PUBLIC_DECIDE_URL` for the status page’s `/healthz` probe'
						],
						[
							'decide',
							'`CONTROL_URL`, Redis, ClickHouse, Kafka, the OTLP collector',
							'and, in the background, the Web Bot Auth key directories (`https://chatgpt.com` plus `WBA_EXTRA_ORIGINS`), 2 s timeout, never on the hot path'
						],
						[
							'control plane',
							'Postgres, ClickHouse, Redis (optional)',
							'and, when configured, GitHub (OAuth), Stripe, Slack webhook hosts, the OTLP collector and the email provider. None of these are needed for the SDK path'
						],
						['scorer', 'Kafka, ClickHouse, Redis', 'one instance per data region']
					]
				},
				{
					type: 'p',
					text: '**CORS.** The control plane allows exactly the origins in `FENCEPOST_CORS_ORIGINS` (comma-separated, scheme + host + port, default `http://localhost:5173,http://localhost:8080`), with credentials. The CORS middleware runs first, so even a 401 carries the headers; a missing header on an error response means the origin is not listed. The trusted origins for CSRF are the CORS list plus `FENCEPOST_DASHBOARD_URL` and `FENCEPOST_BASE_URL`.'
				},
				{
					type: 'p',
					text: '**Cookies.** `fp_session` (HttpOnly), `fp_csrf` (readable by JavaScript on purpose), `fp_mfa` (HttpOnly, 5 minutes) and `fp_next` (the GitHub round trip): `Path=/`, no `Domain`, `SameSite=Lax`. With `FENCEPOST_ENVIRONMENT=production` they are also `Secure` and named `__Host-fp_session` etc., which requires https and forbids a `Domain`, so a cookie never spans subdomains. A dashboard on another origin therefore has to be on the same site as the control plane (`app.example.com` + `api.example.com`) for the browser to send the cookie with `credentials: "include"`, and it cannot read `fp_csrf`: the SPA takes the token from `csrf_token` in `/auth/me`, `/auth/verify`, `/auth/mfa/verify` or `GET /auth/csrf`.'
				},
				{
					type: 'p',
					text: '**CSRF.** Every `POST`/`PUT`/`PATCH`/`DELETE` that carries a session cookie must come from a trusted `Origin` (without one, `Sec-Fetch-Site: cross-site` is refused) and echo `X-CSRF-Token`; a refusal is `403 {"code":"csrf"}`. Bearer-token calls, `/internal/*`, the Stripe webhook and the Slack endpoints are exempt; the sign-in steps get the origin check only.'
				}
			]
		},
		{
			heading: 'DNS, TLS and clocks',
			id: 'dns-tls-and-clocks',
			blocks: [
				{
					type: 'list',
					items: [
						'**TLS.** The SDKs default to `https://`; TLS termination in front of decide and the control plane is deployment configuration, not in the repository ([Trust & security](/docs/trust#encryption)). The lab runs plain http on localhost.',
						'**Hostnames.** The SDKs resolve the decide host on every connection through the platform’s HTTP client; decide resolves `CONTROL_URL` the same way. Nothing is pinned or cached by Fencepost itself.',
						'**Clocks matter in four places.** Decide validates the JWT’s `exp` (24 h) and the SDK decodes it to schedule refreshes: a server clock a day off makes fresh licenses look expired (`401 invalid license token`) or expired ones look fine. Web Bot Auth accepts `created` at most 60 s in the future and 5 minutes old. Challenge tokens last 30 minutes. Sessions and sign-in links are signed with timestamps (14 days, 15 minutes). Keep every host on NTP.'
					]
				}
			]
		},
		{
			heading: 'Proxies and forwarded headers',
			id: 'proxies',
			blocks: [
				{
					type: 'p',
					text: 'Detection depends on the **real client IP**: the fast path checks it against a crawler’s published ranges. `X-Forwarded-For` is client-controlled: every proxy appends the address it saw, so only the entries your own proxies added are trustworthy, and those are on the right. Every SDK takes a **trusted-proxies** list with the same semantics (`trustedProxies` in Node and PHP, `trusted_proxies` in Python and Ruby, `TrustedProxies` in Go).'
				},
				{
					type: 'table',
					head: ['entry', 'means'],
					rows: [
						[
							'a CIDR or address: `10.0.0.0/8`, `2001:db8::/32`, `198.51.100.7`',
							'that range is a trusted proxy'
						],
						['`loopback`', '`127.0.0.0/8`, `::1/128`'],
						[
							'`private`',
							'`10/8`, `172.16/12`, `192.168/16`, `100.64/10`, `169.254/16`, `fc00::/7`, `fe80::/10`'
						],
						[
							'`cloudflare`',
							'the platform header `CF-Connecting-IP` is the client, when the connection comes from Cloudflare’s published ranges'
						],
						[
							'`vercel`',
							'`X-Vercel-Forwarded-For` is the client (Vercel publishes no proxy ranges: only without a socket address or through a trusted proxy)'
						],
						[
							'`fly`',
							'`Fly-Client-IP` is the client, from Fly’s private network (`172.16.0.0/12`, `fdaa::/16`)'
						],
						[
							'`netlify`',
							'`X-Nf-Client-Connection-Ip` is the client (no published ranges: as for Vercel)'
						]
					]
				},
				{
					type: 'list',
					ordered: true,
					items: [
						'Nothing configured: the peer (the socket address) is the client and **no header is read**, neither `X-Forwarded-For` nor a platform header.',
						'A configured platform header that holds one valid address wins (first configured first), but only when the peer is in that platform’s published ranges, the peer is itself a trusted proxy, or there is no socket address (edge and serverless runtimes). Anyone else who reaches the origin directly could set the header.',
						'A peer (the socket address) outside the trusted ranges is the client; its `X-Forwarded-For` is ignored.',
						'Otherwise `X-Forwarded-For` (every such header, in order) is walked **from the right**: the first address outside the trusted ranges is the client. A malformed or empty entry stops the walk at the nearest trusted hop; when every hop is trusted, the leftmost entry is the client.',
						'An unknown peer (Next.js middleware has no socket address; a Unix socket is not an address) counts as trusted: the walk starts at the rightmost entry.',
						'Addresses lose surrounding blanks, brackets, a port and an IPv6 zone; IPv6 is lower-cased and `::ffff:a.b.c.d` becomes `a.b.c.d`. Unknown preset names and invalid CIDRs are ignored with a warning at start; `[]` trusts nothing (always the peer).'
					]
				},
				{
					type: 'p',
					text: 'The rules are pinned by one file, `packages/testdata/client-ip.json`, that every SDK’s test suite runs (presets included), so the languages cannot drift apart. The platforms’ source ranges ship as data next to it (`packages/testdata/platform-ranges.json`, with how to update them in that folder’s README); every SDK embeds the same table and its tests check it.'
				},
				{
					type: 'table',
					head: ['SDK', 'option', 'unset (the default, warned once)'],
					rows: [
						[
							'Node',
							'`trustedProxies: ["loopback"]`',
							'the `ip` you pass (the socket address) only'
						],
						[
							'Next.js adapter',
							'`trustedProxies: ["vercel"]`',
							'`vercel` on Vercel (`VERCEL=1`), `netlify` on Netlify (`NETLIFY=true` or its edge runtime); elsewhere no client IP and one warning'
						],
						['Python (ASGI)', '`trusted_proxies=["loopback"]`', 'the ASGI `client` only'],
						[
							'Go',
							'`TrustedProxies: []string{"private"}`',
							'`r.RemoteAddr` only; legacy `TrustProxy: true` = `loopback` + `private`'
						],
						[
							'Ruby (Rack)',
							'`trusted_proxies: ["loopback"]`',
							'`REMOTE_ADDR` only; legacy `trust_proxy: true` = `loopback` + `private`'
						],
						[
							'PHP',
							"`'trustedProxies' => ['private']`",
							'`REMOTE_ADDR` only; legacy `trustProxy: true` = `loopback` + `private`'
						],
						[
							'Cloudflare Worker',
							'(built in: `cloudflare`)',
							'`cf-connecting-ip` only, never `X-Forwarded-For`'
						]
					]
				},
				{
					type: 'note',
					tone: 'warn',
					text: '**Behaviour change.** Without a trusted-proxies setting every SDK now uses the socket address only. Before, Node (without an `ip`), the Next.js adapter and Python took the **leftmost** `X-Forwarded-For` entry, which any client can set, the legacy `TrustProxy` / `trust_proxy` / `trustProxy` switches did the same, and platform headers were believed from any peer. Behind a proxy or CDN, set the trusted proxies, or the SDK sees your proxy’s address for every visitor. Each SDK logs one warning per instance when a request carries `X-Forwarded-For` and nothing is configured. The install testbed sets `0.0.0.0/0` and `::/0` on purpose so its simulated visitors can pick their addresses; never copy that.'
				},
				{
					type: 'list',
					items: [
						'**HTTP/2 fingerprint.** Application middleware never sees HTTP/2 frames, so the fingerprint comes from a fronting proxy header, `x-h2-fingerprint` by default (nginx with nginx-ssl-fingerprint: `proxy_set_header X-H2-Fingerprint $http2_fingerprint;`). The proxy must **overwrite** the header, or clients can set it. Node captures a partial fingerprint natively on `node:http2`, but only when the request carries none of `x-forwarded-for`, `forwarded`, `via` or `x-real-ip`. Details: [HTTP/2 fingerprint](/docs/detection#http2).',
						'**Web Bot Auth** signs `@authority`: keep the original `Host` on the way to your app and let the SDK send it as `authority`.',
						'**Control plane rate limits** key on the client IP too. Behind a load balancer set `FENCEPOST_TRUSTED_PROXY_HOPS` to the number of proxies appending to `X-Forwarded-For` (default 0 = the socket address), or every user shares one limit.'
					]
				}
			]
		},
		{
			heading: 'Timeouts and retries',
			id: 'timeouts',
			blocks: [
				{
					type: 'table',
					head: ['call', 'timeout', 'on failure'],
					rows: [
						[
							'SDK → `POST /v1/decide`',
							'**25 ms** hard, network included (every SDK)',
							'no retry; fail-open per `onError`'
						],
						[
							'SDK → `GET /v1/license`, `GET /v1/tables`',
							'Python 5 s, Go 10 s, PHP the inline first fetch within `readyTimeoutMs` (500 ms), Node and Ruby the HTTP client’s default; the first requests wait ≤ 500 ms for the boot license (not in Python)',
							'keep the cached license; retry at the next refresh (6 h) or restart'
						],
						[
							'SDK → `POST /v1/events`',
							'batches every 5 s or 50 rows; Python 5 s, PHP ≤ 2 s after the response was sent, Node `keepalive` fire-and-forget',
							'batch dropped, never retried'
						],
						[
							'decide → `/internal/v1/*`',
							'5 s',
							'entitlements: `503` to the SDK, nothing cached; policies: keep the cached or default policy for another 60 s, `policy: refresh failed` in the log'
						],
						[
							'decide → Redis',
							'`REDIS_HOT_PATH_TIMEOUT` (10 ms) per decision; dial 1 s, read/write 200 ms, one retry',
							'the detector that missed the deadline adds no signal; the decision still answers'
						],
						[
							'decide → ClickHouse (events, ledger)',
							'10 s per batch, async insert',
							'`events: clickhouse insert failed/rejected`; the batch is dropped'
						],
						[
							'decide → Web Bot Auth directory',
							'2 s, in the background',
							'the request is scored without WBA; failures cached 5 min'
						],
						[
							'control → ClickHouse',
							'per query',
							'the endpoint serves its demo payload with `"demo": true` and logs `dashboard stats query failed`'
						],
						[
							'dashboard → control',
							'2.5 s per call',
							'the SPA falls back to its deterministic mock for that call'
						],
						[
							'status page → `/healthz`',
							'5 s; above 1 s counts as degraded',
							'polled every 30 s; an unset URL or a CORS failure shows as unknown, never red'
						]
					]
				}
			]
		},
		{
			heading: 'Caches and refresh intervals',
			id: 'caches',
			blocks: [
				{
					type: 'table',
					head: ['what', 'where', 'lifetime'],
					rows: [
						[
							'license JWT',
							'SDK memory (+ `cachePath` / file store)',
							'valid 24 h; refreshed every 6 h; kept until `exp` when the API is unreachable'
						],
						[
							'key → entitlement',
							'decide',
							'60 s, positive and negative; upstream failures are not cached'
						],
						[
							'compiled policy',
							'decide',
							'60 s, refreshed in the background, stale served meanwhile; a dashboard change reaches decisions within 60 s'
						],
						[
							'verdict per IP, UA, method and path',
							'SDK',
							'the response’s `ttl` (60 s; 0 and charge decisions never); LRU of 10,000'
						],
						[
							'bot-family tables',
							'SDK (with the license), decide (file)',
							'SDK: refetched with each license; decide: `SIGHUP` or mtime, polled every 60 s'
						],
						[
							'reputation keys `fp:rep:*`',
							'Redis (written by the scorer), decide in-process',
							'~2 h half-life, expire after 6 h; decide caches lookups 60 s'
						],
						['Web Bot Auth keys', 'decide', '1 h; failures 5 min; at most 64 origins'],
						[
							'challenge token',
							'visitor cookie `_fencepost`',
							'30 minutes, bound to the /24 or /48'
						],
						['control `/metrics`', 'control plane', '30 s'],
						[
							'site choice',
							'the dashboard user’s browser',
							'remembered; every API call carries `?site=<id>`'
						]
					]
				}
			]
		},
		{
			heading: 'Data regions',
			id: 'regions',
			blocks: [
				{
					type: 'p',
					text: 'Every site has a data region, `eu` (default) or `us`. The control plane returns it with the entitlement, decide signs it into the license JWT, and every event batch and ledger row goes to that region’s sink only: `CLICKHOUSE_URL_EU` / `_US`, `KAFKA_TOPIC_EU` / `_US` and `REPUTATION_REDIS_URL_EU` / `_US` on decide, `FENCEPOST_CLICKHOUSE_URL_EU` / `_US` on the control plane. What is stored where, and what residency does not cover, is in [Privacy & data](/docs/privacy#region).'
				},
				{
					type: 'p',
					text: 'A region without a configured sink **drops** its rows rather than writing them elsewhere: decide counts them per region (`Sink.RegionDropped()`) and warns at most every 10 s per region, `events: no sink configured for data region, rows dropped (never written to another region)` with `dropped_total`. On the control-plane side a region without a store serves demo data for that region’s sites. The pre-region variables (`CLICKHOUSE_URL`, `KAFKA_TOPIC`, `REDIS_URL`) keep serving `eu`; `us` needs its own.'
				}
			]
		},
		{
			heading: 'Health and observability',
			id: 'health',
			blocks: [
				{
					type: 'table',
					head: ['check', 'where', 'answer'],
					rows: [
						['decide liveness', '`GET /healthz`', '`{"ok":true}`; CORS `*`; not logged'],
						['control liveness', '`GET /healthz`', '`{"ok":true,"service":"fencepost-control"}`'],
						['scorer liveness', '`GET /healthz` on `METRICS_PORT` (9100)', '`{"ok":true}`'],
						[
							'control metrics',
							'`GET /metrics`',
							'Prometheus text, cached 30 s, optional bearer token: see [Management API → Metrics](/docs/management-api#metrics)'
						],
						[
							'scorer metrics',
							'`GET /metrics` on `:9100`',
							'`fencepost_scorer_consumed_total`, `_inserted_total`, `_malformed_total`, `_reputation_keys_total`, `_reputation_publish_failures_total`, `_spilled_total`, `_dropped_total`'
						],
						[
							'decide metering',
							'the log, and Redis `fp:meter:<site>:<hour>`',
							'one `metering` line per site per minute with `decisions` and `by_verdict`; decide has no `/metrics` route'
						]
					]
				},
				{
					type: 'p',
					text: '**Tracing** is opt-in OpenTelemetry over OTLP/HTTP. Decide: `OTEL_EXPORTER_OTLP_ENDPOINT` (spans go to `<url>/v1/traces`), `OTEL_TRACES_SAMPLER_ARG` (root sampling ratio, default `0.01`), `OTEL_RESOURCE_ATTRIBUTES`, `FENCEPOST_ENVIRONMENT` as `deployment.environment`; spans `decide.evaluate`, `license.verify`, `tables.reload`, `events.ship`. Control plane: `FENCEPOST_OTEL_ENDPOINT` and `FENCEPOST_OTEL_SAMPLE_RATIO` (default `1.0`), with the optional `otel` extra installed. Unset means the exporter is never initialised. The lab ships Jaeger on `:16686`.'
				},
				{
					type: 'table',
					head: ['log line', 'from', 'meaning'],
					rows: [
						[
							'`decide listening` with `control_url`, `redis`, `clickhouse` booleans',
							'decide (JSON, `slog`)',
							'which backends decide found at boot; `false` for `control_url` means dev mode'
						],
						[
							'`refusing to start with the shipped dev secrets`',
							'decide / control',
							'`FENCEPOST_ENVIRONMENT` is not `dev`/`test` while a secret is at its default'
						],
						[
							'`redis: unreachable, using in-memory counters`',
							'decide',
							'checked once at boot; counters and behaviour state stay in memory for this process'
						],
						[
							'`data regions with an event sink`',
							'decide',
							'the regions that will store events; a site in any other region is dropped'
						],
						[
							'`policy: refreshed` / `policy: refresh failed, keeping cached/default`',
							'decide',
							'the 60 s policy sync; `version` tells you which compile is live'
						],
						[
							'`license: entitlement check failed`',
							'decide',
							'the control plane did not answer or rejected the internal token; the SDK got `503`'
						],
						[
							'`events: no sink configured for data region, rows dropped …`',
							'decide',
							'see [Data regions](#regions); at most one line per 10 s per region'
						],
						[
							'`events: buffered in memory ring`',
							'decide',
							'no ClickHouse configured: rows are kept in memory only'
						],
						[
							'`events: clickhouse insert failed` / `rejected`',
							'decide',
							'ClickHouse down, out of memory, or a schema mismatch; the batch is lost'
						],
						[
							'`decide: panic, failing open`',
							'decide',
							'a bug answered `allow` with `reason: error:panic`; please report it'
						],
						[
							'rate-limited store warnings with `suppressed` and `total`',
							'decide',
							'Redis errors or late-layer timeouts, one line per source per 10 s'
						],
						[
							'`dashboard stats query failed; serving demo payload`',
							'control',
							'ClickHouse errored; the dashboard shows demo data'
						],
						[
							'the sign-in link itself',
							'control (console emailer)',
							'without a Resend key every email is logged and its HTML saved under `FENCEPOST_EMAIL_OUTBOX_DIR`'
						],
						[
							'`[fencepost] …` warnings, at most hourly',
							'the SDK',
							'no key, 402, expired license with the API unreachable'
						]
					]
				},
				{
					type: 'p',
					text: '**SDK status in the dashboard.** The Install screen, the Overview’s SDK health panel and the Portfolio read `GET /api/v1/sdk/status` → `{heartbeat, lastSeen, sdkVersion, fastPathVersion, siteKey}` (the Portfolio rows carry `sdkHeartbeat` / `sdkLastSeen`). `heartbeat` is `ok` (connected) when the site reported within 10 minutes, `stale` after that, `never` before the first report. “Reported” is the later of two times: every call that passes decide’s license check (`/v1/decide`, `/v1/events`, `/v1/tables`) marks the site as seen and decide flushes the latest time per site to `POST /internal/v1/heartbeats` about once a minute; a license fetch (SDK start and every 6 h) updates `last_seen_at` on the key. An SDK without any traffic makes no decide or event calls, so an idle site shows `stale` too. For latency and sampled events use the Traffic screen or `GET /api/v1/sdk/health` (ClickHouse, `demo: true` without it). `fastPathVersion` is the compiled policy version.'
				}
			]
		},
		{
			heading: 'Verify your install',
			id: 'verify',
			blocks: [
				{
					type: 'p',
					text: 'Walk the hops in order from a shell on one of your app servers; each step only works when the previous one did. Replace the host with the decide host your SDK is configured for.'
				},
				{
					type: 'list',
					ordered: true,
					items: [
						'**Reach decide.** `/healthz` proves DNS, TLS and egress.',
						'**Get a license.** The status tells the key from the plan from the control plane.',
						'**Ask for a decision** with a raw-tool User-Agent: you should see a scored verdict and the route’s `mode`.',
						'**Post one event** and get `202`.',
						'**See it arrive**: in the dashboard’s Traffic screen or through the management API (`GET /api/v1/sites/{id}/events`, filters `family`, `verdict`, `route`, `from`, `to`, `limit`). With `EVENTS_SINK=kafka` the row appears after the scorer’s next batch; with a direct insert within seconds.',
						'**Then deploy the SDK in monitor mode** and compare: the Install screen’s SDK status flips to `ok` right after the SDK’s first license fetch, and Traffic fills within minutes. The testbed app (`apps/testbed`) runs these steps through a real SDK in a sample app: see [Getting started → Testbed](/docs/getting-started#testbed).'
					]
				},
				{ type: 'code', lang: 'sh', code: VERIFY_HEALTH, title: '1. reach decide' },
				{ type: 'code', lang: 'sh', code: VERIFY_LICENSE, title: '2. license' },
				{ type: 'code', lang: 'sh', code: VERIFY_DECIDE, title: '3. decide' },
				{ type: 'code', lang: 'sh', code: VERIFY_EVENTS, title: '4. events' },
				{ type: 'code', lang: 'sh', code: VERIFY_TRAFFIC, title: '5. read it back' },
				{
					type: 'note',
					text: 'A `fp_test_…` key is a real key of a real site: everything above writes into that site’s analytics. Use a staging site for experiments.'
				}
			]
		},
		{
			heading: 'Troubleshooting',
			id: 'troubleshooting',
			blocks: [
				{
					type: 'table',
					head: ['symptom', 'check', 'fix'],
					rows: [
						[
							'**SDK does nothing** (every request passes, no verdicts, dashboard empty)',
							'your app log for one `[fencepost]` warning: no key (`warn once and no-op`), `402`, or an unreachable API. Then run steps 1–2 of [Verify your install](#verify) from the same host',
							'set `FENCEPOST_KEY`; a 402 means the key is unknown, expired, rotated out or the site suspended: create or rotate it in Settings → Keys; for an unreachable host fix egress/DNS, then restart or wait for the 6 h refresh. `FENCEPOST_MODE=off` also makes the SDK silent'
						],
						[
							'**Dashboard shows demo data** (`"demo": true` in responses, or numbers that never change)',
							'`GET /api/v1/stats/overview` on the control plane directly; the control log for `dashboard stats query failed`; whether `PUBLIC_CONTROL_URL` was set when the SPA was built',
							'configure `FENCEPOST_CLICKHOUSE_URL` (or `_EU` / `_US` for the site’s region) and fix the ClickHouse error. With no `PUBLIC_CONTROL_URL`, or a control plane that is unreachable or returns an error, the SPA silently uses its built-in mock: rebuild with the URL and check CORS'
						],
						[
							'**Login link never arrives**',
							'`GET /auth/config` → `dev_links`; the control log and `FENCEPOST_EMAIL_OUTBOX_DIR` (the console emailer writes every mail there); `429` on `/auth/magic-link`',
							'without `FENCEPOST_RESEND_API_KEY` nothing is sent and the link is in the log; `dev_link` in the response (and the dashboard’s “open link” button) exist only with `FENCEPOST_ENVIRONMENT` `dev`/`test` and no Resend key. The limit is 5 links per address per 15 minutes'
						],
						[
							'**403 `{"code":"csrf"}`**',
							'the request’s `Origin` against `FENCEPOST_CORS_ORIGINS` + `FENCEPOST_DASHBOARD_URL` + `FENCEPOST_BASE_URL`; whether `X-CSRF-Token` was sent',
							'list the dashboard origin exactly; a cross-origin SPA must fetch the token from `GET /auth/csrf` or `/auth/me` because it cannot read `fp_csrf`. Scripts: use a management token instead of a cookie'
						],
						[
							'**401 after a deploy** (everyone signed out, or a script’s token fails)',
							'whether `FENCEPOST_SECRET_KEY` changed or the database was recreated (sessions live in `user_sessions`); the error text: `Not authenticated` vs `Management token expired`',
							'a new secret key invalidates every session cookie and link: sign in again. Expired management tokens (90 days by default) need a new token'
						],
						[
							'**CORS error in the browser console**',
							'the `Access-Control-Allow-Origin` header on any control-plane response; it is set even on 401s, so a missing one means the origin is not listed',
							'add the exact origin (scheme, host, port) to `FENCEPOST_CORS_ORIGINS`. In the lab the dashboard is `http://localhost:8080`, not `127.0.0.1`'
						],
						[
							'**Cookies not set across subdomains** (signed in on the API host, not in the dashboard)',
							'the `Set-Cookie` response: `__Host-` names in production, no `Domain`, `SameSite=Lax`; the page’s scheme',
							'put the dashboard and the control plane on the same site (`app.` and `api.` of one domain) over https; `__Host-` cookies are by design never shared across hosts, and browsers drop `Secure` cookies on http. Lab mode (`FENCEPOST_OPEN_DASHBOARD=1`) needs no cookie at all'
						],
						[
							'**429 Too Many Requests**',
							'`Retry-After`; which limit: sign-in per IP (30 per 10 min), links per address (5 per 15 min), MFA (5 per 5 min), API per session or token (600 per minute). On your own site a `limit` verdict is also a 429 with `Retry-After`',
							'wait, or raise the `FENCEPOST_RATE_LIMIT_*` setting; behind a proxy set `FENCEPOST_TRUSTED_PROXY_HOPS` so users do not share one IP; `FENCEPOST_REDIS_URL` shares counters across replicas'
						],
						[
							'**Events missing** (decisions happen, Traffic stays empty)',
							'decide log: `no sink configured for data region`, `clickhouse insert failed`, `buffered in memory ring`; `EVENTS_SINK=kafka` with no scorer running (`docker compose logs scorer`); the SDK `routes` option; the SDK had no license (events are dropped without a JWT)',
							'configure the sink for the site’s region; start the scorer; remember 1 in 10 plain allows is sampled (`sample_rate` 10 weighs it back), so a quiet site shows few allow rows'
						],
						[
							'**Monitor vs enforce confusion** (blocked in the dashboard, still allowed on the site, or the other way round)',
							'the decision’s `mode` and `status` (monitor forces 200); `GET /internal/v1/policies/{site}` for the compiled version vs `fastPathVersion` in `/api/v1/sdk/status`; whether the policy was **compiled**, not only saved as a draft',
							'the route’s mode in the policy wins over the SDK option; allow 60 s policy refresh + 60 s verdict cache. 404 `No compiled policy` means decide runs its embedded default (monitor, `/blog/*` enforced)'
						],
						[
							'**Clock skew** (`401 invalid license token` right after a fresh license, or signed bots not verifying)',
							'`date -u` on the app server, decide and the control plane; the JWT’s `iat`/`exp`',
							'NTP everywhere. Decide checks `exp` against its own clock; the SDK decodes it with yours; Web Bot Auth allows 60 s of future skew'
						],
						[
							'**HTTP/2 fingerprint never scored** (`h2` evidence absent)',
							'whether the `x-h2-fingerprint` header reaches your app; whether a client could set it; Node: proxy markers disable the native capture',
							'compute it at the proxy (nginx-ssl-fingerprint) and `proxy_set_header` it, overwriting any client value; rename with `h2: { header }`. Go `net/http` cannot see the frames at all'
						],
						[
							'**Redis slow or flapping** (p99 up, late layers silent)',
							'decide log lines with `suppressed`/`total`; `redis: unreachable` at boot; decision `reason` still from layers 1–3',
							'decisions never wait longer than `REDIS_HOT_PATH_TIMEOUT` (10 ms): a slow Redis costs that budget and skips rate, behaviour, JA4 and reputation signals. Run Redis next to decide; restart decide after Redis comes back if it booted without it'
						],
						[
							'**ClickHouse OOM-killed in the lab** (inserts fail, dashboard flips to demo data, container restarting)',
							'`docker compose ps`, `docker compose logs clickhouse`; Docker’s memory setting',
							'the lab caps ClickHouse at 35 % of the VM (`sim/clickhouse/memory.xml`) and restarts it; give Docker more memory or lower `SIM_RPS`. Rows lost while it was down are not replayed'
						],
						[
							'**License answers 503** (`entitlements unavailable`)',
							'decide log: `internal token rejected` or a connection error; `CONTROL_URL` from inside decide’s network',
							'make `INTERNAL_TOKEN` (decide) equal `FENCEPOST_INTERNAL_TOKEN` (control); fix the route from decide to the control plane. SDKs keep their cached license meanwhile'
						],
						[
							'**Your own traffic scores as a spoofed bot** or verified bots score as impersonators',
							'which IP the SDK sent (`ip` in `POST /v1/decide`): the proxy’s address, or a client-supplied `X-Forwarded-For`',
							'see [Proxies and forwarded headers](#proxies): pass the real client IP, trust the header only behind your own proxy'
						]
					]
				}
			]
		},
		{
			heading: 'Management and internal APIs',
			id: 'management-and-internal',
			blocks: [
				{
					type: 'list',
					items: [
						'**Management API** (`/api/v1/*`, session cookie or `Authorization: Bearer fp_mgmt_…`, org-scoped, admin rights): sites, keys, policies, allowlists, usage, events, alerts and billing. Reference: [Management API](/docs/management-api). The dashboard’s own flat endpoints (`/stats/*`, `/traffic`, `/sdk/status`, …) are listed under [Dashboard stats](/docs/management-api#stats).',
						'**Internal API** (`/internal/v1/*`): for decide only. `X-Internal-Token` compared in constant time; `GET /entitlements` takes the secret key in `X-Fencepost-Key` (the deprecated `?key=` query form is kept for older decide builds and should not be used: URLs end up in access logs); `GET /policies/{site_id}`; `POST /usage`; `POST /heartbeats`. Exempt from CSRF and never reachable from a browser in a sane deployment.',
						'**OpenAPI** for everything the control plane serves is at `/docs` on the control plane (`http://localhost:8000/docs` in the lab).'
					]
				}
			]
		}
	]
};
