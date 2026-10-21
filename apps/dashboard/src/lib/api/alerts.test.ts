import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import {
	OWNER,
	addableKinds,
	alertsApi,
	deliveredLabel,
	deliveryOutcome,
	deliveryState,
	destinationError,
	destinationName,
	eventsQuery,
	parseThreshold,
	resetDemo,
	testLabel,
	type ThresholdSpec
} from './alerts';
import type { WebhookDelivery } from '../types';
import { selectSite } from './site';
import { setLocale } from '../i18n/locale.svelte';
import { setDisplayTimeZone } from '../utils/format';

const MULT: ThresholdSpec = {
	label: 'Multiplier',
	unit: '×',
	default: 3,
	min: 1.1,
	max: 100,
	step: 0.1,
	integer: false
};
const COUNT: ThresholdSpec = {
	...MULT,
	label: 'Requests per hour',
	min: 1,
	max: 100000,
	integer: true
};

describe('threshold parsing', () => {
	it('blank means the default', () => {
		expect(parseThreshold(MULT, '  ')).toEqual({ value: null, error: null });
	});
	it('enforces range, number and integer rules', () => {
		expect(parseThreshold(MULT, '2.5')).toEqual({ value: 2.5, error: null });
		expect(parseThreshold(MULT, '1').error).toMatch(/between 1.1 and 100/);
		expect(parseThreshold(MULT, 'abc').error).toMatch(/number/);
		expect(parseThreshold(COUNT, '12.5').error).toMatch(/whole number/);
		expect(parseThreshold(null, '3').error).toMatch(/no adjustable/);
	});
});

describe('destination validation', () => {
	it('emails', () => {
		expect(destinationError('email', '')).toMatch(/Enter/);
		expect(destinationError('email', 'ops@acme')).toMatch(/valid/);
		expect(destinationError('email', 'ops@acme.dev')).toBeNull();
	});
	it('slack incoming webhooks', () => {
		expect(destinationError('slack', 'not a url')).toMatch(/not a URL/);
		expect(destinationError('slack', 'http://hooks.slack.com/services/T/B/x')).toMatch(/https/);
		expect(destinationError('slack', 'https://hooks.slack.com/api/chat')).toMatch(/services/);
		expect(destinationError('slack', 'https://hooks.slack.com/services/T0/B0/abc')).toBeNull();
	});
});

describe('webhook destinations', () => {
	it('catches obvious URL mistakes; the server judges the address', () => {
		expect(destinationError('webhook', '')).toMatch(/HTTPS URL/);
		expect(destinationError('webhook', 'not a url')).toMatch(/not a URL/);
		expect(destinationError('webhook', 'ftp://hooks.example.com/x')).toMatch(/not a URL/);
		expect(destinationError('webhook', 'https://u:p@hooks.example.com/x')).toMatch(/password/);
		expect(destinationError('webhook', 'https://hooks.example.com/fencepost')).toBeNull();
	});

	it('names, labels and log outcomes', () => {
		const d = {
			id: 'dst_w',
			kind: 'webhook' as const,
			target: 'hooks.example.com/in?…',
			label: null,
			enabled: true,
			createdAt: null,
			rules: 0
		};
		expect(destinationName(d)).toBe('Webhook hooks.example.com/in?…');
		expect(destinationName({ ...d, label: 'Ops' })).toBe('Webhook Ops');
		expect(deliveredLabel('webhook:hooks.example.com/in')).toBe('Webhook hooks.example.com/in');
		expect(testLabel('webhook')).toBe('Send test (signed POST)');
		const base: WebhookDelivery = {
			id: 'whd_1',
			at: '2026-10-20T10:00:00Z',
			eventId: 'evt_1',
			eventType: 'alert.fired',
			kind: 'spike',
			attempt: 1,
			ok: true,
			statusCode: 204,
			error: null,
			durationMs: 31,
			state: 'delivered',
			nextAttemptAt: null
		};
		expect(deliveryOutcome(base)).toBe('HTTP 204');
		expect(deliveryOutcome({ ...base, ok: false, statusCode: 302, error: 'HTTP 302' })).toBe(
			'HTTP 302 (redirect not followed)'
		);
		expect(deliveryOutcome({ ...base, ok: false, statusCode: null, error: 'timeout' })).toBe(
			'timed out'
		);
		expect(
			deliveryOutcome({ ...base, ok: false, statusCode: null, error: 'blocked: private' })
		).toBe('blocked: not a public address');
	});

	it('words the queue state of a delivery, in English and German', () => {
		setDisplayTimeZone('UTC');
		const base: WebhookDelivery = {
			id: 'whd_1',
			at: '2026-10-20T10:00:00Z',
			eventId: 'evt_1',
			eventType: 'alert.fired',
			kind: 'spike',
			attempt: 1,
			ok: false,
			statusCode: 503,
			error: 'HTTP 503',
			durationMs: 31,
			state: 'retrying',
			nextAttemptAt: '2026-10-20T10:00:10Z'
		};
		const queued = {
			...base,
			attempt: 0,
			statusCode: null,
			error: null,
			state: 'pending' as const
		};
		try {
			expect(deliveryState(base)).toBe('retrying, next try 20/10/2026, 10:00');
			expect(deliveryState({ ...base, state: 'retried' })).toBe('retried');
			expect(deliveryState({ ...base, state: 'failed', nextAttemptAt: null })).toBe('failed');
			expect(deliveryState({ ...base, ok: true, state: 'delivered' })).toBe('delivered');
			expect(deliveryState(queued)).toBe('pending');
			expect(deliveryOutcome(queued)).toBe('—');
			expect(deliveryOutcome({ ...queued, state: 'failed', error: 'destination paused' })).toBe(
				'destination paused'
			);
			setLocale('de');
			expect(deliveryState(base)).toBe('wird wiederholt, nächster Versuch 20.10.26, 10:00');
			expect(deliveryState({ ...base, state: 'failed' })).toBe('fehlgeschlagen');
			expect(deliveryState(queued)).toBe('ausstehend');
		} finally {
			setLocale('en');
			setDisplayTimeZone(null);
		}
	});
});

describe('labels and queries', () => {
	it('reads delivered entries', () => {
		expect(deliveredLabel('email:ops@acme.dev')).toBe('ops@acme.dev');
		expect(deliveredLabel('slack:hooks.slack.com/services/…ABCD')).toBe('Slack …ABCD');
		expect(deliveredLabel('pagerduty')).toBe('pagerduty');
	});
	it('builds event filters', () => {
		expect(eventsQuery({})).toBe('?limit=25');
		expect(
			eventsQuery({ kind: 'spike', days: 7, undelivered: true, before: '2026-10-01T00:00:00Z' })
		).toBe('?kind=spike&days=7&undelivered=true&before=2026-10-01T00%3A00%3A00Z&limit=25');
	});
	it('offers system kinds only once', async () => {
		const kinds = await alertsApi.kinds();
		const names = addableKinds(kinds, await alertsApi.rules()).map((k) => k.kind);
		expect(names).toEqual(['new_family', 'spike', 'block_rate_change']);
		expect(addableKinds(kinds, []).length).toBe(7);
	});
});

describe('demo store', () => {
	beforeEach(() => {
		envMock.PUBLIC_CONTROL_URL = '';
		resetDemo();
	});

	it('rule + destination lifecycle', async () => {
		const dest = await alertsApi.createDestination(
			'slack',
			'https://hooks.slack.com/services/T0/B0/secretWXYZ',
			'#ops'
		);
		expect(dest.target).toBe('hooks.slack.com/services/…WXYZ');
		const rule = await alertsApi.createRule({
			kind: 'spike',
			threshold: 4,
			destinations: [dest.id]
		});
		expect((await alertsApi.destinations()).find((d) => d.id === dest.id)?.rules).toBe(1);
		await expect(alertsApi.updateRule(rule.id, { threshold: 0.5 })).rejects.toThrow(/between/);
		await alertsApi.deleteDestination(dest.id);
		expect((await alertsApi.rules()).find((r) => r.id === rule.id)?.destinations).toEqual([]);
		await expect(alertsApi.deleteRule('sys_anomaly')).rejects.toThrow(/paused/);
		await expect(alertsApi.createRule({ kind: 'anomaly' })).rejects.toThrow(/once per site/);
		expect((await alertsApi.testDestination('dst_email')).note).toMatch(
			/nothing is stored or sent/
		);
	});

	it('webhooks: secret once, rotation, delivery log after a test', async () => {
		const hook = await alertsApi.createDestination(
			'webhook',
			'https://hooks.example.com/in?token=abc',
			null
		);
		expect(hook.secret).toMatch(/^whsec_/);
		expect(hook.target).toBe('hooks.example.com/in?…');
		expect((await alertsApi.destinations()).find((d) => d.id === hook.id)?.secret).toBeUndefined();
		const rotated = await alertsApi.rotateSecret(hook.id);
		expect(rotated.secret).not.toBe(hook.secret);
		expect(rotated.previousValidUntil).toBeTruthy();
		await expect(alertsApi.rotateSecret('dst_email')).rejects.toThrow(/signing secret/);
		expect(await alertsApi.deliveries(hook.id)).toEqual([]);
		await alertsApi.testDestination(hook.id);
		const log = await alertsApi.deliveries(hook.id);
		expect(log.map((e) => [e.eventType, e.ok, e.state])).toEqual([
			['alert.test', true, 'delivered']
		]);
	});

	it('system rules go to the owner and/or destinations, never nowhere', async () => {
		const rule = (await alertsApi.rules()).find((r) => r.id === 'sys_anomaly')!;
		expect(rule.destinations).toEqual([OWNER]);
		const moved = await alertsApi.updateRule(rule.id, { destinations: ['dst_slack'] });
		expect(moved.destinations).toEqual(['dst_slack']);
		await expect(alertsApi.updateRule(rule.id, { destinations: [] })).rejects.toThrow(
			/at least one destination/
		);
		await expect(alertsApi.updateRule('al_spike', { destinations: [OWNER] })).rejects.toThrow(
			/Unknown destination/
		);
	});

	it('filters events', async () => {
		expect((await alertsApi.events({ kind: 'spike' })).map((e) => e.id)).toEqual(['ev_2']);
		expect((await alertsApi.events({ limit: 2 })).length).toBe(2);
	});
});

describe('control plane', () => {
	beforeEach(() => {
		envMock.PUBLIC_CONTROL_URL = 'http://cp.test';
		selectSite('site_1');
	});
	afterEach(() => {
		vi.unstubAllGlobals();
		selectSite(null);
		envMock.PUBLIC_CONTROL_URL = '';
	});

	it('posts a test send and reports a delivery failure with the server text', async () => {
		const fetchFn = vi.fn(
			async () => new Response(JSON.stringify({ detail: 'Delivery failed: 404' }), { status: 502 })
		);
		vi.stubGlobal('fetch', fetchFn);
		await expect(alertsApi.testDestination('dst_1')).rejects.toThrow('Delivery failed: 404');
		expect((fetchFn.mock.calls[0] as unknown[])[0]).toBe(
			'http://cp.test/api/v1/alerts/destinations/dst_1/test?site=site_1'
		);
	});

	it('rotates and reads the delivery log on the site', async () => {
		const fetchFn = vi.fn(async () => new Response('{"secret":"whsec_x"}'));
		vi.stubGlobal('fetch', fetchFn);
		await alertsApi.rotateSecret('dst_w');
		expect((fetchFn.mock.calls[0] as unknown[])[0]).toBe(
			'http://cp.test/api/v1/alerts/destinations/dst_w/rotate-secret?site=site_1'
		);
		fetchFn.mockImplementation(async () => new Response('[]'));
		await alertsApi.deliveries('dst_w');
		expect((fetchFn.mock.calls[1] as unknown[])[0]).toBe(
			'http://cp.test/api/v1/alerts/destinations/dst_w/deliveries?site=site_1'
		);
	});

	it('appends the site after the event filters', async () => {
		const fetchFn = vi.fn(async () => new Response('[]'));
		vi.stubGlobal('fetch', fetchFn);
		await alertsApi.events({ kind: 'anomaly' });
		expect((fetchFn.mock.calls[0] as unknown[])[0]).toBe(
			'http://cp.test/api/v1/alerts/events?kind=anomaly&limit=25&site=site_1'
		);
	});
});
