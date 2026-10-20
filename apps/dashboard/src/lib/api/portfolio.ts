/**
 * Agency / multi-site portfolio: every site of the org on one screen.
 *
 * Self-contained (own `get` helper + deterministic mock, like `./metadata.ts`)
 * so it never races the main api/mock modules. `GET /api/v1/portfolio` is
 * org-scoped server-side, so it deliberately carries no `?site=`.
 */
import { t } from '$lib/i18n/translate';
import { fmtPct } from '$lib/utils/format';
import type { SdkHeartbeat, TimeRange } from '../types';
import { liveGet } from './live';

/** Same fixed anchor as mock.ts, so relative times are stable. */
export const PORTFOLIO_ANCHOR = Date.parse('2026-10-14T12:00:00Z');

export type SiteMode = 'monitor' | 'enforce';

/** `requests`/`blocked` are % change; the three `*Pct` are percentage points. */
export interface PortfolioDelta {
	requests: number;
	automatedPct: number;
	blocked: number;
	blockedPct: number;
	verifiedPct: number;
}

export interface PortfolioSite {
	id: string;
	name: string;
	domains: string[];
	status: string;
	mode: SiteMode;
	requests: number;
	automatedPct: number;
	blocked: number;
	blockedPct: number;
	/** Share of automated traffic that verified (same as Overview). */
	verifiedPct: number;
	trend: number[];
	topFamily: string | null;
	alerts24h: number;
	lastEvent: string | null;
	/** SDK heartbeat (absent from older servers): connected / stale (> 10 min) / never seen. */
	sdkHeartbeat?: SdkHeartbeat;
	sdkLastSeen?: string | null;
	delta: PortfolioDelta;
}

export interface PortfolioTotals {
	sites: number;
	requests: number;
	automatedPct: number;
	blocked: number;
	alerts24h?: number;
}

export interface Portfolio {
	range: TimeRange;
	sites: PortfolioSite[];
	totals: PortfolioTotals;
	demo?: boolean;
}

/* ------------------------------------------------------------------ */
/* Mock                                                                */
/* ------------------------------------------------------------------ */

function rng(seed: number): () => number {
	let a = seed >>> 0;
	return () => {
		a |= 0;
		a = (a + 0x6d2b79f5) | 0;
		let t = Math.imul(a ^ (a >>> 15), 1 | a);
		t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
		return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
	};
}

const RANGE_DAYS: Record<TimeRange, number> = { '1h': 1 / 24, '24h': 1, '7d': 7, '30d': 30 };
const RANGE_POINTS: Record<TimeRange, number> = { '1h': 12, '24h': 24, '7d': 28, '30d': 30 };

const MOCK_DEFS: Array<{
	id: string;
	name: string;
	domain: string;
	mode: SiteMode;
	perDay: number;
	automatedPct: number;
	blockedPct: number;
	verifiedPct: number;
	topFamily: string;
	alerts24h: number;
	lastMinAgo: number;
	prev: number;
}> = [
	// The first two match mock.getSites() so the rail switcher follows a row click.
	{
		id: 'site_8f3k2m',
		name: 'acme-docs',
		domain: 'docs.acme.dev',
		mode: 'enforce',
		perDay: 182_000,
		automatedPct: 41.2,
		blockedPct: 6.8,
		verifiedPct: 58.4,
		topFamily: 'GPTBot',
		alerts24h: 2,
		lastMinAgo: 0.2,
		prev: 0.91
	},
	{
		id: 'site_2p9x7q',
		name: 'acme-www',
		domain: 'www.acme.dev',
		mode: 'monitor',
		perDay: 64_000,
		automatedPct: 63.5,
		blockedPct: 9.4,
		verifiedPct: 44.0,
		topFamily: 'ClaudeBot',
		alerts24h: 0,
		lastMinAgo: 1,
		prev: 1.08
	},
	{
		id: 'site_5t1h8c',
		name: 'acme-shop',
		domain: 'shop.acme.dev',
		mode: 'enforce',
		perDay: 23_500,
		automatedPct: 77.4,
		blockedPct: 21.6,
		verifiedPct: 22.5,
		topFamily: 'Bytespider',
		alerts24h: 3,
		lastMinAgo: 4,
		prev: 0.64
	},
	{
		id: 'site_9w4r2n',
		name: 'acme-status',
		domain: 'status.acme.dev',
		mode: 'monitor',
		perDay: 2_400,
		automatedPct: 28.9,
		blockedPct: 0,
		verifiedPct: 71.3,
		topFamily: 'Googlebot',
		alerts24h: 0,
		lastMinAgo: 95,
		prev: 0.97
	}
];

const round1 = (n: number) => Math.round(n * 10) / 10;

/** Deterministic portfolio for the standalone demo and tests. */
export function getPortfolio(range: TimeRange): Portfolio {
	const days = RANGE_DAYS[range];
	const points = RANGE_POINTS[range];
	const sites: PortfolioSite[] = MOCK_DEFS.map((d, i) => {
		const rand = rng(7100 + i);
		const requests = Math.max(1, Math.round(d.perDay * days));
		const blocked = Math.round((requests * d.blockedPct) / 100);
		const mean = requests / points;
		return {
			id: d.id,
			name: d.name,
			domains: [d.domain],
			status: 'active',
			mode: d.mode,
			requests,
			automatedPct: d.automatedPct,
			blocked,
			blockedPct: d.blockedPct,
			verifiedPct: d.verifiedPct,
			trend: Array.from({ length: points }, () => Math.round(mean * (0.75 + rand() * 0.5))),
			topFamily: d.topFamily,
			alerts24h: d.alerts24h,
			lastEvent: new Date(PORTFOLIO_ANCHOR - d.lastMinAgo * 60_000).toISOString(),
			sdkHeartbeat: d.lastMinAgo > 10 ? 'stale' : 'ok',
			sdkLastSeen: new Date(PORTFOLIO_ANCHOR - d.lastMinAgo * 60_000).toISOString(),
			delta: {
				requests: round1((1 / d.prev - 1) * 100),
				automatedPct: round1(1.5 - i),
				blocked: round1((1 / d.prev - 1) * 100),
				blockedPct: 0,
				verifiedPct: -0.8
			}
		};
	});
	return { range, sites, totals: totalsOf(sites), demo: true };
}

/** Org-wide totals; automated % is request-weighted, not a mean of means. */
export function totalsOf(sites: PortfolioSite[]): PortfolioTotals {
	const requests = sites.reduce((s, x) => s + x.requests, 0);
	const automated = sites.reduce((s, x) => s + (x.requests * x.automatedPct) / 100, 0);
	return {
		sites: sites.length,
		requests,
		automatedPct: requests === 0 ? 0 : round1((automated / requests) * 100),
		blocked: sites.reduce((s, x) => s + x.blocked, 0),
		alerts24h: sites.reduce((s, x) => s + x.alerts24h, 0)
	};
}

/* ------------------------------------------------------------------ */
/* Sorting + formatting                                                */
/* ------------------------------------------------------------------ */

export type SortKey =
	| 'name'
	| 'mode'
	| 'requests'
	| 'automatedPct'
	| 'blockedPct'
	| 'verifiedPct'
	| 'topFamily'
	| 'alerts24h'
	| 'lastEvent'
	| 'sdk';
export type SortDir = 'asc' | 'desc';

const HEARTBEAT_RANK: Record<SdkHeartbeat, number> = { ok: 0, stale: 1, never: 2 };

/** Text columns start ascending; numbers and recency start busiest/newest first. */
export function defaultDir(key: SortKey): SortDir {
	return key === 'name' || key === 'mode' || key === 'topFamily' ? 'asc' : 'desc';
}

function sortValue(s: PortfolioSite, key: SortKey): string | number {
	switch (key) {
		case 'name':
			return s.name.toLowerCase();
		case 'mode':
			return s.mode;
		case 'topFamily':
			return (s.topFamily ?? '').toLowerCase();
		case 'lastEvent':
			return s.lastEvent ? Date.parse(s.lastEvent) : -Infinity;
		case 'sdk':
			// Descending (the default) puts the sites that need a look first.
			return HEARTBEAT_RANK[s.sdkHeartbeat ?? 'never'];
		default:
			return s[key];
	}
}

/** A sorted copy; ties fall back to name so the order is stable. */
export function sortSites(sites: PortfolioSite[], key: SortKey, dir: SortDir): PortfolioSite[] {
	const sign = dir === 'asc' ? 1 : -1;
	return sites.slice().sort((a, b) => {
		const va = sortValue(a, key);
		const vb = sortValue(b, key);
		if (va < vb) return -sign;
		if (va > vb) return sign;
		return a.name.localeCompare(b.name);
	});
}

/** Signed delta label: `+12.5%` for relative change, `−2.1 pts` for points. */
export function fmtDelta(n: number, unit: '%' | 'pts'): string {
	const sign = n > 0 ? '+' : n < 0 ? '−' : '±';
	const abs = Math.abs(round1(n));
	return unit === '%' ? `${sign}${fmtPct(abs)}` : `${sign}${t('portfolio.pts', { n: abs })}`;
}

/** Relative "last event" label, `—` when a site has never reported. */
export function fmtLastEvent(iso: string | null, now: number = Date.now()): string {
	if (!iso) return '—';
	const s = Math.max(0, Math.floor((now - Date.parse(iso)) / 1000));
	if (s < 60) return t('portfolio.justNow');
	if (s < 3600) return t('time.agoMinutes', { n: Math.floor(s / 60) });
	if (s < 86_400) return t('time.agoHours', { n: Math.floor(s / 3600) });
	return t('time.agoDays', { n: Math.floor(s / 86_400) });
}

/* ------------------------------------------------------------------ */
/* Fetcher (control plane with mock fallback)                          */
/* ------------------------------------------------------------------ */

function get<T>(path: string, fallback: () => T): Promise<T> {
	return liveGet(path, fallback);
}

export const portfolioApi = {
	portfolio: (range: TimeRange): Promise<Portfolio> =>
		get(`/portfolio?range=${range}`, () => getPortfolio(range))
};
