import type { DocPage } from '../types';

export const privacy: DocPage = {
	slug: 'privacy',
	title: 'Privacy & data',
	group: 'Concepts',
	lead: 'What the SDK sends, what Fencepost stores and for how long. This page describes the system; it is not legal advice.',
	sources: [
		'docs/build-plan.txt',
		'infra/clickhouse/001_events.sql',
		'packages/sdk-node/README.md',
		'packages/sdk-python/README.md',
		'sim/README.md'
	],
	sections: [
		{
			heading: 'Metadata only',
			blocks: [
				{
					type: 'p',
					text: 'There is no CDN or DNS proxy: your traffic never routes through Fencepost. Per request the SDK sends a compact feature set — client IP, User-Agent, a small ordered set of headers (`accept*`, `referer`, `sec-fetch-*`), path, method and, when present, the challenge token.'
				},
				{
					type: 'p',
					text: 'No request or response bodies, no cookies other than the Fencepost token, no auth headers. When a site uses Web Bot Auth, the signature headers and the `Host` are forwarded so signatures can be verified.'
				},
				{
					type: 'p',
					text: 'Events are sampled: 1 in 10 allowed requests and every non-allow are reported.'
				}
			]
		},
		{
			heading: 'Retention and IP truncation',
			id: 'retention',
			blocks: [
				{
					type: 'list',
					items: [
						'Stored events carry the client’s network prefix — /24 for IPv4, /48 for IPv6 — not the full address.',
						'The User-Agent is stored as a hash plus the resolved family. The TLS fingerprint (JA4), ASN and country are stored as sent.',
						'Raw request events expire after 30 days (a ClickHouse TTL on the events table).',
						'Hourly rollups — counts per site, family and verdict — are kept for 13 months for long-range charts.'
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
					text: 'Shared reputation uses only aggregated scores per network identifier (IP prefix /24 or /48, and TLS fingerprint). It decays with a ~2 h half-life and expires after 6 h. No customer can see another customer’s traffic.'
				}
			]
		},
		{
			heading: 'Where data lives',
			id: 'region',
			blocks: [
				{
					type: 'p',
					text: 'Fencepost is hosted in the EU by default (Hetzner, Germany/Finland). A US point of presence is opt-in; EU customers’ events do not leave the EU unless they enable it.'
				}
			]
		},
		{
			heading: 'Roles',
			blocks: [
				{
					type: 'p',
					text: 'IP addresses and fingerprints are personal data under the GDPR. Fencepost processes them on behalf of its customers. Detection is best-effort; Fencepost is not a security guarantee.'
				}
			]
		}
	]
};
