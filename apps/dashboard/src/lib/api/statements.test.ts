import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import { i18n } from '$lib/i18n/locale.svelte';
import {
	exportPath,
	exportUrl,
	fmtMicros,
	getStatementMock,
	getStatementsMock,
	monthLabel,
	recentMonths,
	statementsApi,
	summarySentence
} from './statements';
import { selectSite } from './site';

const NOW = new Date(Date.UTC(2026, 9, 20, 12));
/** Intl separates "82,40 $" with a no-break space. */
const sp = (s: string) => s.replace(/\u00a0/g, ' ');

const json = (body: unknown, status = 200) =>
	new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

afterEach(() => {
	selectSite(null);
	envMock.PUBLIC_CONTROL_URL = '';
	i18n.locale = 'en';
	vi.unstubAllGlobals();
});

describe('formatting', () => {
	it('keeps exact amounts, sub-cent included', () => {
		expect(fmtMicros(82_400_000)).toBe('$82.40');
		expect(fmtMicros(6_000)).toBe('$0.006');
		expect(fmtMicros(2_000)).toBe('$0.002');
		i18n.locale = 'de';
		expect(sp(fmtMicros(82_400_000))).toBe('82,40 $');
	});

	it('names the month in the locale, in UTC', () => {
		expect(monthLabel('2026-10', 'en-US')).toBe('October 2026');
		expect(monthLabel('2026-10', 'de-DE')).toBe('Oktober 2026');
		expect(monthLabel('2026-01', 'en-US')).toBe('January 2026');
	});

	it('walks back over a year boundary', () => {
		expect(recentMonths(new Date(Date.UTC(2026, 1, 3)), 3)).toEqual([
			'2026-02',
			'2026-01',
			'2025-12'
		]);
		expect(recentMonths(NOW)).toHaveLength(12);
	});
});

describe('mock statements (mirror the control plane demo)', () => {
	const view = getStatementsMock('2026-10', NOW);

	it('bills only signed requests and reports the rest separately', () => {
		const openai = view.operators.find((o) => o.operator === 'openai')!;
		expect(openai.requests).toBe(41_200);
		expect(openai.gross.micros).toBe(82_400_000);
		expect(openai.commission.micros).toBe(12_360_000);
		expect(openai.net.micros).toBe(70_040_000);
		expect(openai.unsigned.requests).toBe(18_400);
		expect(openai.declined402).toBe(9_100);
		expect(openai.unverified).toBe(2_900);
		expect(view.operators[0].operator).toBe('openai');
		expect(view.totals.operators).toBe(2);
		expect(view.notBillable.wouldCharge).toBe(3_100);
		expect(view.inProgress).toBe(true);
		expect(view.demo).toBe(true);
		expect(view.commissionPct).toBe(15);
	});

	it('reads the design example as a sentence', () => {
		const openai = view.operators[0];
		expect(summarySentence(openai, 'October 2026')).toBe(
			'OpenAI requested 41,200 pages from you in October 2026 at $0.002 = $82.40.'
		);
		const anthropic = view.operators.find((o) => o.operator === 'anthropic')!;
		expect(summarySentence(anthropic, 'October 2026')).toBe(
			'Anthropic requested 7,170 pages from you in October 2026 for $16.80 in total.'
		);
		const perplexity = view.operators.find((o) => o.operator === 'perplexity')!;
		expect(summarySentence(perplexity, 'October 2026')).toContain('no billable requests');
		i18n.locale = 'de';
		expect(sp(summarySentence(openai, 'Oktober 2026'))).toBe(
			'OpenAI hat im Oktober 2026 41.200 Seiten bei Ihnen abgerufen, zu je 0,002 $ = 82,40 $.'
		);
	});

	it('pages receipts in time order', () => {
		const a = getStatementMock('2026-10', 'openai', 0, 3, NOW);
		const b = getStatementMock('2026-10', 'openai', 3, 3, NOW);
		expect(a.receiptCount).toBe(41_200);
		expect(a.receipts).toHaveLength(3);
		expect(a.receipts[2].ts < b.receipts[0].ts).toBe(true);
		expect(a.receipts[0].receipt).toMatch(/^fpr_/);
		expect(a.statement.operator).toBe('openai');
	});
});

describe('client', () => {
	it('answers from the mock without a control plane', async () => {
		const v = await statementsApi.list('2026-09');
		expect(v.month).toBe('2026-09');
		expect(v.demo).toBe(true);
		expect(exportUrl('2026-09', 'openai', 'csv', 'en')).toBeNull();
	});

	it('calls the control plane with month, operator, paging and site', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example/';
		selectSite('site_a');
		const fetchMock = vi.fn(async (url: string | URL | Request) => {
			const u = String(url);
			if (u.includes('/openai'))
				return json({ ...getStatementMock('2026-10', 'openai', 100, 50, NOW), demo: undefined });
			return json({ ...getStatementsMock('2026-10', NOW), demo: undefined });
		});
		vi.stubGlobal('fetch', fetchMock);
		const list = await statementsApi.list('2026-10');
		expect(list.demo).toBeUndefined();
		await statementsApi.detail('2026-10', 'openai', 100, 50);
		expect(String(fetchMock.mock.calls[0][0])).toBe(
			'https://cp.example/api/v1/monetize/statements?month=2026-10&site=site_a'
		);
		expect(String(fetchMock.mock.calls[1][0])).toBe(
			'https://cp.example/api/v1/monetize/statements/2026-10/openai?offset=100&limit=50&site=site_a'
		);
	});

	it('rejects instead of inventing a statement when the control plane fails', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example';
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => json({ detail: 'statement unavailable' }, 503))
		);
		await expect(statementsApi.list()).rejects.toThrow();
	});

	it('builds export links with format, language and site', () => {
		selectSite('site_a');
		expect(exportPath('2026-10', 'openai', 'pdf', 'de')).toBe(
			'/monetize/statements/2026-10/openai/export?format=pdf&lang=de&site=site_a'
		);
		expect(exportPath('2026-10', 'openai', 'csv', 'fr')).toContain('lang=en');
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example';
		expect(exportUrl('2026-10', 'openai', 'csv', 'en')).toBe(
			'https://cp.example/api/v1/monetize/statements/2026-10/openai/export?format=csv&lang=en&site=site_a'
		);
	});
});
