import { afterEach, describe, expect, it, vi } from 'vitest';

const env = vi.hoisted(() => ({}) as Record<string, string | undefined>);
vi.mock('$env/dynamic/public', () => ({ env }));

import { DEFAULT_FILTERS, parseFilters } from '../utils/trafficFilters';
import { getTraffic } from './mock';
import { controlHealth, resetHealth } from './health.svelte';
import { fetchTrafficPage, mockPage, normalizePage } from './traffic';

afterEach(() => {
	vi.unstubAllGlobals();
	delete env.PUBLIC_CONTROL_URL;
});

describe('mockPage (offline paging)', () => {
	it('walks every matching row exactly once via the cursor', () => {
		const all = mockPage(DEFAULT_FILTERS, '24h', null, 500);
		expect(all.totalApprox).toBe(60);
		expect(all.nextCursor).toBeNull();
		const seen: string[] = [];
		let cursor: string | null = null;
		do {
			const p = mockPage(DEFAULT_FILTERS, '24h', cursor, 7);
			seen.push(...p.rows.map((r) => r.id));
			cursor = p.nextCursor;
		} while (cursor);
		expect(seen).toEqual(all.rows.map((r) => r.id));
	});

	it('applies the filters and reports the matching total', () => {
		const f = parseFilters(new URLSearchParams('cls=verified_search'));
		const p = mockPage(f, '24h');
		expect(p.rows.every((r) => r.verdict === 'verified_search')).toBe(true);
		expect(p.totalApprox).toBe(
			getTraffic('24h').filter((r) => r.verdict === 'verified_search').length
		);
	});
});

describe('normalizePage', () => {
	it('accepts the paged shape and the legacy bare array', () => {
		const rows = getTraffic('1h').slice(0, 2);
		expect(normalizePage({ rows, nextCursor: 'c1', totalApprox: 900 })).toEqual({
			rows,
			nextCursor: 'c1',
			totalApprox: 900,
			demo: undefined
		});
		expect(normalizePage(rows)).toEqual({ rows, nextCursor: null, totalApprox: 2 });
		expect(normalizePage(null).rows).toEqual([]);
	});
});

describe('fetchTrafficPage', () => {
	it('sends filters and the cursor to the control plane', async () => {
		env.PUBLIC_CONTROL_URL = 'http://control.test/';
		const fetchMock = vi.fn(
			async () =>
				new Response(JSON.stringify({ rows: [], nextCursor: 'next1', totalApprox: 12400 }), {
					status: 200
				})
		);
		vi.stubGlobal('fetch', fetchMock);
		const f = parseFilters(new URLSearchParams('cls=unverified_automation&flag=red&q=docs'));
		const p = await fetchTrafficPage(f, '1h', 'cur0', 5);
		expect(p).toEqual({ rows: [], nextCursor: 'next1', totalApprox: 12400, demo: undefined });
		const url = new URL(String((fetchMock.mock.calls[0] as unknown[])[0]));
		expect(url.pathname).toBe('/api/v1/traffic');
		expect(url.searchParams.get('cls')).toBe('unverified_automation');
		expect(url.searchParams.get('q')).toBe('docs');
		expect(url.searchParams.get('cursor')).toBe('cur0');
		expect(url.searchParams.get('limit')).toBe('5');
		expect(url.searchParams.has('flag')).toBe(false);
	});

	it('reports a failing control plane instead of serving mock rows', async () => {
		env.PUBLIC_CONTROL_URL = 'http://control.test';
		resetHealth();
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => new Response('boom', { status: 500 }))
		);
		await expect(fetchTrafficPage(DEFAULT_FILTERS, '24h', null, 10)).rejects.toThrow('500');
		expect(controlHealth.failures).toBe(1);
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => new Response('{}', { status: 401 }))
		);
		await expect(fetchTrafficPage(DEFAULT_FILTERS, '24h', null, 10)).rejects.toThrow('401');
		expect(controlHealth.unauthorized).toBe(true);
	});

	it('pages the mock with its own cursors only without a control plane', async () => {
		env.PUBLIC_CONTROL_URL = '';
		const fetchSpy = vi.fn();
		vi.stubGlobal('fetch', fetchSpy);
		const p = await fetchTrafficPage(DEFAULT_FILTERS, '24h', null, 10);
		expect(p.demo).toBe(true);
		expect(p.nextCursor).toBe('mock:10');
		const p2 = await fetchTrafficPage(DEFAULT_FILTERS, '24h', p.nextCursor, 10);
		expect(fetchSpy).not.toHaveBeenCalled();
		expect(p2.rows[0].id).not.toBe(p.rows[0].id);
	});
});
