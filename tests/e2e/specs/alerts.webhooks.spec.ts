import { expect, test } from '@playwright/test';
import { createHmac } from 'node:crypto';
import { createServer, type IncomingHttpHeaders, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { Api, fireWebhookAlert } from '../support/api';

/**
 * A generic webhook end to end: create it, keep the secret shown once, send a
 * signed test to a local receiver, read the delivery log. Fired alerts go
 * through the durable queue (support/fire_webhook_alert.py queues one, the
 * running control plane's worker sends it). The control plane of this suite
 * runs with FENCEPOST_WEBHOOK_ALLOW_PRIVATE (dev/test only), so it may post to
 * 127.0.0.1 over http; the address rules themselves are pytest's.
 */

interface Received {
	url: string;
	headers: IncomingHttpHeaders;
	body: string;
}

let server: Server;
let received: Received[] = [];
let port = 0;
let siteId = '';

/** /flaky answers 503 once, /down always 503, /gone 410, anything else 204. */
function status(url: string): number {
	if (url === '/flaky') return received.filter((r) => r.url === url).length === 1 ? 503 : 204;
	if (url === '/down') return 503;
	if (url === '/gone') return 410;
	return 204;
}

test.beforeAll(async () => {
	server = createServer((req, res) => {
		let body = '';
		req.on('data', (chunk) => (body += chunk));
		req.on('end', () => {
			const url = req.url ?? '/';
			received.push({ url, headers: req.headers, body });
			res.writeHead(status(url)).end();
		});
	});
	await new Promise<void>((done) => server.listen(0, '127.0.0.1', done));
	port = (server.address() as AddressInfo).port;
});

test.afterAll(async () => {
	await new Promise((done) => server.close(done));
});

test.beforeEach(async ({ page }) => {
	received = [];
	siteId = (await new Api(page.request).account('webhooks')).site.id;
	await page.goto('/alerts');
	await expect(page.getByRole('heading', { name: 'Alerts', level: 1 })).toBeVisible();
});

function signatureOk(secret: string, r: Received): boolean {
	const ts = String(r.headers['x-fencepost-timestamp']);
	const expected = createHmac('sha256', secret).update(`${ts}.${r.body}`).digest('hex');
	const sigs = String(r.headers['x-fencepost-signature'])
		.split(',')
		.map((s) => s.trim().replace(/^v1=/, ''));
	return sigs.includes(expected) && Math.abs(Date.now() / 1000 - Number(ts)) < 300;
}

test('create a webhook, send a signed test to a local receiver, read the delivery log', async ({
	page
}) => {
	const dests = page.getByRole('region', { name: 'Destinations' });
	await dests.getByLabel('Destination kind').selectOption('webhook');
	await expect(dests.getByText('one signed JSON POST per alert')).toBeVisible();
	await dests.getByLabel('Destination target').fill(`http://127.0.0.1:${port}/fencepost`);
	await dests.getByLabel('Destination label').fill('Receiver');
	await dests.getByRole('button', { name: 'Add destination' }).click();

	const shown = dests.getByRole('region', { name: 'Signing secret for Webhook Receiver' });
	await expect(shown).toBeVisible();
	const secret = (await shown.getByTestId('webhook-secret').textContent())!.trim();
	expect(secret).toMatch(/^whsec_/);
	await shown.getByRole('button', { name: 'Done' }).click();
	await expect(shown).toBeHidden();
	await expect(dests.getByText(secret)).toHaveCount(0); // never shown again

	const row = dests.getByRole('row', { name: /Webhook/ });
	await expect(row).toContainText(`127.0.0.1:${port}/fencepost`);
	await row.getByRole('button', { name: 'Send test (signed POST)' }).click();
	await expect(
		dests.getByText('Test sent: Your endpoint accepted the signed test event.')
	).toBeVisible();

	expect(received).toHaveLength(1);
	const hit = received[0];
	expect(hit.headers['x-fencepost-event']).toBe('alert.test');
	expect(hit.headers['user-agent']).toBe('Fencepost-Webhooks/1');
	expect(signatureOk(secret, hit)).toBe(true);
	const event = JSON.parse(hit.body);
	expect(event.schema).toBe('fencepost.alert.v1');
	expect(event.type).toBe('alert.test');
	expect(event.id).toBe(hit.headers['x-fencepost-delivery']);
	expect(event.alert.kind).toBe('test');

	await row.getByRole('button', { name: 'Delivery log' }).click();
	const log = dests.getByRole('table', { name: 'Delivery log of Webhook Receiver' });
	await expect(log.getByRole('row')).toHaveCount(2); // header + one attempt
	await expect(log.getByRole('row').nth(1)).toContainText('alert.test');
	await expect(log.getByRole('row').nth(1)).toContainText('HTTP 204');

	// Rotation: a new secret, shown once; both sign during the grace day.
	await row.getByRole('button', { name: 'Rotate secret' }).click();
	await dests.getByRole('button', { name: 'Rotate secret' }).last().click();
	const rotated = dests.getByRole('region', { name: 'Signing secret for Webhook Receiver' });
	const fresh = (await rotated.getByTestId('webhook-secret').textContent())!.trim();
	expect(fresh).not.toBe(secret);
	await expect(rotated).toContainText('The previous secret keeps signing until');
	await row.getByRole('button', { name: 'Send test (signed POST)' }).click();
	await expect(log.getByRole('row')).toHaveCount(3);
	expect(received).toHaveLength(2);
	expect(signatureOk(fresh, received[1])).toBe(true);
	expect(signatureOk(secret, received[1])).toBe(true);
});

test('a system alert can go to the webhook instead of the owner', async ({ page }) => {
	const dests = page.getByRole('region', { name: 'Destinations' });
	await dests.getByLabel('Destination kind').selectOption('webhook');
	await dests.getByLabel('Destination target').fill(`http://127.0.0.1:${port}/system`);
	await dests.getByLabel('Destination label').fill('Ops hook');
	await dests.getByRole('button', { name: 'Add destination' }).click();
	await dests.getByRole('button', { name: 'Done' }).click();

	const rules = page.getByRole('region', { name: 'Rules' });
	const anomaly = rules.getByRole('row', { name: /Traffic anomaly/ });
	await expect(anomaly).toContainText('organization owner (email)');
	await anomaly.getByRole('button', { name: 'Edit' }).click();
	const drawer = page.getByRole('dialog', { name: 'Edit: Traffic anomaly' });
	await drawer.getByLabel('organization owner (email)').uncheck();
	await drawer.getByRole('button', { name: 'Save' }).click();
	await expect(drawer.getByRole('alert')).toContainText('Pick at least one destination');
	await drawer.getByLabel('Webhook Ops hook').check();
	await drawer.getByRole('button', { name: 'Save' }).click();
	await expect(drawer).toBeHidden();
	await expect(anomaly).toContainText('Webhook Ops hook');
	await expect(anomaly).not.toContainText('organization owner');
	await page.reload();
	await expect(rules.getByRole('row', { name: /Traffic anomaly/ })).toContainText(
		'Webhook Ops hook'
	);
});

interface Delivery {
	eventId: string;
	attempt: number;
	state: string;
}

async function webhookId(api: Api, label: string): Promise<string> {
	const dests = await api.send<{ id: string; kind: string; label: string | null }[]>(
		'GET',
		`/api/v1/alerts/destinations?site=${siteId}`
	);
	return dests.find((d) => d.kind === 'webhook' && d.label === label)!.id;
}

function deliveries(api: Api, id: string): Promise<Delivery[]> {
	return api.send<Delivery[]>('GET', `/api/v1/alerts/destinations/${id}/deliveries?site=${siteId}`);
}

test('a fired alert goes through the queue: retried after a 503, delivered with the same id', async ({
	page
}) => {
	const api = new Api(page.request);
	const dests = page.getByRole('region', { name: 'Destinations' });
	await dests.getByLabel('Destination kind').selectOption('webhook');
	await dests.getByLabel('Destination target').fill(`http://127.0.0.1:${port}/flaky`);
	await dests.getByLabel('Destination label').fill('Queue');
	await dests.getByRole('button', { name: 'Add destination' }).click();
	const shown = dests.getByRole('region', { name: 'Signing secret for Webhook Queue' });
	const secret = (await shown.getByTestId('webhook-secret').textContent())!.trim();
	await shown.getByRole('button', { name: 'Done' }).click();

	const id = await webhookId(api, 'Queue');
	const eventId = fireWebhookAlert(id);
	expect(eventId).toMatch(/^evt_/);
	await expect
		.poll(async () => (await deliveries(api, id)).map((d) => `${d.attempt}:${d.state}`), {
			timeout: 30_000
		})
		.toEqual(['2:delivered', '1:retried']);

	const hits = received.filter((r) => r.url === '/flaky');
	expect(hits).toHaveLength(2);
	for (const hit of hits) {
		expect(hit.headers['x-fencepost-event']).toBe('alert.fired');
		expect(hit.headers['x-fencepost-delivery']).toBe(eventId); // the same id on the retry
		expect(signatureOk(secret, hit)).toBe(true);
	}
	const event = JSON.parse(hits[1].body);
	expect(event.id).toBe(eventId);
	expect(event.alert.kind).toBe('spike');
	expect(event.alert.data).toEqual({ decisions: 900, trailing_avg: 100 });

	const row = dests.getByRole('row', { name: /Webhook Queue/ });
	await row.getByRole('button', { name: 'Delivery log' }).click();
	const log = dests.getByRole('table', { name: 'Delivery log of Webhook Queue' });
	await expect(log.getByRole('row')).toHaveCount(3);
	await expect(log.getByRole('row').nth(1)).toContainText('alert.fired');
	await expect(log.getByRole('row').nth(1)).toContainText('HTTP 204');
	await expect(log.getByRole('row').nth(1)).toContainText('delivered');
	await expect(log.getByRole('row').nth(2)).toContainText('HTTP 503');
	await expect(log.getByRole('row').nth(2)).toContainText('retried');
});

test('the delivery log shows alerts still retrying and alerts that failed', async ({ page }) => {
	const api = new Api(page.request);
	for (const [label, path] of [
		['Down', '/down'],
		['Gone', '/gone']
	]) {
		await api.send('POST', `/api/v1/alerts/destinations?site=${siteId}`, {
			kind: 'webhook',
			target: `http://127.0.0.1:${port}${path}`,
			label
		});
	}
	const down = await webhookId(api, 'Down');
	const gone = await webhookId(api, 'Gone');
	fireWebhookAlert(down);
	fireWebhookAlert(gone);
	await expect
		.poll(async () => (await deliveries(api, down)).map((d) => d.state)[0], { timeout: 30_000 })
		.toBe('retrying');
	await expect
		.poll(async () => (await deliveries(api, gone)).map((d) => `${d.attempt}:${d.state}`), {
			timeout: 30_000
		})
		.toEqual(['1:failed']);

	await page.reload();
	const dests = page.getByRole('region', { name: 'Destinations' });
	await dests
		.getByRole('row', { name: /Webhook Down/ })
		.getByRole('button', { name: 'Delivery log' })
		.click();
	const downLog = dests.getByRole('table', { name: 'Delivery log of Webhook Down' });
	await expect(downLog.getByRole('row').nth(1)).toContainText('HTTP 503');
	await expect(downLog.getByRole('row').nth(1)).toContainText('retrying, next try');
	await expect(dests.getByText('Alerts are queued and retried for up to 24 hours')).toBeVisible();

	await dests
		.getByRole('row', { name: /Webhook Gone/ })
		.getByRole('button', { name: 'Delivery log' })
		.click();
	const goneLog = dests.getByRole('table', { name: 'Delivery log of Webhook Gone' });
	await expect(goneLog.getByRole('row')).toHaveCount(2);
	await expect(goneLog.getByRole('row').nth(1)).toContainText('HTTP 410');
	await expect(goneLog.getByRole('row').nth(1)).toContainText('failed');

	// Deleting the destination drops its queued alerts (no endless retries).
	await api.send('DELETE', `/api/v1/alerts/destinations/${down}?site=${siteId}`);
	expect(received.filter((r) => r.url === '/gone')).toHaveLength(1); // a 410 is final
});
