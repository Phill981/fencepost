import { describe, expect, it } from 'vitest';
import { getTraffic } from '../api/mock';
import type { UsagePoint } from '../types';
import {
	apiQuery,
	appendPage,
	applyFilters,
	bucketWindow,
	buildQuery,
	CLEARED,
	DEFAULT_FILTERS,
	drillFamilyPoint,
	drillHref,
	drillRouteClass,
	drillScoreBin,
	drillStackedBar,
	drillVerification,
	filterChips,
	hasFilters,
	parseFilters,
	sortRows,
	totalLine,
	type TrafficFilters
} from './trafficFilters';

const rows = getTraffic('24h');
const parse = (qs: string) => parseFilters(new URLSearchParams(qs));

describe('parseFilters', () => {
	it('returns defaults for an empty query string', () => {
		expect(parse('')).toEqual(DEFAULT_FILTERS);
	});

	it('reads every supported param', () => {
		const f = parse(
			'family=GPTBot&cls=unknown,human&verdict=block&route=%2Fdocs%2F*&country=US&asn=as14618' +
				'&flag=red&q=amazon&from=2026-10-14T11:00:00.000Z&to=2026-10-14T12:00:00.000Z' +
				'&score_min=60&score_max=85&sort=score&dir=asc'
		);
		expect(f).toEqual({
			family: 'GPTBot',
			cls: ['human', 'unknown'], // canonical order
			verdict: 'block',
			route: '/docs/*',
			country: 'US',
			asn: 'AS14618',
			flag: 'red',
			q: 'amazon',
			from: '2026-10-14T11:00:00.000Z',
			to: '2026-10-14T12:00:00.000Z',
			scoreMin: 60,
			scoreMax: 85,
			sort: 'score',
			dir: 'asc'
		});
	});

	it('maps the legacy verdict=<class> links onto cls', () => {
		const f = parse('verdict=unverified_automation');
		expect(f.verdict).toBe('');
		expect(f.cls).toEqual(['unverified_automation']);
		expect(buildQuery(f)).toBe('cls=unverified_automation');
	});

	it('ignores invalid values', () => {
		const f = parse(
			'verdict=banana&cls=robots&sort=banana&dir=sideways&asn=Hetzner&from=yesterday&score_min=101&score_max=x'
		);
		expect(f).toEqual(DEFAULT_FILTERS);
	});

	it('round-trips through buildQuery with every key', () => {
		const f: TrafficFilters = {
			family: 'Bytespider',
			cls: ['verified_search', 'unverified_automation'],
			verdict: 'tarpit',
			route: '/blog/*',
			country: 'CN',
			asn: 'AS4134',
			flag: 'red',
			q: 'china',
			from: '2026-10-14T10:00:00.000Z',
			to: '2026-10-14T11:00:00.000Z',
			scoreMin: 0,
			scoreMax: 20,
			sort: 'family',
			dir: 'asc'
		};
		expect(parseFilters(new URLSearchParams(buildQuery(f)))).toEqual(f);
	});

	it('buildQuery omits defaults so the canonical URL stays clean', () => {
		expect(buildQuery(DEFAULT_FILTERS)).toBe('');
		expect(buildQuery({ ...DEFAULT_FILTERS, route: '/docs/*' })).toBe('route=%2Fdocs%2F*');
		expect(hasFilters({ ...DEFAULT_FILTERS, sort: 'score' })).toBe(false);
		expect(hasFilters({ ...DEFAULT_FILTERS, scoreMin: 0 })).toBe(true);
		expect(buildQuery({ ...parse('q=a&family=b&sort=route'), ...CLEARED })).toBe('sort=route');
	});
});

describe('apiQuery', () => {
	it('sends every server filter, never the browser-only flag', () => {
		const qs = new URLSearchParams(
			apiQuery(parse('family=GPTBot&cls=human&asn=AS1&flag=red&score_min=5'), '7d')
		);
		expect(qs.get('range')).toBe('7d');
		expect(qs.get('family')).toBe('GPTBot');
		expect(qs.get('cls')).toBe('human');
		expect(qs.get('asn')).toBe('AS1');
		expect(qs.get('score_min')).toBe('5');
		expect(qs.has('flag')).toBe(false);
	});

	it('passes server sorts and cursor; client-only sorts ask for the default order', () => {
		const qs = new URLSearchParams(
			apiQuery(parse('sort=score&dir=asc'), '24h', { cursor: 'abc', limit: 50 })
		);
		expect([qs.get('sort'), qs.get('dir'), qs.get('cursor'), qs.get('limit')]).toEqual([
			'score',
			'asc',
			'abc',
			'50'
		]);
		expect(apiQuery(parse('sort=family'), '24h')).toBe('range=24h');
		expect(apiQuery(parse('sort=verdict&dir=asc'), '24h')).toBe('range=24h');
		expect(apiQuery(DEFAULT_FILTERS, '1h')).toBe('range=1h');
	});
});

describe('applyFilters', () => {
	it('filters by exact field matches', () => {
		const out = applyFilters(rows, { ...DEFAULT_FILTERS, cls: ['verified_search'] });
		expect(out.length).toBeGreaterThan(0);
		expect(out.every((r) => r.verdict === 'verified_search')).toBe(true);
		const blocked = applyFilters(rows, { ...DEFAULT_FILTERS, verdict: 'block' });
		expect(blocked.length).toBeGreaterThan(0);
		expect(blocked.every((r) => r.action === 'block')).toBe(true);
	});

	it('free-text search matches route and ASN, case-insensitively', () => {
		const out = applyFilters(rows, { ...DEFAULT_FILTERS, q: 'AMAZON' });
		expect(out.length).toBeGreaterThan(0);
		expect(out.every((r) => r.asn.toLowerCase().includes('amazon'))).toBe(true);
	});

	it('combines filters with AND semantics', () => {
		const route = rows[0].route;
		const family = rows.find((r) => r.route === route)!.family;
		const out = applyFilters(rows, { ...DEFAULT_FILTERS, route, family });
		expect(out.every((r) => r.route === route && r.family === family)).toBe(true);
	});

	describe('flag filter', () => {
		// First row is flagged red, everything else unflagged.
		const flagOf = (id: string) => (id === rows[0].id ? 'red' : null);

		it('"any" keeps only flagged rows', () => {
			const out = applyFilters(rows, { ...DEFAULT_FILTERS, flag: 'any' }, flagOf);
			expect(out.map((r) => r.id)).toEqual([rows[0].id]);
		});

		it('"none" keeps only unflagged rows', () => {
			const out = applyFilters(rows, { ...DEFAULT_FILTERS, flag: 'none' }, flagOf);
			expect(out.some((r) => r.id === rows[0].id)).toBe(false);
			expect(out.length).toBe(rows.length - 1);
		});

		it('a flag id keeps only rows carrying exactly that flag', () => {
			const red = applyFilters(rows, { ...DEFAULT_FILTERS, flag: 'red' }, flagOf);
			expect(red.map((r) => r.id)).toEqual([rows[0].id]);
			const custom = applyFilters(rows, { ...DEFAULT_FILTERS, flag: 'c_abc123' }, flagOf);
			expect(custom).toEqual([]);
		});

		it('ignores flags entirely when no lookup is provided', () => {
			const out = applyFilters(rows, { ...DEFAULT_FILTERS, flag: 'any' });
			expect(out).toEqual([]);
		});
	});
});

describe('sortRows', () => {
	it('sorts by timestamp descending by default order', () => {
		const out = sortRows(rows, 'ts', 'desc');
		const times = out.map((r) => Date.parse(r.ts));
		expect([...times].sort((a, b) => b - a)).toEqual(times);
	});

	it('sorts numerically by score in both directions', () => {
		const asc = sortRows(rows, 'score', 'asc').map((r) => r.score);
		expect([...asc].sort((a, b) => a - b)).toEqual(asc);
		const desc = sortRows(rows, 'score', 'desc').map((r) => r.score);
		expect([...desc].sort((a, b) => b - a)).toEqual(desc);
	});

	it('is deterministic on ties and does not mutate its input', () => {
		const before = rows.slice();
		const a = sortRows(rows, 'country', 'asc').map((r) => r.id);
		const b = sortRows(rows, 'country', 'asc').map((r) => r.id);
		expect(a).toEqual(b);
		expect(rows).toEqual(before);
	});
});

describe('applyFilters with the server semantics', () => {
	it('route patterns: exact, or a trailing * prefix', () => {
		const r = rows[0];
		const mk = (route: string) => ({ ...r, id: route, route });
		const set = [mk('/blog/a'), mk('/blog/b'), mk('/blogger'), mk('/docs')];
		const ids = (route: string) =>
			applyFilters(set, { ...DEFAULT_FILTERS, route }).map((x) => x.id);
		expect(ids('/blog/*')).toEqual(['/blog/a', '/blog/b']);
		expect(ids('/blog*')).toEqual(['/blog/a', '/blog/b', '/blogger']);
		expect(ids('/docs')).toEqual(['/docs']);
	});

	it('time window, score range, ASN and free text over family', () => {
		const sorted = sortRows(rows, 'ts', 'asc');
		const win = { from: sorted[10].ts, to: sorted[20].ts };
		const inWin = applyFilters(rows, { ...DEFAULT_FILTERS, ...win });
		expect(inWin.length).toBe(10); // [from, to)
		const hi = applyFilters(rows, { ...DEFAULT_FILTERS, scoreMin: 60, scoreMax: 100 });
		expect(hi.length).toBeGreaterThan(0);
		expect(hi.every((x) => x.score >= 0.6)).toBe(true);
		const asn = rows[0].asn.split(' ')[0];
		const byAsn = applyFilters(rows, { ...DEFAULT_FILTERS, asn });
		expect(byAsn.every((x) => x.asn.startsWith(asn + ' ') || x.asn === asn)).toBe(true);
		const fam = rows[0].family;
		const byText = applyFilters(rows, { ...DEFAULT_FILTERS, q: fam.toUpperCase() });
		expect(byText.some((x) => x.family === fam)).toBe(true);
	});
});

describe('cursor paging helpers', () => {
	it('appendPage keeps order and never duplicates rows', () => {
		const a = rows.slice(0, 5);
		const b = rows.slice(3, 8);
		expect(appendPage(a, b).map((r) => r.id)).toEqual(rows.slice(0, 8).map((r) => r.id));
		expect(appendPage([], a)).toEqual(a);
	});

	it('totalLine reads as an approximate count', () => {
		expect(totalLine(12400)).toBe('~12,400 matching requests');
		expect(totalLine(1)).toBe('~1 matching request');
	});
});

describe('drill-down mappings', () => {
	const points: UsagePoint[] = [0, 1, 2].map((i) => ({
		ts: new Date(Date.parse('2026-10-14T09:00:00Z') + i * 3600_000).toISOString(),
		counts: {
			human: 1,
			verified_search: 1,
			verified_ai_crawler: 1,
			unverified_automation: 1,
			unknown: 1
		}
	}));
	const q = (href: string) => parseFilters(new URL(href, 'http://x').searchParams);

	it('bucketWindow spans one bucket, using the previous step for the last one', () => {
		const starts = points.map((p) => p.ts);
		expect(bucketWindow(starts, 0)).toEqual({
			from: '2026-10-14T09:00:00.000Z',
			to: '2026-10-14T10:00:00.000Z'
		});
		expect(bucketWindow(starts, 2).to).toBe('2026-10-14T12:00:00.000Z');
		expect(bucketWindow(['2026-10-14T09:00:00Z'], 0, 300_000).to).toBe('2026-10-14T09:05:00.000Z');
	});

	it('StackedBar: a column → its window, a segment → window + class', () => {
		expect(drillStackedBar(points, 1, null)).toBe(
			'/traffic?from=2026-10-14T10%3A00%3A00.000Z&to=2026-10-14T11%3A00%3A00.000Z'
		);
		const seg = q(drillStackedBar(points, 1, 'unverified_automation'));
		expect(seg.cls).toEqual(['unverified_automation']);
		expect([seg.from, seg.to]).toEqual(['2026-10-14T10:00:00.000Z', '2026-10-14T11:00:00.000Z']);
	});

	it('verification LineChart: series → its classes; whole column → all automation', () => {
		expect(q(drillVerification(points, 0, 'verified')).cls).toEqual([
			'verified_search',
			'verified_ai_crawler'
		]);
		expect(q(drillVerification(points, 0, 'unverified')).cls).toEqual([
			'unverified_automation',
			'unknown'
		]);
		expect(q(drillVerification(points, 0, null)).cls).not.toContain('human');
	});

	it('Histogram bin → score range; MiniStack segment → route + class', () => {
		const bin = q(drillScoreBin({ from: 60, to: 65 }));
		expect([bin.scoreMin, bin.scoreMax]).toEqual([60, 65]);
		expect(drillRouteClass('/docs/*', null)).toBe('/traffic?route=%2Fdocs%2F*');
		const seg = q(drillRouteClass('/docs/*', 'verified_ai_crawler'));
		expect([seg.route, seg.cls]).toEqual(['/docs/*', ['verified_ai_crawler']]);
	});

	it('family LineChart point → window + family; drillHref resets other filters', () => {
		const f = q(
			drillFamilyPoint(
				points.map((p) => p.ts),
				2,
				'OAI-SearchBot'
			)
		);
		expect(f.family).toBe('OAI-SearchBot');
		expect(f.from).toBe('2026-10-14T11:00:00.000Z');
		expect(drillFamilyPoint([], 0, 'X')).toBe('/traffic?family=X');
		expect(drillHref({})).toBe('/traffic');
	});

	it('drill filters show up as removable chips', () => {
		const f = q(drillStackedBar(points, 0, 'human'));
		const chips = filterChips({ ...f, asn: 'AS1', scoreMin: 60, scoreMax: 85 });
		expect(chips.map((c) => c.key)).toEqual(['cls', 'asn', 'window', 'score']);
		expect(chips[2].label).toBe('2026-10-14 09:00 – 10:00 UTC');
		expect(chips[3].label).toBe('score 0.60–0.85');
		const cleared = chips.reduce((acc, c) => ({ ...acc, ...c.clear }), f);
		expect(buildQuery(cleared)).toBe('');
	});
});
