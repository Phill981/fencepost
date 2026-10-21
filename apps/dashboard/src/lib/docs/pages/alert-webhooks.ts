import type { DocPage } from '../types';

// Written from apps/control services/webhooks.py (schema, headers, retries,
// address rules) and services/alerts.py (titles, languages); docs.test.ts
// checks the names used here against that file.

export const WEBHOOK_PAYLOAD = `{
  "schema": "fencepost.alert.v1",
  "id": "evt_5f0c2a9e4b1d7c3a8e60",
  "type": "alert.fired",
  "created_at": "2026-10-20T09:00:04Z",
  "locale": "en",
  "alert": {
    "kind": "low_confidence",
    "title": "Unsure traffic",
    "summary": "80 unsure-band requests/hour from anthropic:claudebot on /blog/* (enforced)",
    "fired_at": "2026-10-20T09:00:00Z",
    "site": { "id": "site_2b7c…", "name": "Shop" },
    "dashboard_url": "https://app.fencepost.example/blocked",
    "data": {
      "family": "anthropic:claudebot",
      "route": "/blog/*",
      "count": 80,
      "threshold": 50,
      "sample_request_id": "req_9d1e…"
    }
  }
}`;

export const VERIFY_PYTHON = `import hashlib, hmac, time

def verify(secret: str, headers, body: bytes, tolerance: int = 300) -> bool:
    ts = headers["X-Fencepost-Timestamp"]
    if abs(time.time() - int(ts)) > tolerance:
        return False  # too old: a replay
    expected = hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()
    signatures = [p.strip()[3:] for p in headers["X-Fencepost-Signature"].split(",")
                  if p.strip().startswith("v1=")]
    return any(hmac.compare_digest(expected, s) for s in signatures)`;

export const VERIFY_NODE = `import { createHmac, timingSafeEqual } from 'node:crypto';

export function verify(secret: string, headers: Headers, body: string, tolerance = 300): boolean {
  const ts = headers.get('x-fencepost-timestamp') ?? '';
  if (Math.abs(Date.now() / 1000 - Number(ts)) > tolerance) return false; // a replay
  const expected = createHmac('sha256', secret).update(\`\${ts}.\${body}\`).digest();
  return (headers.get('x-fencepost-signature') ?? '')
    .split(',')
    .map((p) => p.trim())
    .filter((p) => p.startsWith('v1='))
    .some((p) => {
      const got = Buffer.from(p.slice(3), 'hex');
      return got.length === expected.length && timingSafeEqual(got, expected);
    });
}`;

export const alertWebhooks: DocPage = {
	slug: 'alert-webhooks',
	title: 'Alert webhooks',
	group: 'Reference',
	lead: 'Send every alert — rule alerts and the system alerts (unsure traffic, weekly digest, anomalies, content theft) — to your own HTTPS endpoint as a signed JSON POST.',
	sources: [
		'apps/control/src/fencepost_control/services/webhooks.py',
		'apps/control/src/fencepost_control/services/alerts.py',
		'apps/control/src/fencepost_control/api/dashboard_alerts.py'
	],
	sections: [
		{
			heading: 'Set up a webhook',
			blocks: [
				{
					type: 'list',
					ordered: true,
					items: [
						'Open **Alerts**, choose **Webhook (signed JSON)** under Destinations, paste the HTTPS URL of your endpoint and add it.',
						'Copy the signing secret (`whsec_…`). It is shown only this once; Fencepost keeps it encrypted.',
						'Pick the webhook in the rules that should use it. System alerts are picked under **Edit**, next to or instead of the email to the organization owner.',
						'Press **Send test (signed POST)**: your endpoint gets an `alert.test` event, and the **Delivery log** shows the answer.'
					]
				},
				{
					type: 'p',
					text: 'Webhook destinations follow the same plan as the other alert destinations (Starter and up). Owners and admins add, test and rotate them; every member can read the delivery log.'
				}
			]
		},
		{
			heading: 'The request',
			blocks: [
				{
					type: 'p',
					text: 'One `POST` per alert with `Content-Type: application/json` and these headers:'
				},
				{
					type: 'table',
					head: ['Header', 'Value'],
					rows: [
						['`X-Fencepost-Event`', '`alert.fired`, or `alert.test` for a test send'],
						[
							'`X-Fencepost-Delivery`',
							'the event `id`; the same on every retry, so you can drop duplicates'
						],
						['`X-Fencepost-Timestamp`', 'Unix seconds when this attempt was signed'],
						[
							'`X-Fencepost-Signature`',
							'`v1=<hex>`: HMAC-SHA256 of `<timestamp>.<raw body>` under your secret; two entries during a rotation'
						],
						['`User-Agent`', '`Fencepost-Webhooks/1`']
					]
				},
				{
					type: 'p',
					text: 'Answer with any `2xx` within 10 seconds. The body of your answer is ignored.'
				}
			]
		},
		{
			heading: 'Payload',
			blocks: [
				{
					type: 'p',
					text: 'The body follows the versioned schema `fencepost.alert.v1`. New fields may be added within a version; a field is never removed or changes its meaning without a new `schema` value.'
				},
				{ type: 'code', lang: 'json', code: WEBHOOK_PAYLOAD, title: 'alert.fired' },
				{
					type: 'table',
					head: ['Field', 'Meaning'],
					rows: [
						['`schema`', 'always `fencepost.alert.v1` for this shape'],
						['`id`', 'event id (`evt_…`), unique per alert and destination'],
						['`type`', '`alert.fired` or `alert.test`'],
						['`created_at`', 'when the event was built (UTC, ISO 8601)'],
						[
							'`locale`',
							"`en` or `de`: the organization owner's language, used for `title` and `summary`"
						],
						[
							'`alert.kind`',
							'`new_family`, `spike`, `block_rate`, `low_confidence`, `weekly_digest`, `anomaly`, `content_theft` or `test`'
						],
						['`alert.title`, `alert.summary`', 'the alert in words, for a chat message or ticket'],
						['`alert.fired_at`', 'when the rule or scan fired (UTC)'],
						['`alert.site`', '`id` and `name` of the site'],
						['`alert.dashboard_url`', 'where to look at it in Fencepost'],
						[
							'`alert.data`',
							'the numbers behind the alert, per kind; `anomaly` and `content_theft` carry `items` (one per finding), `weekly_digest` the week'
						]
					]
				}
			]
		},
		{
			heading: 'Verify the signature',
			blocks: [
				{
					type: 'p',
					text: 'Compute the HMAC over the timestamp, a dot and the raw request body exactly as received (before any JSON parsing), compare in constant time with each `v1=` value, and refuse timestamps more than five minutes away from your clock.'
				},
				{ type: 'code', lang: 'python', code: VERIFY_PYTHON, title: 'Python' },
				{ type: 'code', lang: 'ts', code: VERIFY_NODE, title: 'Node.js / TypeScript' },
				{
					type: 'note',
					tone: 'warn',
					text: 'Without the timestamp check a captured request could be replayed later. Store the `X-Fencepost-Delivery` ids you processed if replays inside the five minutes matter to you.'
				}
			]
		},
		{
			heading: 'Rotating the secret',
			blocks: [
				{
					type: 'p',
					text: '**Rotate secret** on the Alerts screen creates a new secret and shows it once. For 24 hours every request is signed with the new and the previous secret (two `v1=` entries), so you can update your endpoint without losing an alert.'
				}
			]
		},
		{
			heading: 'Retries and the delivery log',
			blocks: [
				{
					type: 'list',
					items: [
						'Network errors, timeouts and the answers `408`, `429` and `5xx` are retried: after about 2 s, 10 s, 1 min, 5 min, 30 min, 2 h and 6 h (each ±20 %), at most 8 attempts within 24 hours. Every other answer is final. Every attempt carries the same `X-Fencepost-Delivery` id.',
						'A redirect (`3xx`) is never followed and counts as a failed delivery: point the destination at the final URL.',
						'Test sends are tried once.',
						'The **Delivery log** keeps the last 50 attempts per webhook: time, event, attempt, the HTTP status or error, the state (pending, retrying with the next try, retried, delivered, failed) and how long it took.',
						'Webhook deliveries are queued in the database in the same step that records the alert, so a restart or a crash does not lose them: the next control plane picks them up. With several control planes, each delivery is taken by one of them. Delivery is at least once — drop duplicates by the delivery id.'
					]
				}
			]
		},
		{
			heading: 'Which addresses are allowed',
			blocks: [
				{
					type: 'p',
					text: 'Fencepost only sends webhooks to the public internet, so a destination cannot be used to reach the network Fencepost runs in.'
				},
				{
					type: 'list',
					items: [
						'`https://` only, without a user name or password in the URL.',
						'No private, loopback, link-local, carrier-grade NAT, multicast or reserved addresses — IPv4 and IPv6, including IPv4 addresses written as IPv6 (`::ffff:10.0.0.1`, 6to4, NAT64). Names like `localhost`, `*.local` or `*.internal` are refused as well.',
						'The host is resolved when you save the destination and again on every connection; if any address it resolves to is not public, nothing is sent. Fencepost connects to the address it checked, so a DNS answer that changes in between cannot redirect the request.',
						'Proxy settings from the environment are ignored; connections time out after 5 seconds, the whole request after 10.'
					]
				}
			]
		},
		{
			heading: 'Languages and other destinations',
			blocks: [
				{
					type: 'p',
					text: "Slack messages and webhook texts are written in the organization owner's language (German or English), like the emails. Emails to the owner follow the owner's notification settings (Settings → Notifications); Slack and webhooks belong to the organization and have no per-person switch."
				}
			]
		}
	]
};
