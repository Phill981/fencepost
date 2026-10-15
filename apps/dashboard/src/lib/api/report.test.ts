import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import {
	MOCK_REPORT,
	NEVER_PUBLIC,
	PUBLIC_FIELDS,
	fetchMostScraped,
	fetchPublicReport,
	fmtApprox,
	getMostScraped,
	hasControlPlane,
	rangePhrase,
	reportDescription,
	reportTitle,
	shareApi,
	shareWidth
} from './report';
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

describe('report format helpers', () => {
	it('gives "<1%" a visible sliver and clamps widths', () => {
		expect(shareWidth({ pct: null, text: '<1%' })).toBe(0.5);
		expect(shareWidth({ pct: 0, text: '0%' })).toBe(0);
		expect(shareWidth({ pct: 37.1, text: '37.1%' })).toBe(37.1);
		expect(shareWidth({ pct: 140, text: '140%' })).toBe(100);
	});

	it('phrases rounded totals and ranges', () => {
		expect(fmtApprox(10_000)).toBe('about 10,000');
		expect(fmtApprox(0)).toBe('no');
		expect(rangePhrase('7d')).toBe('this week');
		expect(rangePhrase('30d')).toBe('this month');
	});

	it('builds the share title and OpenGraph description', () => {
		expect(reportTitle(MOCK_REPORT)).toBe('Who crawled example.com this week');
		expect(reportTitle({ ...MOCK_REPORT, siteNameHidden: true, site: 'A Fencepost site' })).toBe(
			'Who crawled a Fencepost site this week'
		);
		expect(reportDescription(MOCK_REPORT)).toBe(
			'46.2% of requests were automated this week. Top crawlers: Googlebot, GPTBot, ClaudeBot.'
		);
		expect(reportDescription({ ...MOCK_REPORT, families: [] })).toBe(
			'46.2% of requests were automated this week.'
		);
	});

	it('documents the public field list in plain language', () => {
		expect(PUBLIC_FIELDS.length).toBeGreaterThanOrEqual(6);
		expect(NEVER_PUBLIC.join(' ')).toMatch(/Routes/);
		expect(NEVER_PUBLIC.join(' ')).toMatch(/IP/);
	});

	it('mock report respects the contract (top 10, <1% bucket, no exact counts)', () => {
		expect(MOCK_REPORT.families).toHaveLength(10);
		expect(MOCK_REPORT.families.some((f) => f.pct === null && f.text === '<1%')).toBe(true);
		expect(MOCK_REPORT.classes.map((c) => c.class)).toEqual([
			'human',
			'verified_search',
			'verified_ai_crawler',
			'unverified_automation',
			'unknown'
		]);
		expect(JSON.stringify(MOCK_REPORT)).not.toMatch(/route|asn|ja4|country/i);
	});
});

describe('fetchPublicReport', () => {
	it('serves the demo report only when no control plane is configured', async () => {
		const fetchFn = stubFetch(() => new Response('{}'));
		expect(hasControlPlane()).toBe(false);
		const res = await fetchPublicReport('tok');
		expect(res).toEqual({ state: 'ok', report: MOCK_REPORT, demo: true });
		expect(fetchFn).not.toHaveBeenCalled();
	});

	it('fetches the public endpoint without credentials on a real deployment', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example/';
		const live = { ...MOCK_REPORT, site: 'shop.example' };
		const fetchFn = stubFetch(() => Response.json(live));
		const res = await fetchPublicReport('abc_DEF-123');
		expect(res).toEqual({ state: 'ok', report: live, demo: false });
		expect(fetchFn.mock.calls[0][0]).toBe('https://cp.example/public/report/abc_DEF-123');
		expect(fetchFn.mock.calls[0][1]?.credentials).toBe('omit');
	});

	it('maps 404 to notfound and every other failure to unavailable — never mock', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example';
		stubFetch(() => new Response('{"detail":"Not Found"}', { status: 404 }));
		expect(await fetchPublicReport('x')).toEqual({ state: 'notfound' });
		stubFetch(() => new Response('{}', { status: 503 }));
		expect(await fetchPublicReport('x')).toEqual({ state: 'unavailable' });
		stubFetch(() => {
			throw new TypeError('network down');
		});
		expect(await fetchPublicReport('x')).toEqual({ state: 'unavailable' });
	});
});

describe('shareApi', () => {
	it('keeps a local demo share without a control plane', async () => {
		expect(await shareApi.get('site_1')).toBeNull();
		const created = await shareApi.create('site_1', '30d', false);
		expect(created.token).toMatch(/^[A-Za-z0-9_-]{43}$/);
		expect(created.url.endsWith(`/r/${created.token}`)).toBe(true);
		expect((await shareApi.get('site_1'))?.range).toBe('30d');
		expect((await shareApi.update('site_1', { showName: true })).showName).toBe(true);
		await shareApi.revoke('site_1');
		expect(await shareApi.get('site_1')).toBeNull();
	});

	it('calls the control plane and surfaces errors instead of faking a link', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example';
		const fetchFn = stubFetch((url, init) => {
			if (init?.method === 'POST')
				return Response.json(
					{
						token: 't'.repeat(43),
						url: 'https://app.example/r/' + 't'.repeat(43),
						share: { id: 'rsh_1', prefix: 'tttttt…', range: '7d', showName: true, createdAt: '' }
					},
					{ status: 201 }
				);
			if (init?.method === 'DELETE') return new Response(null, { status: 204 });
			return new Response('{"detail":"Requires admin role"}', { status: 403 });
		});
		const created = await shareApi.create('site_9', '7d', true);
		expect(created.share.id).toBe('rsh_1');
		expect(fetchFn.mock.calls[0][0]).toBe('https://cp.example/api/v1/sites/site_9/report-share');
		expect(JSON.parse(String(fetchFn.mock.calls[0][1]?.body))).toEqual({
			range: '7d',
			showName: true
		});
		await expect(shareApi.revoke('site_9')).resolves.toBeUndefined();
		await expect(shareApi.get('site_9')).rejects.toThrow(/403/);
	});
});

describe('most scraped', () => {
	it('mock is deterministic, flagged demo and scales with the range', () => {
		expect(getMostScraped('24h')).toEqual(getMostScraped('24h'));
		const day = getMostScraped('24h');
		const month = getMostScraped('30d');
		expect(day.demo).toBe(true);
		expect(day.rows[0]).toEqual({
			route: '/blog/*',
			automatedRequests: 18_400,
			families: 7,
			topFamily: 'openai:gptbot',
			automatedShare: 0.8213
		});
		expect(month.rows[0].automatedRequests).toBe(18_400 * 30);
		const sorted = [...day.rows].sort((a, b) => b.automatedRequests - a.automatedRequests);
		expect(day.rows).toEqual(sorted);
	});

	it('uses the live endpoint and falls back to the demo view on failure', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example';
		const live = { range: '7d', rows: [] };
		const fetchFn = stubFetch(() => Response.json(live));
		expect(await fetchMostScraped('7d')).toEqual(live);
		expect(fetchFn.mock.calls[0][0]).toBe('https://cp.example/api/v1/stats/most-scraped?range=7d');
		stubFetch(() => new Response('', { status: 500 }));
		expect((await fetchMostScraped('7d')).demo).toBe(true);
	});
});

describe('selected site', () => {
	it('scopes authenticated calls to the selected site, never the public report', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example';
		selectSite('site_b');
		const fetchFn = stubFetch((url) =>
			url.includes('/public/')
				? Response.json(MOCK_REPORT)
				: Response.json({ share: null, range: '7d', rows: [] })
		);
		await fetchMostScraped('7d');
		await shareApi.get('site_b');
		await fetchPublicReport('tok_123');
		const urls = fetchFn.mock.calls.map((c) => c[0]);
		expect(urls[0]).toBe('https://cp.example/api/v1/stats/most-scraped?range=7d&site=site_b');
		expect(urls[1]).toBe('https://cp.example/api/v1/sites/site_b/report-share?site=site_b');
		expect(urls[2]).toBe('https://cp.example/public/report/tok_123');
	});
});
