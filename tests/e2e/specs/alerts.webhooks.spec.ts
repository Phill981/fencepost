import { expect, test } from '@playwright/test';
import { createHmac } from 'node:crypto';
import { createServer, type IncomingHttpHeaders, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { Api } from '../support/api';

/**
 * A generic webhook end to end: create it, keep the secret shown once, send a
 * signed test to a local receiver, read the delivery log. The control plane of
 * this suite runs with FENCEPOST_WEBHOOK_ALLOW_PRIVATE (dev/test only), so it
 * may post to 127.0.0.1 over http; the address rules themselves are pytest's.
 */

interface Received {
	headers: IncomingHttpHeaders;
	body: string;
}

let server: Server;
let received: Received[] = [];
let port = 0;

test.beforeAll(async () => {
	server = createServer((req, res) => {
		let body = '';
		req.on('data', (chunk) => (body += chunk));
		req.on('end', () => {
			received.push({ headers: req.headers, body });
			res.writeHead(204).end();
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
	await new Api(page.request).account('webhooks');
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
