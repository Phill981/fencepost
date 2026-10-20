import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import {
	addableKinds,
	alertsApi,
	deliveredLabel,
	destinationError,
	eventsQuery,
	parseThreshold,
	resetDemo,
	type ThresholdSpec
} from './alerts';
import { selectSite } from './site';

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

	it('appends the site after the event filters', async () => {
		const fetchFn = vi.fn(async () => new Response('[]'));
		vi.stubGlobal('fetch', fetchFn);
		await alertsApi.events({ kind: 'anomaly' });
		expect((fetchFn.mock.calls[0] as unknown[])[0]).toBe(
			'http://cp.test/api/v1/alerts/events?kind=anomaly&limit=25&site=site_1'
		);
	});
});
