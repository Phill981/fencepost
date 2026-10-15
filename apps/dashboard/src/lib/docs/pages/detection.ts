import type { DocPage } from '../types';

export const detection: DocPage = {
	slug: 'detection',
	title: 'How detection works',
	group: 'Concepts',
	lead: 'Detection is a layered score, not a single rule. Each layer adds weighted evidence to a 0–100 automation score and a best-guess family; the site policy then turns that into a verdict.',
	sources: [
		'services/decide/README.md',
		'services/decide/internal/score/score.go',
		'services/decide/internal/h2fp/seeds.go',
		'docs/build-plan.txt'
	],
	sections: [
		{
			heading: 'The score',
			blocks: [
				{
					type: 'p',
					text: 'Every `POST /v1/decide` call is scored in memory — no database on the request path. The score is the clamped sum of the weights of the evidence that fired: `score = clamp(0, 100, Σ weight·evidence)`. The weights are hand-tuned seed values (“rules first, model later”).'
				},
				{
					type: 'p',
					text: 'The response carries the `verdict`, the `score`, the `family` (`operator:botname`, `spoofed:<claimed>` or `unknown`), whether it was `verified`, a verdict cache `ttl`, the `reason` (the policy rule that fired), the HTTP `status` the SDK should return and the effective `mode`.'
				}
			]
		},
		{
			heading: 'Cost ordering',
			blocks: [
				{
					type: 'p',
					text: 'Layers are ordered by cost: cheap layers run on every request, expensive ones only when the cheap ones are inconclusive. Concretely, behaviour, JA4, the HTTP/2 fingerprint and reputation only engage when there is no declared identity and the score after layers 1–3 is still below 60. Shared reputation runs last and only while the score is still in the unsure band.'
				},
				{
					type: 'p',
					text: 'Before any of this, the SDK’s own fast-path can answer locally — a UA token with an IP inside the family’s published ranges, or a raw-tool UA — without calling the API at all.'
				}
			]
		},
		{
			heading: '1. Declared identity',
			id: 'identity',
			blocks: [
				{
					type: 'p',
					text: 'The User-Agent is matched against the bot-family tables (`packages/bots/bots.json`); the longest token wins.'
				},
				{
					type: 'list',
					items: [
						'Family with published IP ranges and the IP **inside** them → verified (score 90).',
						'IP **outside** the published ranges → **impersonator**: score ≥ 95, family `spoofed:<claimed>`.',
						'No published ranges → the claim is taken at face value (75, unverified). This also applies to search engines whose ranges are empty in the tables: unverifiable is not the same as spoofed.',
						'Verified search engines map to the `search_engine` policy group, which allows by default.'
					]
				}
			]
		},
		{
			heading: 'Web Bot Auth',
			blocks: [
				{
					type: 'p',
					text: 'Layer 1 also verifies **Web Bot Auth** — HTTP Message Signatures (RFC 9421) made with Ed25519 keys the operator publishes in a key directory. A valid signature proves the operator regardless of source IP: it sets `verified: true` for the family the origin vouches for (score 90) and **overrides the IP-range check**. OpenAI signs its agent traffic this way.'
				},
				{
					type: 'list',
					items: [
						'Keys are fetched from `https://<Signature-Agent origin>/.well-known/http-message-signatures-directory` in the background, never on the hot path, and cached for 1 h.',
						'Only allowlisted origins are fetched: families whose table entry lists `wba` in `verify`, plus `WBA_EXTRA_ORIGINS`.',
						'`@authority` and `signature-agent` must be covered; `created` is required; `alg`, when present, must be `ed25519`.',
						'An invalid signature, an unreachable directory or a non-allowlisted origin is treated as no signature at all — never as impersonation by itself.'
					]
				},
				{
					type: 'note',
					text: 'WBA needs the SDK to forward the `signature`, `signature-input` and `signature-agent` headers and the `authority` (Host) the server saw. Without `authority` no signature can verify; the request is simply scored without WBA.'
				}
			]
		},
		{
			heading: '2. Network',
			id: 'network',
			blocks: [
				{
					type: 'table',
					head: ['signal', 'weight'],
					rows: [
						[
							'Source IP in a datacenter range (seed list of AWS/GCP/Azure/Hetzner/DO CIDRs)',
							'+25'
						],
						['Raw tool UA (`python-requests`, `curl`, `Go-http-client`, `Scrapy`, …)', '+50'],
						['No `Accept-Language` header', '+10'],
						['No `Accept` header', '+8'],
						['No `Referer` header', '+5']
					]
				},
				{
					type: 'p',
					text: 'The datacenter list is deliberately a small seed, not an exhaustive ASN table.'
				}
			]
		},
		{
			heading: '3. Behaviour',
			id: 'behaviour',
			blocks: [
				{
					type: 'p',
					text: 'State is kept per source (`site:ip`), in Redis when `REDIS_URL` is set, otherwise in memory. Every path fails open: a storage error means “no signal”.'
				},
				{
					type: 'table',
					head: ['signal', 'weight'],
					rows: [
						['Per-IP rate ≥ 30 requests/min', '+10'],
						['Per-IP rate ≥ 120 requests/min', '+20'],
						[
							'**Honeypot** path hit (e.g. `/wp-login.php`, `/.env`, `/.git/*`, `/xmlrpc.php`)',
							'+40'
						],
						['Source IP hit a honeypot within the last hour', '+20'],
						[
							'**Asset ratio**: ≥ 10 requests with near-zero asset fetches (browsers pull js/css/img, scrapers don’t)',
							'+15'
						],
						[
							'**Timing**: metronomic inter-request gaps (coefficient of variation < 0.15, mean gap < 10 s, ≥ 8 gaps)',
							'+15'
						]
					]
				}
			]
		},
		{
			heading: '4. JA4 TLS fingerprint',
			id: 'ja4',
			blocks: [
				{
					type: 'p',
					text: 'When the SDK forwards a `ja4` fingerprint, the decision API counts distinct User-Agents and request rate per fingerprint. A single TLS stack rotating through many UAs is a classic evasion pattern; a browser UA on a Go or Python TLS shape is a contradiction. A missing `ja4` is always neutral.'
				},
				{
					type: 'table',
					head: ['signal', 'weight'],
					rows: [
						['One JA4 seen with more than 5 distinct UA strings in 10 minutes', '+25'],
						['JA4 matches a known raw-tool TLS shape (seed list)', '+20']
					]
				}
			]
		},
		{
			heading: 'HTTP/2 fingerprint',
			id: 'http2',
			blocks: [
				{
					type: 'p',
					text: 'When the SDK sends an `h2` value, the decision API scores the client’s HTTP/2 fingerprint in the Akamai format (E. Shuster, “Passive Fingerprinting of HTTP/2 Clients”, Black Hat EU 2017): the SETTINGS frame parameters, the first connection WINDOW_UPDATE, PRIORITY frames and the pseudo-header order, for example `1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p` (Chrome). Real browsers and HTTP libraries send different values, even when the User-Agent lies.'
				},
				{
					type: 'table',
					head: ['signal', 'weight'],
					rows: [
						['Browser UA on a known library fingerprint (Go, curl, httpx, node)', '+35'],
						['The same on a partial (native `node:http2`) capture', '+25'],
						['Browser UA on another browser’s fingerprint', '+20'],
						['One fingerprint with more than 5 distinct UAs from one IP in 10 minutes', '+15'],
						['Fingerprint matches the browser the UA claims', '−5']
					]
				},
				{
					type: 'p',
					text: 'It is evidence, never a block on its own: the positive weights add up to at most +50, below the 60 edge of the likely-automation band. A missing, malformed or unknown fingerprint is neutral. The known fingerprints are a small sourced **seed** list (browser captures from curl-impersonate’s test signatures, library values measured locally), not a database. Tools that copy a browser’s fingerprint, such as curl-impersonate, are not caught by the seed match; the rotation counter and the other layers still apply.'
				},
				{
					type: 'table',
					head: ['where the fingerprint comes from', 'what is available'],
					rows: [
						[
							'A fronting proxy that computes it and sets a header (SDKs forward `x-h2-fingerprint` by default; the name is configurable)',
							'Full fingerprint. nginx with the nginx-ssl-fingerprint module exposes `$http2_fingerprint`. The proxy must overwrite the header, or clients can set it.'
						],
						[
							'Node SDK on a `node:http2` server',
							'Partial: SETTINGS (effective values, so no order and no defaults) and pseudo-header order; WINDOW_UPDATE and PRIORITY are not visible and are sent as `*`. Used only when the request carries no proxy headers.'
						],
						[
							'Go `net/http` and other app servers',
							'Not available: handlers never see the HTTP/2 frames.'
						]
					]
				}
			]
		},
		{
			heading: '5. Client challenge',
			id: 'challenge',
			blocks: [
				{
					type: 'p',
					text: 'Opt-in per site. When enabled and a request on a matching route scores in the unsure band (20–60), the response asks the SDK to serve a small proof-of-work page on HTML navigations. A solved token (stored in the `_fencepost` cookie, bound to the source /24 or /48, valid 30 minutes) **subtracts 30** from the score on later requests. An invalid or expired token counts as no token, never as a block.'
				},
				{
					type: 'p',
					text: 'It raises the cost of scraping. It is not a CAPTCHA and does not claim to stop a determined adversary. Configuration: [Policies → Client challenge](/docs/policies#client-challenge).'
				}
			]
		},
		{
			heading: '6. Shared reputation',
			id: 'reputation',
			blocks: [
				{
					type: 'p',
					text: 'A separate scorer service consumes the event stream and writes aggregate reputation per network prefix (/24 or /48) and per JA4 fingerprint. Values decay with a ~2 h half-life and expire after 6 h. The decision API only reads them, caches lookups for 60 s, and skips the layer silently when Redis or a key is missing.'
				},
				{
					type: 'table',
					head: ['signal', 'weight'],
					rows: [
						['Reputation ≥ 70', '+20'],
						['Reputation 40–69', '+10']
					]
				},
				{
					type: 'p',
					text: 'Reputation uses only aggregated scores per network identifier — never raw logs — so no customer can see another customer’s traffic.'
				}
			]
		},
		{
			heading: 'Score bands',
			blocks: [
				{
					type: 'table',
					head: ['score', 'band'],
					rows: [
						['0–20', 'human'],
						['20–60', 'unsure'],
						['60–85', 'likely automation'],
						['85–100', 'confirmed']
					]
				},
				{
					type: 'p',
					text: 'The family stays `unknown` below 60 without a declared identity. The score and family map to a policy group — see [Policies](/docs/policies#groups).'
				}
			]
		},
		{
			heading: 'Fail-open guarantees',
			blocks: [
				{
					type: 'list',
					items: [
						'Panics and internal errors on `/v1/decide` return `{"verdict":"allow","reason":"error:..."}` with HTTP 200.',
						'The SDKs enforce a hard 25 ms timeout on the decide call and apply `onError` (allow, or allow-flagged) when it expires.',
						'Per-site policies are cached for 60 s and refreshed in the background; the hot path never waits, and an embedded default serves meanwhile.',
						'A broken bot-tables file never replaces a good snapshot on reload.',
						'If the API is unreachable, the SDK keeps working from its cached license and tables until the JWT expires (24 h), then becomes a pass-through no-op.'
					]
				}
			]
		}
	]
};
