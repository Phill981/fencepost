import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('$env/dynamic/public', () => ({ env: {} }));

import type { TimeRange } from '../types';
import {
	defaultDir,
	fmtDelta,
	fmtLastEvent,
	getPortfolio,
	PORTFOLIO_ANCHOR,
	portfolioApi,
	sortSites,
	totalsOf,
	type PortfolioSite
} from './portfolio';

afterEach(() => vi.unstubAllGlobals());

const POINTS: Record<TimeRange, number> = { '1h': 12, '24h': 24, '7d': 28, '30d': 30 };

describe('portfolio mock', () => {
	it('is deterministic and flagged demo', () => {
		expect(getPortfolio('24h')).toEqual(getPortfolio('24h'));
		expect(getPortfolio('24h').demo).toBe(true);
	});

	it('has several sites in both modes with a trend per range', () => {
		for (const range of Object.keys(POINTS) as TimeRange[]) {
			const p = getPortfolio(range);
			expect(p.range).toBe(range);
			expect(p.sites.length).toBeGreaterThanOrEqual(3);
			expect(new Set(p.sites.map((s) => s.mode))).toEqual(new Set(['monitor', 'enforce']));
			for (const s of p.sites) expect(s.trend).toHaveLength(POINTS[range]);
		}
	});

	it('totals add up and weight automated % by requests', () => {
		const p = getPortfolio('7d');
		expect(p.totals.sites).toBe(p.sites.length);
		expect(p.totals.requests).toBe(p.sites.reduce((s, x) => s + x.requests, 0));
		expect(p.totals.blocked).toBe(p.sites.reduce((s, x) => s + x.blocked, 0));
		const t = totalsOf([
			{ ...p.sites[0], requests: 900, automatedPct: 10 },
			{ ...p.sites[1], requests: 100, automatedPct: 90 }
		]);
		expect(t.automatedPct).toBe(18);
	});

	it('scales with the range', () => {
		const day = getPortfolio('24h').totals.requests;
		expect(getPortfolio('7d').totals.requests).toBeGreaterThan(day);
		expect(getPortfolio('1h').totals.requests).toBeLessThan(day);
	});
});

describe('sortSites', () => {
	const sites = getPortfolio('24h').sites;

	it('sorts numbers descending and names ascending by default', () => {
		const byReq = sortSites(sites, 'requests', defaultDir('requests')).map((s) => s.requests);
		expect(byReq).toEqual([...byReq].sort((a, b) => b - a));
		const byName = sortSites(sites, 'name', defaultDir('name')).map((s) => s.name);
		expect(byName).toEqual([...byName].sort());
		expect(defaultDir('alerts24h')).toBe('desc');
	});

	it('does not mutate its input and flips with direction', () => {
		const before = sites.map((s) => s.id);
		const asc = sortSites(sites, 'blockedPct', 'asc').map((s) => s.id);
		const desc = sortSites(sites, 'blockedPct', 'desc').map((s) => s.id);
		expect(sites.map((s) => s.id)).toEqual(before);
		expect(asc).toEqual([...desc].reverse());
	});

	it('puts sites that never reported last when sorting by recency', () => {
		const silent: PortfolioSite = { ...sites[0], id: 'silent', name: 'zz', lastEvent: null };
		const sorted = sortSites([silent, ...sites], 'lastEvent', 'desc');
		expect(sorted.at(-1)?.id).toBe('silent');
	});

	it('sorts by SDK heartbeat with the sites that need a look first', () => {
		const states = ['ok', 'never', 'stale', undefined] as const;
		const mixed = sites.slice(0, 4).map((s, i) => ({ ...s, sdkHeartbeat: states[i] }));
		const order = sortSites(mixed, 'sdk', defaultDir('sdk')).map((s) => s.sdkHeartbeat ?? 'never');
		expect(order).toEqual(['never', 'never', 'stale', 'ok']);
	});

	it('breaks ties by name', () => {
		const tied = sites.map((s) => ({ ...s, alerts24h: 1 }));
		const names = sortSites(tied, 'alerts24h', 'desc').map((s) => s.name);
		expect(names).toEqual([...names].sort());
	});
});

describe('formatting', () => {
	it('formats deltas as % change or points', () => {
		expect(fmtDelta(12.46, '%')).toBe('+12.5%');
		expect(fmtDelta(-2.1, 'pts')).toBe('−2.1 pts');
		expect(fmtDelta(0, '%')).toBe('±0%');
	});

	it('formats last event relative to now', () => {
		const iso = (msAgo: number) => new Date(PORTFOLIO_ANCHOR - msAgo).toISOString();
		expect(fmtLastEvent(null, PORTFOLIO_ANCHOR)).toBe('—');
		expect(fmtLastEvent(iso(5_000), PORTFOLIO_ANCHOR)).toBe('just now');
		expect(fmtLastEvent(iso(12 * 60_000), PORTFOLIO_ANCHOR)).toBe('12m ago');
		expect(fmtLastEvent(iso(3 * 3_600_000), PORTFOLIO_ANCHOR)).toBe('3h ago');
		expect(fmtLastEvent(iso(2 * 86_400_000), PORTFOLIO_ANCHOR)).toBe('2d ago');
	});
});

describe('portfolioApi', () => {
	it('falls back to the mock without a control plane URL', async () => {
		const fetchSpy = vi.fn();
		vi.stubGlobal('fetch', fetchSpy);
		expect(await portfolioApi.portfolio('30d')).toEqual(getPortfolio('30d'));
		expect(fetchSpy).not.toHaveBeenCalled();
	});
});
