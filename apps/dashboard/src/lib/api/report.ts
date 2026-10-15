/**
 * Public bot report (shareable, anonymized) + the "Most scraped pages" panel.
 *
 * Self-contained like `./metadata.ts`: its own control-plane helpers and mock,
 * so it never races the main api/mock modules.
 *
 * The public report has a stricter rule than every other panel: the mock is
 * served ONLY when no control plane is configured (`PUBLIC_CONTROL_URL` unset,
 * i.e. the standalone demo). On a real deployment a failed fetch is an
 * "unavailable" state, never mock data — a shared link must not show invented
 * numbers. The same goes for share-link management: a fake token would be a
 * dead link, so errors surface instead of falling back.
 *
 * Authenticated calls carry the selected site (`withSite`); the public
 * `/public/report/{token}` call is site-agnostic by design and never does.
 */
import { env } from '$env/dynamic/public';
import type { TimeRange, Verdict } from '../types';
import { csrfHeaders } from './csrf';
import { withSite } from './site';

const TIMEOUT_MS = 2500;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

/** True when the dashboard talks to a real control plane. */
export function hasControlPlane(): boolean {
	return baseUrl() !== '';
}

/* ------------------------------------------------------------------ */
/* Types — mirror apps/control services/report.py (the public contract) */
/* ------------------------------------------------------------------ */

/** A public share: `pct` is null when bucketed to "<1%". */
export interface Share {
	pct: number | null;
	text: string;
}

export interface ReportClass extends Share {
	class: Verdict;
	label: string;
}

export interface ReportFamily extends Share {
	name: string;
	operator: string;
	purpose: string;
}

export type ReportRange = '7d' | '30d';

export interface PublicReport {
	site: string;
	siteNameHidden: boolean;
	range: ReportRange;
	from: string;
	to: string;
	generatedAt: string;
	/** Rounded to two significant figures by the server. */
	totalRequests: number;
	automated: Share;
	classes: ReportClass[];
	/** Top families by share of automated requests. */
	families: ReportFamily[];
	blocked: Share;
	impersonators: Share;
}

export type ReportResult =
	| { state: 'ok'; report: PublicReport; demo: boolean }
	| { state: 'notfound' }
	| { state: 'unavailable' };

export interface ReportShare {
	id: string;
	prefix: string;
	range: ReportRange;
	showName: boolean;
	createdAt: string;
}

export interface CreatedShare {
	token: string;
	url: string;
	share: ReportShare;
}

export interface MostScrapedRow {
	route: string;
	automatedRequests: number;
	families: number;
	topFamily: string;
	/** Automated fraction of the route's requests, 0–1. */
	automatedShare: number;
}

export interface MostScrapedView {
	range: TimeRange;
	rows: MostScrapedRow[];
	demo?: boolean;
}

/* ------------------------------------------------------------------ */
/* Formatting helpers                                                  */
/* ------------------------------------------------------------------ */

/** Bar width (percent) for a share; "<1%" still gets a visible sliver. */
export function shareWidth(s: Share): number {
	if (s.pct === null) return 0.5;
	return Math.max(0, Math.min(100, s.pct));
}

/** "about 10,000" — the total is already rounded server-side, say so. */
export function fmtApprox(n: number): string {
	if (n === 0) return 'no';
	return `about ${n.toLocaleString('en-US')}`;
}

export function rangePhrase(range: ReportRange): string {
	return range === '30d' ? 'this month' : 'this week';
}

export function reportTitle(r: Pick<PublicReport, 'site' | 'range' | 'siteNameHidden'>): string {
	const who = r.siteNameHidden ? 'a Fencepost site' : r.site;
	return `Who crawled ${who} ${rangePhrase(r.range)}`;
}

export function reportDescription(r: PublicReport): string {
	const top = r.families
		.slice(0, 3)
		.map((f) => f.name)
		.join(', ');
	const tail = top ? ` Top crawlers: ${top}.` : '';
	return `${r.automated.text} of requests were automated ${rangePhrase(r.range)}.${tail}`;
}

/** Plain-language list of everything the public report shows — and never shows. */
export const PUBLIC_FIELDS: string[] = [
	'Your site name (unless hidden) and the report period',
	'Total requests, rounded to two significant figures (12,345 → 12,000)',
	'The share of automated traffic',
	'The share of each traffic class: human, verified search, verified AI crawler, unverified automation, unknown',
	'The top 10 bot families by share, with operator and purpose; anything under 1% shows as "<1%"',
	'The share of requests blocked, and the share from impersonators'
];

export const NEVER_PUBLIC: string[] = [
	'Routes or page paths',
	'IP addresses or prefixes, ASNs, countries',
	'TLS fingerprints (JA4) or user agents',
	'Exact request counts',
	'Your policy and its rules'
];

/* ------------------------------------------------------------------ */
/* Mocks (standalone demo only)                                        */
/* ------------------------------------------------------------------ */

export const MOCK_REPORT: PublicReport = {
	site: 'example.com',
	siteNameHidden: false,
	range: '7d',
	from: '2026-10-07',
	to: '2026-10-14',
	generatedAt: '2026-10-14',
	totalRequests: 1_200_000,
	automated: { pct: 46.2, text: '46.2%' },
	classes: [
		{ class: 'human', label: 'Human', pct: 53.8, text: '53.8%' },
		{ class: 'verified_search', label: 'Verified search', pct: 14.1, text: '14.1%' },
		{ class: 'verified_ai_crawler', label: 'Verified AI crawler', pct: 21.7, text: '21.7%' },
		{ class: 'unverified_automation', label: 'Unverified automation', pct: 8.9, text: '8.9%' },
		{ class: 'unknown', label: 'Unknown', pct: 1.5, text: '1.5%' }
	],
	families: [
		{ name: 'Googlebot', operator: 'Google', purpose: 'Search engine', pct: 24.3, text: '24.3%' },
		{ name: 'GPTBot', operator: 'OpenAI', purpose: 'AI training', pct: 18.6, text: '18.6%' },
		{ name: 'ClaudeBot', operator: 'Anthropic', purpose: 'AI training', pct: 11.2, text: '11.2%' },
		{ name: 'Bytespider', operator: 'ByteDance', purpose: 'AI training', pct: 9.4, text: '9.4%' },
		{ name: 'scrapy', operator: 'Unidentified', purpose: 'Raw tool', pct: 7.7, text: '7.7%' },
		{ name: 'bingbot', operator: 'Microsoft', purpose: 'Search engine', pct: 6.1, text: '6.1%' },
		{ name: 'PerplexityBot', operator: 'Perplexity', purpose: 'AI search', pct: 4.8, text: '4.8%' },
		{ name: 'OAI-SearchBot', operator: 'OpenAI', purpose: 'AI search', pct: 3.9, text: '3.9%' },
		{ name: 'CCBot', operator: 'Common Crawl', purpose: 'AI training', pct: 2.2, text: '2.2%' },
		{ name: 'ChatGPT-User', operator: 'OpenAI', purpose: 'AI agent', pct: null, text: '<1%' }
	],
	blocked: { pct: 9.3, text: '9.3%' },
	impersonators: { pct: 1.6, text: '1.6%' }
};

const MOCK_SCRAPED: Array<Omit<MostScrapedRow, 'automatedRequests'> & { perDay: number }> = [
	{
		route: '/blog/*',
		perDay: 18_400,
		families: 7,
		topFamily: 'openai:gptbot',
		automatedShare: 0.8213
	},
	{
		route: '/docs/*',
		perDay: 9_600,
		families: 5,
		topFamily: 'anthropic:claudebot',
		automatedShare: 0.661
	},
	{
		route: '/pricing',
		perDay: 2_100,
		families: 4,
		topFamily: 'bytedance:bytespider',
		automatedShare: 0.4387
	},
	{
		route: '/changelog',
		perDay: 1_300,
		families: 3,
		topFamily: 'raw:scrapy',
		automatedShare: 0.5902
	},
	{
		route: '/api/search',
		perDay: 640,
		families: 2,
		topFamily: 'raw:python-requests',
		automatedShare: 0.9411
	}
];

const RANGE_DAYS: Record<TimeRange, number> = { '1h': 1 / 24, '24h': 1, '7d': 7, '30d': 30 };

/** Deterministic demo view of the most-scraped ranking, scaled to the range. */
export function getMostScraped(range: TimeRange): MostScrapedView {
	const days = RANGE_DAYS[range];
	return {
		range,
		rows: MOCK_SCRAPED.map(({ perDay, ...r }) => ({
			...r,
			automatedRequests: Math.max(1, Math.round(perDay * days))
		})),
		demo: true
	};
}

/* ------------------------------------------------------------------ */
/* Fetchers                                                            */
/* ------------------------------------------------------------------ */

/** The public report. Mock ONLY when no control plane is configured. */
export async function fetchPublicReport(token: string): Promise<ReportResult> {
	const base = baseUrl();
	if (!base) return { state: 'ok', report: MOCK_REPORT, demo: true };
	try {
		const res = await fetch(`${base}/public/report/${encodeURIComponent(token)}`, {
			signal: AbortSignal.timeout(TIMEOUT_MS * 2),
			headers: { accept: 'application/json' },
			credentials: 'omit'
		});
		if (res.status === 404) return { state: 'notfound' };
		if (!res.ok) return { state: 'unavailable' };
		return { state: 'ok', report: (await res.json()) as PublicReport, demo: false };
	} catch {
		return { state: 'unavailable' };
	}
}

/* Share management. No control plane → a local demo store; with one → real
 * calls whose errors propagate (never a fake link on a real deployment). */
let demoShare: ReportShare | null = null;

function demoToken(): string {
	const bytes = new Uint8Array(32);
	crypto.getRandomValues(bytes);
	let s = '';
	for (const b of bytes) s += String.fromCharCode(b);
	return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
	const res = await fetch(`${baseUrl()}/api/v1${withSite(path)}`, {
		method,
		signal: AbortSignal.timeout(TIMEOUT_MS),
		credentials: 'include',
		headers: {
			'content-type': 'application/json',
			accept: 'application/json',
			...csrfHeaders(method)
		},
		body: body === undefined ? undefined : JSON.stringify(body)
	});
	if (!res.ok) throw new Error(`control plane responded ${res.status}`);
	return (res.status === 204 ? undefined : await res.json()) as T;
}

export const shareApi = {
	get: async (siteId: string): Promise<ReportShare | null> => {
		if (!hasControlPlane()) return demoShare;
		const out = await call<{ share: ReportShare | null }>(
			'GET',
			`/sites/${encodeURIComponent(siteId)}/report-share`
		);
		return out.share;
	},

	create: async (siteId: string, range: ReportRange, showName: boolean): Promise<CreatedShare> => {
		if (!hasControlPlane()) {
			const token = demoToken();
			demoShare = {
				id: 'rsh_demo',
				prefix: `${token.slice(0, 6)}…`,
				range,
				showName,
				createdAt: new Date().toISOString().slice(0, 19) + 'Z'
			};
			const origin = typeof location === 'undefined' ? '' : location.origin;
			return { token, url: `${origin}/r/${token}`, share: demoShare };
		}
		return call('POST', `/sites/${encodeURIComponent(siteId)}/report-share`, {
			range,
			showName
		});
	},

	update: async (
		siteId: string,
		patch: { range?: ReportRange; showName?: boolean }
	): Promise<ReportShare> => {
		if (!hasControlPlane()) {
			if (!demoShare) throw new Error('no active share');
			demoShare = { ...demoShare, ...patch };
			return demoShare;
		}
		const out = await call<{ share: ReportShare }>(
			'PATCH',
			`/sites/${encodeURIComponent(siteId)}/report-share`,
			patch
		);
		return out.share;
	},

	revoke: async (siteId: string): Promise<void> => {
		if (!hasControlPlane()) {
			demoShare = null;
			return;
		}
		await call('DELETE', `/sites/${encodeURIComponent(siteId)}/report-share`);
	}
};

/** Most-scraped routes; mock (flagged demo) when the control plane is absent or fails. */
export async function fetchMostScraped(range: TimeRange): Promise<MostScrapedView> {
	const base = baseUrl();
	if (!base) return getMostScraped(range);
	try {
		const res = await fetch(`${base}/api/v1${withSite(`/stats/most-scraped?range=${range}`)}`, {
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: { accept: 'application/json' }
		});
		if (!res.ok) throw new Error(`control plane responded ${res.status}`);
		return (await res.json()) as MostScrapedView;
	} catch {
		return getMostScraped(range);
	}
}
