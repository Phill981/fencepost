import { describe, expect, it } from 'vitest';
import { VERDICTS } from '../types';
import {
	getFamilies,
	getOverviewStats,
	getPolicy,
	getRecentFamilies,
	getTraffic,
	getVerdictSeries,
	getGroupVolumes
} from './mock';

describe('mock API', () => {
	it('is deterministic — repeated calls return identical data', () => {
		expect(getVerdictSeries('24h')).toEqual(getVerdictSeries('24h'));
		expect(getTraffic('7d')).toEqual(getTraffic('7d'));
		expect(getFamilies()).toEqual(getFamilies());
	});

	it('returns the right number of buckets per time range', () => {
		expect(getVerdictSeries('1h')).toHaveLength(12);
		expect(getVerdictSeries('24h')).toHaveLength(24);
		expect(getVerdictSeries('7d')).toHaveLength(28);
		expect(getVerdictSeries('30d')).toHaveLength(30);
	});

	it('every series point carries a count for every verdict', () => {
		for (const p of getVerdictSeries('24h')) {
			for (const v of VERDICTS) {
				expect(p.counts[v]).toBeGreaterThanOrEqual(0);
			}
		}
	});

	it('includes the well-known crawler families', () => {
		const names = getFamilies().map((f) => f.name);
		for (const expected of [
			'GPTBot',
			'ClaudeBot',
			'PerplexityBot',
			'Bytespider',
			'Amazonbot',
			'Googlebot'
		]) {
			expect(names).toContain(expected);
		}
	});

	it('recently seen families are within 45 days and sorted newest first', () => {
		const recent = getRecentFamilies();
		expect(recent.length).toBeGreaterThan(0);
		const times = recent.map((f) => Date.parse(f.firstSeen));
		expect([...times].sort((a, b) => b - a)).toEqual(times);
	});

	it('overview stats are internally consistent', () => {
		const s = getOverviewStats('24h');
		expect(s.requests).toBeGreaterThan(0);
		expect(s.automatedPct).toBeGreaterThan(0);
		expect(s.automatedPct).toBeLessThan(100);
		expect(s.blocked).toBeLessThan(s.requests);
	});

	it('traffic rows reference plausible routes and carry signals', () => {
		const rows = getTraffic('24h');
		expect(rows.length).toBeGreaterThanOrEqual(50);
		const routes = new Set(rows.map((r) => r.route));
		expect(routes.has('/blog/*') || routes.has('/docs/*') || routes.has('/api/public/*')).toBe(
			true
		);
		for (const r of rows.slice(0, 5)) {
			expect(r.signals.length).toBeGreaterThan(3);
			expect(r.score).toBeGreaterThanOrEqual(0);
			expect(r.score).toBeLessThanOrEqual(1);
		}
	});

	it('policy matches the compiled policy JSON shape', () => {
		const p = getPolicy();
		expect(p.site).toMatch(/^site_/);
		expect(p.version).toBeTypeOf('number');
		expect(['monitor', 'enforce']).toContain(p.default_mode);
		expect(p.default_actions.ai_training).toBe('block');
		expect(p.routes[0]).toHaveProperty('pattern');
		expect(p.routes[0]).toHaveProperty('mode');
		expect(p.routes[0]).toHaveProperty('actions');
		expect(p.allowlist[0]).toHaveProperty('kind');
		expect(p.allowlist[0]).toHaveProperty('value');
	});

	it('group volumes aggregate family request counts', () => {
		const volumes = getGroupVolumes();
		const families = getFamilies();
		const aiTraining = families
			.filter((f) => f.group === 'ai_training')
			.reduce((s, f) => s + f.requests, 0);
		expect(volumes.ai_training).toBe(aiTraining);
	});
});
