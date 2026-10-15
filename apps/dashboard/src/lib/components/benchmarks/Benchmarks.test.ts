import { describe, expect, it } from 'vitest';
import { render } from 'svelte/server';
import BenchmarksView from './BenchmarksView.svelte';
import RecommendationCard from './RecommendationCard.svelte';
import {
	DEMO_METRICS,
	DEMO_RECOMMENDATIONS,
	startApply,
	type ApplyState,
	type BenchmarksView as View
} from '$lib/api/benchmarks';

const view = (v: View) => render(BenchmarksView, { props: { view: v } }).body;

describe('BenchmarksView states', () => {
	it('not enough sites → the honest reason, no numbers', () => {
		const out = view({
			available: false,
			consent: true,
			reason: 'Not enough consenting sites yet (3/5)',
			minSites: 5
		});
		expect(out).toContain('data-state="unavailable"');
		expect(out).toContain('Not enough consenting sites yet (3/5)');
		expect(out).not.toContain('median');
	});

	it('no consent → points at Settings', () => {
		const out = view({ available: false, consent: false, reason: 'Benchmarks are opt-in.' });
		expect(out).toContain('Benchmarks are off for your org');
		expect(out).toContain('/settings#benchmarks');
	});

	it('available → one row per metric with you vs median and the typical band', () => {
		const out = view({
			available: true,
			consent: true,
			range: '7d',
			cohort: { label: 'All consenting sites', tier: null, size: '5–9 sites' },
			metrics: DEMO_METRICS
		});
		expect(out).toContain('data-state="available"');
		expect((out.match(/class="metric[ "]/g) ?? []).length).toBe(DEMO_METRICS.length);
		expect(out).toContain('38.2%');
		expect(out).toContain('median 31.4%');
		expect(out).toContain('Typical 22.9%–41.7%');
		expect(out).toContain('higher than 64% of similar sites');
		expect(out).toContain('5–9 sites');
	});

	it('a site without traffic shows no dot', () => {
		const out = view({
			available: true,
			consent: true,
			range: '30d',
			cohort: { label: 'All consenting sites', tier: null, size: '5–9 sites' },
			metrics: [{ ...DEMO_METRICS[0], site: null, percentile: null }]
		});
		expect(out).not.toContain('class="you');
		expect(out).toContain('no traffic in this range');
	});
});

describe('RecommendationCard apply flow', () => {
	const rec = DEMO_RECOMMENDATIONS[0];
	const noop = () => {};
	const card = (state: ApplyState) =>
		render(RecommendationCard, {
			props: { rec, state, onapply: noop, onconfirm: noop, oncancel: noop }
		}).body;

	it('idle → the text and an Apply button, no ConfirmLine', () => {
		const out = card({ step: 'idle' });
		expect(out).toContain('93% of similar sites block Bytespider (you: limit)');
		expect(out).toContain('Apply block');
		expect(out).toContain('data-step="idle"');
		expect(out).not.toContain('class="confirm');
	});

	it('confirming → the ConfirmLine with the override summary', () => {
		const out = card(startApply(rec));
		expect(out).toContain('data-step="confirming"');
		expect(out).toContain('class="confirm panel-inset');
		expect(out).toContain('a family override that replaces your current limit');
		expect(out).toContain('Cancel');
	});

	it('another card confirming leaves this one idle', () => {
		const out = card(startApply(DEMO_RECOMMENDATIONS[1]));
		expect(out).toContain('data-step="idle"');
	});

	it('applied / error states', () => {
		expect(card({ step: 'applied', rec, version: 9, demo: false })).toContain('policy v9');
		expect(card({ step: 'applied', rec, version: 0, demo: true })).toContain('demo');
		const err = card({ step: 'error', rec, message: 'Could not apply the Bytespider override.' });
		expect(err).toContain('role="alert"');
		expect(err).toContain('Apply block'); // can retry
	});
});
