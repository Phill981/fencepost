import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import type { TimeRange } from '../types';
import {
	fmtPrice,
	fmtRate,
	fmtRevenue,
	getMonetizeView,
	ledgerTotals,
	monetizeApi,
	ruleLabel,
	type MonetizeView
} from './monetize';
import { selectSite } from './site';

const RANGES: TimeRange[] = ['1h', '24h', '7d', '30d'];

function stubFetch(impl: (url: string) => Response | Promise<Response>) {
	const fn = vi.fn(async (url: string | URL | Request) => impl(String(url)));
	vi.stubGlobal('fetch', fn);
	return fn;
}

const json = (body: unknown, status = 200) =>
	new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

afterEach(() => {
	selectSite(null);
	envMock.PUBLIC_CONTROL_URL = '';
	vi.unstubAllGlobals();
});

describe('formatting', () => {
	it('keeps sub-cent prices readable', () => {
		expect(fmtPrice(0.002)).toBe('$0.002');
		expect(fmtPrice(0.01)).toBe('$0.01');
		expect(fmtPrice(1)).toBe('$1');
		expect(fmtPrice(0.0000001)).toBe('$0');
		expect(fmtPrice(null)).toBe('—');
	});

	it('shows small earnings to four decimals and large ones in cents', () => {
		expect(fmtRevenue(0)).toBe('$0');
		expect(fmtRevenue(0.006)).toBe('$0.006');
		expect(fmtRevenue(0.12345)).toBe('$0.1235');
		expect(fmtRevenue(3.68)).toBe('$3.68');
		expect(fmtRevenue(1234.5)).toBe('$1,234.50');
	});

	it('formats the accept rate', () => {
		expect(fmtRate(0.5833)).toBe('58%');
		expect(fmtRate(null)).toBe('—');
	});

	it('labels pricing rules', () => {
		const labels = { ai_training: 'AI training' };
		expect(
			ruleLabel(
				{
					scope: 'default',
					target: 'ai_training',
					group: 'ai_training',
					priceUsd: 0.002,
					mode: 'enforce'
				},
				labels
			)
		).toBe('Site default · AI training');
		expect(
			ruleLabel(
				{ scope: 'route', target: '/p/*', group: 'ai_training', priceUsd: 0.01, mode: 'monitor' },
				labels
			)
		).toBe('/p/* · AI training');
	});
});

describe('mock', () => {
	it('is deterministic, flagged demo and always beta', () => {
		for (const range of RANGES) {
			const v = getMonetizeView(range);
			expect(v).toEqual(getMonetizeView(range));
			expect(v.demo).toBe(true);
			expect(v.beta).toBe(true);
			expect(v.settlement).toBe('not_live');
			expect(v.range).toBe(range);
		}
	});

	it('totals add up and revenue is charged x price', () => {
		const v = getMonetizeView('24h');
		expect(v.totals).toEqual(ledgerTotals(v.perFamily));
		const gpt = v.perFamily.find((f) => f.family === 'openai:gptbot')!;
		expect(gpt.revenueUsd).toBeCloseTo(1840 * 0.002, 6);
		expect(v.totals.charged).toBe(1840 + 960 + 310);
		// Unverified rows are never billable.
		const spoof = v.perFamily.find((f) => !f.verified)!;
		expect(spoof.revenueUsd).toBe(0);
		expect(spoof.charged).toBe(0);
		// Sorted by revenue first.
		expect(v.perFamily[0].family).toBe('openai:gptbot');
	});

	it('scales with the range', () => {
		expect(getMonetizeView('7d').totals.charged).toBe(7 * getMonetizeView('24h').totals.charged);
	});
});

describe('client', () => {
	it('falls back to the mock without a control plane', async () => {
		const fetchSpy = stubFetch(() => json({}));
		expect(await monetizeApi.view('24h')).toEqual(getMonetizeView('24h'));
		expect(fetchSpy).not.toHaveBeenCalled();
	});

	it('calls the control plane with the selected site and returns the live view', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://control.example/';
		selectSite('site_42');
		const live: MonetizeView = { ...getMonetizeView('7d'), demo: undefined };
		const fetchSpy = stubFetch(() => json(live));
		const view = await monetizeApi.view('7d');
		expect(fetchSpy).toHaveBeenCalledWith(
			'https://control.example/api/v1/monetize?range=7d&site=site_42',
			expect.anything()
		);
		expect(view.demo).toBeUndefined();
		expect(view.totals.charged).toBe(live.totals.charged);
	});

	it('never invents data on an error or a malformed payload', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://control.example';
		stubFetch(() => json({ error: 'nope' }, 500));
		await expect(monetizeApi.view('24h')).rejects.toThrow('500');
		stubFetch(() => json({ perFamily: 'x' }));
		await expect(monetizeApi.view('24h')).rejects.toThrow('unexpected payload');
	});
});
