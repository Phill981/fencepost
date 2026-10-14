import { describe, expect, it } from 'vitest';
import { getTraffic } from '../api/mock';
import {
	applyFilters,
	buildQuery,
	DEFAULT_FILTERS,
	parseFilters,
	sortRows,
	type TrafficFilters
} from './trafficFilters';

const rows = getTraffic('24h');

describe('parseFilters', () => {
	it('returns defaults for an empty query string', () => {
		expect(parseFilters(new URLSearchParams())).toEqual(DEFAULT_FILTERS);
	});

	it('reads every supported param', () => {
		const f = parseFilters(
			new URLSearchParams(
				'family=GPTBot&verdict=unknown&route=%2Fdocs%2F*&country=US&flag=red&q=amazon&sort=score&dir=asc'
			)
		);
		expect(f).toEqual({
			family: 'GPTBot',
			verdict: 'unknown',
			route: '/docs/*',
			country: 'US',
			flag: 'red',
			q: 'amazon',
			sort: 'score',
			dir: 'asc'
		});
	});

	it('ignores invalid verdict, sort and dir values', () => {
		const f = parseFilters(new URLSearchParams('verdict=banana&sort=banana&dir=sideways'));
		expect(f.verdict).toBe('');
		expect(f.sort).toBe('ts');
		expect(f.dir).toBe('desc');
	});

	it('round-trips through buildQuery', () => {
		const f: TrafficFilters = {
			family: 'Bytespider',
			verdict: 'unverified_automation',
			route: '/blog/*',
			country: 'CN',
			flag: 'red',
			q: 'china',
			sort: 'family',
			dir: 'asc'
		};
		expect(parseFilters(new URLSearchParams(buildQuery(f)))).toEqual(f);
	});

	it('buildQuery omits defaults so the canonical URL stays clean', () => {
		expect(buildQuery(DEFAULT_FILTERS)).toBe('');
		expect(buildQuery({ ...DEFAULT_FILTERS, route: '/docs/*' })).toBe('route=%2Fdocs%2F*');
	});
});

describe('applyFilters', () => {
	it('filters by exact field matches', () => {
		const out = applyFilters(rows, { ...DEFAULT_FILTERS, verdict: 'verified_search' });
		expect(out.length).toBeGreaterThan(0);
		expect(out.every((r) => r.verdict === 'verified_search')).toBe(true);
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
