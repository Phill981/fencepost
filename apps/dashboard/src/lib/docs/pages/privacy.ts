import type { DocPage } from '../types';

export const privacy: DocPage = {
	slug: 'privacy',
	title: 'Privacy & data',
	group: 'Concepts',
	lead: 'What the SDK sends, what Fencepost stores, what it publishes and for how long. This page describes the system; it is not legal advice.',
	sources: [
		'infra/clickhouse/001_events.sql',
		'infra/clickhouse/002_referer.sql',
		'services/decide/internal/events/normalize.go',
		'packages/sdk-node/src/events.ts',
		'packages/sdk-python/src/fencepost/events.py',
		'packages/sdk-go/events.go',
		'apps/control/src/fencepost_control/services/report.py',
		'services/scorer/src/fencepost_scorer/reputation.py',
		'apps/control/src/fencepost_control/models/__init__.py'
	],
	sections: [
		{
			heading: 'Metadata only',
			blocks: [
				{
					type: 'p',
					text: 'There is no CDN or DNS proxy: your traffic never routes through Fencepost. Per request the SDK sends a compact feature set to the decision API — client IP, User-Agent, a small ordered set of headers (`accept*`, `referer`, `sec-fetch-*`), path, method and, when present, the challenge token.'
				},
				{
					type: 'p',
					text: 'No request or response bodies, no cookies other than the Fencepost token, no auth headers. When a request is signed with Web Bot Auth, the signature headers, the `Host` and the query string are forwarded so the signature can be verified; unsigned requests send the bare path.'
				},
				{
					type: 'p',
					text: 'Separately, the SDK reports a sampled stream of **events** for the dashboard. The rest of this page is about what those events contain and what happens to them.'
				}
			]
		},
		{
			heading: 'What an event row contains',
			id: 'event-rows',
			blocks: [
				{
					type: 'p',
					text: 'The SDKs post their own compact rows (listed per SDK under "Events and privacy" in the [Node](/docs/nextjs#events-and-privacy), [Python](/docs/fastapi#events-and-privacy) and [Go](/docs/go#events-and-privacy) docs). The decision API maps each one onto the analytics table before it is stored. A stored row has exactly these columns:'
				},
				{
					type: 'table',
					head: ['column', 'content'],
					rows: [
						['`ts`', 'time of the request (millisecond precision)'],
						['`site_id`', 'the site of the license that posted the event'],
						['`request_id`', 'the SDK’s request id'],
						['`route`', 'request path without query string or fragment'],
						['`method`, `status`', 'HTTP method; status (the SDKs do not report it, so it is 0)'],
						['`family`, `verified`, `score`, `verdict`, `mode`', 'the decision'],
						['`ip_prefix`', 'the client’s /24 (IPv4) or /48 (IPv6) network, never the address'],
						[
							'`ua_hash`',
							'first 8 bytes of a keyed HMAC-SHA-256 of the User-Agent (a pseudonym: not reversible without the deployment key)'
						],
						['`asn`, `country`, `ja4`, `latency_us`', 'empty for SDK events (no SDK reports them)'],
						['`fastpath`', '1 when the SDK decided locally'],
						['`referer_host`', 'host of a cross-site Referer, or empty'],
						['`sample_rate`', 'how many requests the row stands for']
					]
				},
				{
					type: 'p',
					text: 'Fields the SDKs send but that are not stored: the raw `ip` and `ua`, `flagged`, `raw_tool` (Python), and `source` beyond the fast-path bit. Of the SDKs, only Python reports `verified`; Node and Go rows are stored with `verified = 0`.'
				}
			]
		},
		{
			heading: 'Raw IPs and User-Agents',
			id: 'ip-and-ua',
			blocks: [
				{
					type: 'p',
					text: 'The raw client IP and User-Agent never reach the analytics store. The decision API reduces them at ingest (`POST /v1/events`), before the row is queued: the IP becomes its /24 or /48 network prefix, the User-Agent a 64-bit hash. The family resolved from the User-Agent is stored next to the hash.'
				},
				{
					type: 'p',
					text: 'The decision call itself (`POST /v1/decide`) does receive the full IP and User-Agent, because verdicts depend on them. The SDK caches verdicts in memory per IP, User-Agent, method and path for the verdict TTL.'
				}
			]
		},
		{
			heading: 'Referer: host only',
			id: 'referer',
			blocks: [
				{
					type: 'p',
					text: 'To count visits that arrive from AI assistants, events carry `referer_host`: only the host of the `Referer` header, and only for cross-site referrals.'
				},
				{
					type: 'list',
					items: [
						'Lowercased, without scheme, port, path, query, fragment, userinfo, trailing dot or leading `www.`. Only `http` and `https` referers count.',
						'Empty when the Referer is missing, unparsable, or points at the request’s own host (`x-forwarded-host`, else `host`): same-site navigation is not a referral.',
						'The decision API reduces the value to a bare host again, even if a producer sends a full URL.',
						'The Node, Python and Go SDKs and the Cloudflare Worker template all send it.'
					]
				}
			]
		},
		{
			heading: 'Site pinning',
			id: 'site-pinning',
			blocks: [
				{
					type: 'p',
					text: 'Every event is stored under the site of the license that posted it. The decision API overwrites whatever `site` the row claims, so one site’s key cannot write events into another site’s analytics.'
				}
			]
		},
		{
			heading: 'Sampling and weighted counts',
			id: 'sampling',
			blocks: [
				{
					type: 'p',
					text: 'The SDKs keep one plain allow in ten and every non-allow. Node and Go also keep every flagged allow (`onError: "allow-flagged"`); Python samples those like any other allow.'
				},
				{
					type: 'p',
					text: 'Each kept row carries `sample_rate`: 10 for a sampled allow, 1 for everything else. The decision API clamps it to 1..1000. Request counts sum `sample_rate` instead of counting rows, so a sampled allow counts as the ten requests it stands for.'
				},
				{
					type: 'note',
					tone: 'warn',
					text: 'Every SDK and the Cloudflare Worker template send `sample_rate`. Rows stored before the `sample_rate` column existed weigh 1, so allowed traffic from that period stays under-counted about 10x.'
				}
			]
		},
		{
			heading: 'Retention',
			id: 'retention',
			blocks: [
				{
					type: 'list',
					items: [
						'Raw request events expire after 30 days (a ClickHouse TTL on the events table).',
						'An hourly rollup (row counts per site, family and verdict) is kept for 13 months.',
						'Shared-reputation entries expire after 6 hours (see below).'
					]
				}
			]
		},
		{
			heading: 'Public bot report',
			id: 'public-report',
			blocks: [
				{
					type: 'p',
					text: 'A site owner or admin can publish a shareable report of the site’s bot traffic (Settings → Public report). It is **off** until someone creates a share link, and anyone holding the link can read the report without signing in.'
				},
				{
					type: 'list',
					items: [
						'**Published:** the site’s first domain (or "A Fencepost site" when the name is hidden), the window (7 or 30 days), the total request count rounded to 2 significant figures, and shares: automated, per traffic class, top 10 automated families (public catalog name, operator and purpose only), blocked, and crawler impersonators.',
						'Shares show one decimal from 1% up; anything smaller shows as "<1%", never as a small exact figure.',
						'**Never published:** routes or paths, IPs or prefixes, ASNs, countries, TLS fingerprints, User-Agents, exact counts, policy contents or actions, site or org ids, the link token.',
						'**Revocable:** deleting the share makes the link answer 404 at once (revocation is checked on every request). Creating a new link revokes the old one. Downstream HTTP caches may keep a copy for up to 5 minutes.',
						'The token is shown once; only its SHA-256 is stored.'
					]
				}
			]
		},
		{
			heading: 'Cookies',
			blocks: [
				{
					type: 'p',
					text: 'Fencepost sets no cookies on your visitors unless you enable the [client challenge](/docs/policies#client-challenge). Then a single `_fencepost` token holds the solved proof-of-work: bound to the visitor’s network prefix and valid for 30 minutes.'
				}
			]
		},
		{
			heading: 'Shared reputation',
			blocks: [
				{
					type: 'p',
					text: 'Shared reputation uses only aggregated scores per network identifier: IP prefix (/24 or /48), ASN and TLS fingerprint. Counters are weighted by `sample_rate`, decay with a ~2 h half-life and expire after 6 h. No customer can see another customer’s traffic.'
				}
			]
		},
		{
			heading: 'Where data lives',
			id: 'region',
			blocks: [
				{
					type: 'p',
					text: 'Every site has a data region: `eu` (the default) or `us` (opt-in, chosen when the site is created or under Settings → Data). The region decides which analytics store holds the site’s events, and the software enforces it on every write and read:'
				},
				{
					type: 'list',
					items: [
						'The license the SDK fetches names the site’s region, and the decision API writes each event batch (and each pay-per-crawl ledger row) only to that region’s store: its ClickHouse and, with the Kafka pipeline, its own topic and scorer.',
						'If a region has no store configured, its events are dropped and counted. They are never written to another region instead.',
						'The dashboard, reports, alerts and digests read each site only from its own region’s store. Views over several sites (portfolio, client reports) ask each region about its own sites and combine the totals.',
						'Shared reputation is kept per region: a region’s scorer writes it to that region’s store, and decisions for a site only look up its own region’s reputation.'
					]
				},
				{
					type: 'p',
					text: 'A site’s region is fixed once its key has been used or anything has been stored, because changing it would split the site’s history across two stores. Moving an existing site to another region is not supported: create a new site in the other region instead.'
				},
				{
					type: 'note',
					tone: 'warn',
					text: '**What residency does not cover yet.** It covers stored analytics. It does not cover the request path: a decision is made by whichever decision API the SDK calls, and its short-lived counters (rate limits, behaviour, metering, minutes to hours) live there. Running a decision API per region is a deployment choice, not something the software enforces. Benchmarks may compare sites across regions, using only per-site percentages. The control plane is a single deployment that reads each region’s store when you open a view, and keeps what it reads only in short-lived memory caches. The optional feature log for model training writes to the `eu` store only. The repository ships a local lab with an `eu` and a `us` store, not production hosting, so where each region physically runs depends on the deployment.'
				}
			]
		},
		{
			heading: 'Roles',
			blocks: [
				{
					type: 'p',
					text: 'IP addresses and fingerprints are personal data under the GDPR. Fencepost processes them on behalf of its customers, under a data processing agreement: see [Trust & security](/docs/trust#dpa). Detection is best-effort; Fencepost is not a security guarantee.'
				}
			]
		}
	]
};
