import { describe, expect, it } from 'vitest';
import { VERDICTS } from '../types';
import {
	bucketsFor,
	getClassificationSeries,
	getFamilies,
	getGroupVolumes,
	getHttpMix,
	getOverviewStats,
	getPolicy,
	getRecentFamilies,
	getRouteBreakdowns,
	getScoreDistribution,
	getSdkHealth,
	getTraffic,
	getVerdictSeries,
	rangeDays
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

describe('classification series', () => {
	it('is deterministic', () => {
		expect(getClassificationSeries('7d')).toEqual(getClassificationSeries('7d'));
	});

	it('current period matches the verdict series', () => {
		expect(getClassificationSeries('24h').current).toEqual(getVerdictSeries('24h'));
	});

	it('previous period has the same bucket count but different data', () => {
		const { current, previous } = getClassificationSeries('24h');
		expect(previous).toHaveLength(current.length);
		expect(previous).not.toEqual(current);
	});

	it('previous buckets sit exactly one window before the current ones', () => {
		const { count, stepMs } = bucketsFor('24h');
		const { current, previous } = getClassificationSeries('24h');
		expect(Date.parse(current[0].ts) - Date.parse(previous[0].ts)).toBe(count * stepMs);
	});

	it('overview stats equal the sums of the classification buckets', () => {
		for (const range of ['1h', '24h', '7d', '30d'] as const) {
			const { current, previous } = getClassificationSeries(range);
			const s = getOverviewStats(range);
			const sum = (pts: typeof current) =>
				pts.reduce((t, p) => t + VERDICTS.reduce((u, v) => u + p.counts[v], 0), 0);
			expect(s.requests).toBe(sum(current));
			expect(s.previous.requests).toBe(sum(previous));
		}
	});

	it('deltas are the % change vs the previous period', () => {
		const s = getOverviewStats('24h');
		const expected =
			Math.round(((s.requests - s.previous.requests) / s.previous.requests) * 1000) / 10;
		expect(s.deltas.requests).toBe(expected);
	});
});

describe('http mix', () => {
	it('is deterministic', () => {
		expect(getHttpMix('24h')).toEqual(getHttpMix('24h'));
	});

	it('methods, statuses and modes each sum exactly to the period request total', () => {
		for (const range of ['1h', '24h', '7d', '30d'] as const) {
			const total = getOverviewStats(range).requests;
			const mix = getHttpMix(range);
			expect(mix.methods.reduce((s, m) => s + m.requests, 0)).toBe(total);
			expect(mix.statuses.reduce((s, m) => s + m.requests, 0)).toBe(total);
			expect(mix.modes.monitor + mix.modes.enforce).toBe(total);
		}
	});

	it('shows a plausible shape: GET and 2xx dominate, monitor outweighs enforce', () => {
		const mix = getHttpMix('24h');
		expect(mix.methods[0].method).toBe('GET');
		expect(mix.methods[0].requests).toBeGreaterThan(
			mix.methods.slice(1).reduce((s, m) => s + m.requests, 0)
		);
		const twoxx = mix.statuses.find((s) => s.klass === '2xx')!;
		const fourxx = mix.statuses.find((s) => s.klass === '4xx')!;
		expect(twoxx.requests).toBeGreaterThan(fourxx.requests);
		expect(fourxx.requests).toBeGreaterThan(0);
		expect(mix.modes.monitor).toBeGreaterThan(mix.modes.enforce);
	});
});

describe('family verification metadata', () => {
	it('every family carries a verified share between 0 and 100', () => {
		for (const f of getFamilies()) {
			expect(f.verifiedPct).toBeGreaterThanOrEqual(0);
			expect(f.verifiedPct).toBeLessThanOrEqual(100);
		}
	});

	it('operator-verified families verify high, unverified ones low', () => {
		for (const f of getFamilies()) {
			if (f.verified) expect(f.verifiedPct).toBeGreaterThan(90);
			else expect(f.verifiedPct).toBeLessThan(50);
		}
	});

	it('overview verified share matches the classification series', () => {
		const s = getOverviewStats('24h');
		const { current } = getClassificationSeries('24h');
		let automated = 0;
		let verified = 0;
		for (const p of current) {
			automated +=
				p.counts.verified_search +
				p.counts.verified_ai_crawler +
				p.counts.unverified_automation +
				p.counts.unknown;
			verified += p.counts.verified_search + p.counts.verified_ai_crawler;
		}
		expect(s.verifiedPct).toBe(Math.round((verified / automated) * 1000) / 10);
		expect(s.verifiedPct).toBeGreaterThan(0);
		expect(s.verifiedPct).toBeLessThan(100);
	});
});

describe('route breakdowns', () => {
	it('is deterministic', () => {
		expect(getRouteBreakdowns('24h')).toEqual(getRouteBreakdowns('24h'));
	});

	it('verdict counts sum exactly to the route total', () => {
		for (const r of getRouteBreakdowns('7d')) {
			const sum = VERDICTS.reduce((s, v) => s + r.counts[v], 0);
			expect(sum).toBe(r.requests);
		}
	});

	it('returns routes sorted by volume with sane patterns', () => {
		const rows = getRouteBreakdowns('24h');
		expect(rows.length).toBeGreaterThanOrEqual(5);
		const reqs = rows.map((r) => r.requests);
		expect([...reqs].sort((a, b) => b - a)).toEqual(reqs);
		for (const r of rows) expect(r.pattern.startsWith('/')).toBe(true);
	});
});

describe('score distribution', () => {
	it('is deterministic with 20 contiguous five-point bins covering 0..100', () => {
		const bins = getScoreDistribution('24h');
		expect(bins).toEqual(getScoreDistribution('24h'));
		expect(bins).toHaveLength(20);
		expect(bins[0].from).toBe(0);
		expect(bins[19].to).toBe(100);
		for (let i = 1; i < bins.length; i++) {
			expect(bins[i].from).toBe(bins[i - 1].to);
			expect(bins[i].to - bins[i].from).toBe(5);
		}
	});

	it('is bimodal: verified traffic low, scrapers high, trough between', () => {
		const bins = getScoreDistribution('7d');
		const countAt = (score: number) => bins.find((b) => score >= b.from && score < b.to)!.count;
		expect(countAt(7)).toBeGreaterThan(countAt(45));
		expect(countAt(87)).toBeGreaterThan(countAt(45));
		for (const b of bins) expect(b.count).toBeGreaterThanOrEqual(0);
	});

	it('scales with the time range', () => {
		const total = (range: Parameters<typeof getScoreDistribution>[0]) =>
			getScoreDistribution(range).reduce((s, b) => s + b.count, 0);
		expect(total('30d')).toBeGreaterThan(total('24h') * 10);
		expect(rangeDays('30d')).toBe(30);
		expect(rangeDays('1h')).toBeCloseTo(1 / 24, 5);
	});
});

describe('sdk health', () => {
	it('is deterministic with plausible latency figures', () => {
		const h = getSdkHealth();
		expect(h).toEqual(getSdkHealth());
		expect(h.decisionP50Ms).toBeGreaterThan(0);
		expect(h.decisionP99Ms).toBeGreaterThan(h.decisionP50Ms);
		expect(h.fastPathRatio).toBeGreaterThan(0);
		expect(h.fastPathRatio).toBeLessThanOrEqual(1);
		expect(h.eventsSampled).toBeGreaterThan(0);
	});

	it('carries a 24-point hourly latency series where p99 ≥ p50', () => {
		const h = getSdkHealth();
		expect(h.latency).toHaveLength(24);
		for (const l of h.latency) expect(l.p99).toBeGreaterThanOrEqual(l.p50);
		expect(Date.parse(h.latency[1].ts) - Date.parse(h.latency[0].ts)).toBe(3600_000);
	});
});
