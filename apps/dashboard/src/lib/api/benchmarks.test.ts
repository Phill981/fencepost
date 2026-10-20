import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import {
	DEMO_METRICS,
	DEMO_RECOMMENDATIONS,
	UNAVAILABLE_REASON,
	applyRecommendation,
	applySummary,
	benchRange,
	cohortLabel,
	cohortSize,
	confirmApply,
	consentApi,
	fetchBenchmarks,
	fetchRecommendations,
	fmtShare,
	percentilePhrase,
	resetDemo,
	startApply,
	unavailableReason,
	trackScale
} from './benchmarks';
import { selectSite } from './site';

function stubFetch(impl: (url: string, init?: RequestInit) => Response | Promise<Response>) {
	const fn = vi.fn(async (url: string | URL | Request, init?: RequestInit) =>
		impl(String(url), init)
	);
	vi.stubGlobal('fetch', fn);
	return fn;
}

const json = (body: unknown, status = 200) =>
	new Response(JSON.stringify(body), {
		status,
		headers: { 'content-type': 'application/json' }
	});

afterEach(() => {
	selectSite(null);
	resetDemo();
	envMock.PUBLIC_CONTROL_URL = '';
	vi.unstubAllGlobals();
});

describe('helpers', () => {
	it('maps overview ranges onto the two benchmark ranges', () => {
		expect(benchRange('1h')).toBe('7d');
		expect(benchRange('24h')).toBe('7d');
		expect(benchRange('7d')).toBe('7d');
		expect(benchRange('30d')).toBe('30d');
	});

	it('formats shares and percentile ranks in plain language', () => {
		expect(fmtShare(38)).toBe('38%');
		expect(fmtShare(31.4)).toBe('31.4%');
		expect(fmtShare(null)).toBe('—');
		expect(percentilePhrase(64)).toBe('higher than 64% of similar sites');
		expect(percentilePhrase(20)).toBe('lower than 80% of similar sites');
		expect(percentilePhrase(null)).toBe('no traffic in this range');
	});

	it('scales the track so every marker fits', () => {
		const x = trackScale(DEMO_METRICS[0]);
		const all = [0, 22.9, 31.4, 38.2, 41.7].map(x);
		expect(all.every((v) => v >= 0 && v <= 100)).toBe(true);
		expect(all).toEqual([...all].sort((a, b) => a - b));
	});

	it('summarises an apply as a site-wide family override', () => {
		expect(applySummary(DEMO_RECOMMENDATIONS[0])).toBe(
			'Block Bytespider (bytedance:bytespider) site-wide — a family override that replaces your current limit; policy v+1 ships to SDKs within 60 s'
		);
	});
});

describe('standalone demo (no control plane)', () => {
	it('serves flagged demo benchmarks and recommendations without fetching', async () => {
		const fetchFn = stubFetch(() => json({}));
		const bench = await fetchBenchmarks('7d');
		expect(bench.available && bench.demo).toBe(true);
		const recs = await fetchRecommendations();
		expect(recs.available && recs.demo && recs.recommendations.length).toBe(2);
		expect(fetchFn).not.toHaveBeenCalled();
	});

	it('turning consent off shows the opt-in state, even in the demo', async () => {
		await consentApi.set(false);
		const bench = await fetchBenchmarks('30d');
		expect(bench.available).toBe(false);
		expect(!bench.available && bench.consent).toBe(false);
		expect((await consentApi.get()).shareBenchmarks).toBe(false);
	});

	it('an applied demo recommendation disappears', async () => {
		const out = await applyRecommendation(DEMO_RECOMMENDATIONS[0]);
		expect(out).toMatchObject({ ok: true, demo: true, action: 'block' });
		const recs = await fetchRecommendations();
		expect(recs.available && recs.recommendations.map((r) => r.family)).toEqual([
			'openai:oai-searchbot'
		]);
	});
});

describe('control plane configured', () => {
	it('passes through the honest "not enough sites" state with the selected site', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://control.example/';
		selectSite('site_a');
		const body = {
			available: false,
			consent: true,
			reason: 'Not enough consenting sites yet (3/5)',
			minSites: 5
		};
		const fetchFn = stubFetch(() => json(body));
		expect(await fetchBenchmarks('30d')).toEqual(body);
		expect(fetchFn.mock.calls[0][0]).toBe(
			'https://control.example/api/v1/benchmarks?range=30d&site=site_a'
		);
	});

	it('never falls back to mock cohort data on errors', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://control.example';
		stubFetch(() => json({ detail: 'boom' }, 500));
		const bench = await fetchBenchmarks('7d');
		expect(bench).toEqual({
			available: false,
			consent: true,
			reason: UNAVAILABLE_REASON,
			reasonCode: 'unavailable'
		});
		const recs = await fetchRecommendations();
		expect(recs.available).toBe(false);
		expect('demo' in recs).toBe(false);
	});

	it('reasons and cohort texts follow the language', async () => {
		const { setLocale } = await import('$lib/i18n/locale.svelte');
		setLocale('de');
		expect(
			unavailableReason({
				available: false,
				consent: true,
				reason: 'Not enough consenting sites yet (2/5)',
				reasonCode: 'few_sites',
				reasonParams: { n: 2, k: 5 }
			})
		).toBe('Noch nicht genug teilnehmende Websites (2/5)');
		expect(unavailableReason({ available: false, consent: true, reason: 'Other' })).toBe('Other');
		const cohort = { label: 'x', tier: 'growth', size: '10–24 sites', sizeRange: '10–24' };
		expect(cohortLabel(cohort)).toBe('Teilnehmende Websites im Tarif Growth');
		expect(cohortSize(cohort)).toBe('10–24 Websites');
		setLocale('en');
		expect(cohortLabel({ ...cohort, tier: null }, true)).toBe('all consenting sites');
	});

	it('applies through the existing POST /blocked/action path', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://control.example';
		const fetchFn = stubFetch(() =>
			json({ ok: true, family: 'bytedance:bytespider', action: 'block', version: 7 })
		);
		const out = await applyRecommendation(DEMO_RECOMMENDATIONS[0]);
		expect(out.version).toBe(7);
		const [url, init] = fetchFn.mock.calls[0];
		expect(url).toBe('https://control.example/api/v1/blocked/action');
		expect(init?.method).toBe('POST');
		expect(JSON.parse(String(init?.body))).toEqual({
			family: 'bytedance:bytespider',
			action: 'block'
		});
	});

	it('saves consent with PUT and surfaces errors', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://control.example';
		const fetchFn = stubFetch((_url, init) =>
			init?.method === 'PUT' ? json({ detail: 'Requires admin role' }, 403) : json({})
		);
		await expect(consentApi.set(true)).rejects.toThrow('403');
		expect(fetchFn.mock.calls[0][0]).toBe('https://control.example/api/v1/benchmarks/consent');
	});
});

describe('apply flow (card → ConfirmLine → result)', () => {
	const rec = DEMO_RECOMMENDATIONS[0];

	it('confirming → applied with the new policy version', async () => {
		const state = startApply(rec);
		expect(state).toMatchObject({ step: 'confirming', summary: applySummary(rec) });
		const apply = vi.fn(async () => ({
			ok: true,
			family: rec.family,
			action: 'block',
			version: 4
		}));
		const done = await confirmApply(state, apply);
		expect(apply).toHaveBeenCalledWith(rec);
		expect(done).toEqual({ step: 'applied', rec, version: 4, demo: false });
	});

	it('a failed apply is an error, never "applied"', async () => {
		const done = await confirmApply(startApply(rec), async () => {
			throw new Error('control plane responded 403');
		});
		expect(done.step).toBe('error');
		expect(done.step === 'error' && done.message).toMatch(/Bytespider/);
	});

	it('confirm without a pending confirmation is a no-op', async () => {
		const apply = vi.fn();
		expect(await confirmApply({ step: 'idle' }, apply)).toEqual({ step: 'idle' });
		expect(apply).not.toHaveBeenCalled();
	});
});
