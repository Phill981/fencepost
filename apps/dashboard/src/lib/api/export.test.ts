import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import type { TimeRange } from '../types';
import {
	CSV_COLUMNS,
	csvUrl,
	defaultGranularity,
	exportPath,
	fetchHumanTraffic,
	headline,
	mockHumanTraffic,
	overstatement,
	rankRoutes,
	sharePct,
	type RouteTraffic
} from './export';
import { selectSite } from './site';

function stubFetch(impl: (url: string, init?: RequestInit) => Response | Promise<Response>) {
	const fn = vi.fn(async (url: string | URL | Request, init?: RequestInit) =>
		impl(String(url), init)
	);
	vi.stubGlobal('fetch', fn);
	return fn;
}

afterEach(() => {
	selectSite(null);
	envMock.PUBLIC_CONTROL_URL = '';
	vi.unstubAllGlobals();
});

const route = (over: Partial<RouteTraffic>): RouteTraffic => ({
	route: '/',
	requests: 100,
	human: 50,
	automated: 50,
	automatedShare: 0.5,
	verifiedBots: 50,
	unverifiedAutomation: 0,
	unknown: 0,
	automatedBlocked: 0,
	inflationFactor: 2,
	topAutomatedFamilies: [],
	...over
});

describe('export paths', () => {
	it('uses hourly buckets for 1h and daily otherwise', () => {
		expect(defaultGranularity('1h')).toBe('hour');
		for (const r of ['24h', '7d', '30d'] as TimeRange[]) expect(defaultGranularity(r)).toBe('day');
	});

	it('carries the selected site via withSite', () => {
		expect(exportPath('7d', 'csv')).toBe(
			'/export/human-traffic?range=7d&granularity=day&format=csv'
		);
		selectSite('site_a b');
		expect(exportPath('24h', 'json', 'hour')).toBe(
			'/export/human-traffic?range=24h&granularity=hour&format=json&site=site_a%20b'
		);
	});

	it('only offers a CSV URL when a control plane is configured', () => {
		expect(csvUrl('7d')).toBeNull();
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example/';
		expect(csvUrl('7d')).toBe(
			'https://cp.example/api/v1/export/human-traffic?range=7d&granularity=day&format=csv'
		);
	});

	it('mirrors the control-plane CSV header', () => {
		expect(CSV_COLUMNS.join(',')).toBe(
			'period_start,route,total_requests,human_requests,automated_requests,automated_share,' +
				'verified_bot_requests,unverified_automation_requests,unknown_requests,' +
				'automated_blocked_requests,top_automated_families'
		);
	});
});

describe('wording helpers', () => {
	it('formats share and overstatement honestly', () => {
		expect(sharePct(route({ automatedShare: 0.6 }))).toBe('60%');
		expect(sharePct(route({ requests: 0 }))).toBe('—');
		expect(overstatement({ human: 100, automated: 150 })).toBe('+150%');
		expect(overstatement({ human: 0, automated: 5 })).toBe('all automated');
		expect(overstatement({ human: 0, automated: 0 })).toBe('—');
	});

	it('ranks routes by automated share, then volume', () => {
		const ranked = rankRoutes([
			route({ route: '/a', automatedShare: 0.2, requests: 900 }),
			route({ route: '/b', automatedShare: 0.9, requests: 10 }),
			route({ route: '/c', automatedShare: 0.9, requests: 50 })
		]);
		expect(ranked.map((r) => r.route)).toEqual(['/c', '/b', '/a']);
	});

	it('headline explains the inflation in plain language', () => {
		expect(
			headline(route({ requests: 250, human: 100, automated: 150, automatedShare: 0.6 }))
		).toContain('60% of requests were automated');
		expect(headline(route({ requests: 0, human: 0, automated: 0 }))).toMatch(/No requests/);
		expect(headline(route({ human: 0, automated: 100, automatedShare: 1 }))).toMatch(/Every/);
	});
});

describe('mock', () => {
	it('is deterministic, consistent and flagged as demo', () => {
		const a = mockHumanTraffic('7d');
		expect(a).toEqual(mockHumanTraffic('7d'));
		expect(a.demo).toBe(true);
		expect(a.rows.length).toBe(7 * a.routes.length);
		for (const r of a.rows) {
			expect(r.requests).toBe(r.human + r.automated);
			expect(r.automated).toBe(r.verifiedBots + r.unverifiedAutomation + r.unknown);
		}
		expect(a.routes.reduce((s, r) => s + r.requests, 0)).toBe(a.totals.requests);
		expect(mockHumanTraffic('24h', 'hour').rows.length).toBe(24 * a.routes.length);
	});
});

describe('fetchHumanTraffic', () => {
	it('serves the mock without a control plane (no network)', async () => {
		const fetchFn = stubFetch(() => new Response('{}'));
		const body = await fetchHumanTraffic('24h');
		expect(body.demo).toBe(true);
		expect(fetchFn).not.toHaveBeenCalled();
	});

	it('fetches JSON with credentials and the site, never mock data on errors', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example';
		selectSite('site_x');
		const live = { ...mockHumanTraffic('7d'), demo: undefined, site: 'site_x' };
		const fetchFn = stubFetch(() => Response.json(live));
		const body = await fetchHumanTraffic('7d');
		expect(body.site).toBe('site_x');
		expect(body.demo).toBeUndefined();
		expect(fetchFn.mock.calls[0][0]).toBe(
			'https://cp.example/api/v1/export/human-traffic?range=7d&granularity=day&format=json&site=site_x'
		);
		expect(fetchFn.mock.calls[0][1]?.credentials).toBe('include');

		stubFetch(() => new Response('{}', { status: 500 }));
		await expect(fetchHumanTraffic('7d')).rejects.toThrow('500');
		stubFetch(() => Response.json({ nope: true }));
		await expect(fetchHumanTraffic('7d')).rejects.toThrow('unexpected payload');
	});
});
