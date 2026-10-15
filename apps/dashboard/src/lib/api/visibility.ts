/**
 * AI visibility: which AI search/agent crawlers read the site, what they read,
 * how fresh that is, which of them the policy keeps out — and the visits
 * arriving FROM AI assistants (chatgpt.com, perplexity.ai, claude.ai, ...).
 *
 * Self-contained on purpose — it carries its own PRNG, anchor and control-plane
 * `get` helper (mirroring `./blocked.ts`) so it never races the main api/mock
 * modules. The mock derives from a fixed seed and anchor, so the dashboard demos
 * standalone and tests can assert exact values.
 *
 * No-fabrication rule: live referrals come from the SDK-reported Referer HOST
 * (never the URL), scaled by each event's sample rate. The live endpoint
 * returns `referrals: []` when nothing matched in range, and `referrals: null`
 * plus a note only when the events store cannot answer (an un-migrated
 * ClickHouse without the referer_host column). Mock referrals are flagged
 * `demo: true`.
 */
import { labelMap, t } from '$lib/i18n/translate';
import { fmtNum, fmtPct } from '$lib/utils/format';
import { env } from '$env/dynamic/public';
import type { Action, TimeRange } from '../types';
import { withSite } from './site';

/** Fixed anchor so every mock timestamp is deterministic (same instant as mock.ts). */
export const VISIBILITY_ANCHOR = Date.parse('2026-10-14T12:00:00Z');

/* ------------------------------------------------------------------ */
/* Types                                                               */
/* ------------------------------------------------------------------ */

/** Catalog purpose: AI search + AI agent are the point; search engines are context. */
export type VisibilityPurpose = 'ai_search' | 'ai_agent' | 'search_engine';

export interface VisibilityFamily {
	/** Decided family id, e.g. "perplexity:perplexitybot". */
	id: string;
	operator: string;
	name: string;
	purpose: VisibilityPurpose;
	requests: number;
	/** Distinct routes this family fetched in the range. */
	routes: number;
	verifiedPct: number;
	lastSeen: string; // ISO timestamp
	/** Requests per bucket over the range (aligned with `buckets`). */
	trend: number[];
	/** What the current policy does to the genuine crawler. */
	action: Action;
	/** Why: "default" | "family_override" | "route:<pattern>". */
	source: string;
}

export interface RouteCrawler {
	id: string;
	name?: string;
	requests: number;
	/** Hours since this crawler last fetched the route. */
	hoursSince?: number;
}

export interface VisibilityRoute {
	route: string;
	requests: number;
	crawlers: RouteCrawler[];
	/** Hours since the freshest AI *search* fetch; null when only agents read it. */
	freshestHours: number | null;
}

export interface BlockedButValuable {
	id: string;
	name?: string;
	operator?: string;
	purpose?: VisibilityPurpose;
	action: Action;
	source: string;
	requestsPerDay: number;
}

export interface Referral {
	/** Referer host as stored (lowercased, no "www."), e.g. "chatgpt.com". */
	host: string;
	/** Assistant the host belongs to, e.g. "ChatGPT". */
	assistant: string;
	/** Visits in range, already scaled back up by the event sample rate. */
	visits: number;
	/** Percent of all visits in range (not attributed to a crawler). */
	share?: number;
	/** Visits per bucket (aligned with `buckets`). */
	trend: number[];
	/** Percent of that bucket's visits this assistant brought. */
	shareTrend?: number[];
	demo?: boolean;
}

export interface VisibilityTotals {
	aiSearchRequests: number;
	aiAgentRequests: number;
	crawlersSeen: number;
	routesIndexed: number;
	/** Visits referred by AI assistants; null when referrals are not available. */
	aiReferrals?: number | null;
}

export interface VisibilityView {
	range: TimeRange;
	/** ISO bucket starts the family trends are aligned to. */
	buckets?: string[];
	totals?: VisibilityTotals;
	families: VisibilityFamily[];
	routes: VisibilityRoute[];
	blockedButValuable: BlockedButValuable[];
	/**
	 * [] = tracked, no AI-referred visits in range; null = the events store
	 * cannot answer yet (see referralsNote). Never faked for live data.
	 */
	referrals: Referral[] | null;
	referralsNote?: string;
	demo?: boolean;
}

/** Mirrors control services/visibility.py REFERRALS_NOTE (column missing). */
export const REFERRALS_NOTE =
	'Referral tracking needs the referer_host column in ClickHouse: apply infra/clickhouse/002_referer.sql (SDK v0.2 reports the Referer host).';

export const REFERRALS_EMPTY = 'No visits from AI assistants yet in this range';

export type ReferralsState = 'note' | 'empty' | 'table';

/** Which of the three panel states a payload is in. */
export function referralsState(referrals: Referral[] | null | undefined): ReferralsState {
	if (referrals === null || referrals === undefined) return 'note';
	return referrals.length === 0 ? 'empty' : 'table';
}

export interface ReferralRow extends Referral {
	/** Percent of all visits, from the payload or (older payloads) of AI referrals. */
	sharePct: number;
	/** Sparkline series: share of visits per bucket, else raw visits. */
	spark: number[];
}

/** Table rows for the panel: busiest first, share and sparkline resolved. */
export function referralRows(referrals: Referral[]): ReferralRow[] {
	const total = referrals.reduce((s, r) => s + r.visits, 0);
	return referrals
		.slice()
		.sort((a, b) => b.visits - a.visits || a.host.localeCompare(b.host))
		.map((r) => ({
			...r,
			sharePct: r.share ?? (total === 0 ? 0 : Math.round((r.visits / total) * 1000) / 10),
			spark: r.shareTrend ?? r.trend
		}));
}

/** "3.3%", "<0.1%", "0%". */
export function shareLabel(pct: number): string {
	if (pct <= 0) return fmtPct(0);
	if (pct < 0.1) return `<${fmtPct(0.1)}`;
	return fmtPct(Math.round(pct * 10) / 10);
}

/* ------------------------------------------------------------------ */
/* Mapping logic (shared by the page and the mock; unit-tested)        */
/* ------------------------------------------------------------------ */

export const PURPOSE_LABELS = labelMap<VisibilityPurpose>({
	ai_search: 'vis.purpose.ai_search',
	ai_agent: 'vis.purpose.ai_agent',
	search_engine: 'vis.purpose.search_engine'
});

export const isAi = (p: VisibilityPurpose | undefined): boolean =>
	p === 'ai_search' || p === 'ai_agent';

/** Totals from the payload, or derived from families/routes when absent. */
export function visibilityTotals(view: VisibilityView): VisibilityTotals {
	if (view.totals) return view.totals;
	const ai = view.families.filter((f) => isAi(f.purpose));
	return {
		aiSearchRequests: ai
			.filter((f) => f.purpose === 'ai_search')
			.reduce((s, f) => s + f.requests, 0),
		aiAgentRequests: ai.filter((f) => f.purpose === 'ai_agent').reduce((s, f) => s + f.requests, 0),
		crawlersSeen: ai.length,
		routesIndexed: view.routes.filter((r) => r.freshestHours !== null).length,
		aiReferrals: view.referrals ? view.referrals.reduce((s, r) => s + r.visits, 0) : null
	};
}

/**
 * Entity-fixed colors: a family keeps its --cat token whatever its rank.
 * Unknown families take the first token no fixed family in the set claims.
 */
const FAMILY_COLOR: Record<string, string> = {
	'openai:oai-searchbot': 'var(--cat-3)',
	'perplexity:perplexitybot': 'var(--cat-4)',
	'anthropic:claude-searchbot': 'var(--cat-5)',
	'apple:applebot': 'var(--cat-2)',
	'duckduckgo:duckassistbot': 'var(--cat-1)'
};
const PALETTE = ['var(--cat-1)', 'var(--cat-2)', 'var(--cat-3)', 'var(--cat-4)', 'var(--cat-5)'];

export function familyColors(ids: string[]): Record<string, string> {
	const out: Record<string, string> = {};
	const used = new Set<string>();
	for (const id of ids) {
		const fixed = FAMILY_COLOR[id];
		if (fixed && !used.has(fixed)) {
			out[id] = fixed;
			used.add(fixed);
		}
	}
	for (const id of ids) {
		if (out[id]) continue;
		const free = PALETTE.find((c) => !used.has(c)) ?? PALETTE[0];
		out[id] = free;
		used.add(free);
	}
	return out;
}

/** The ≤5 busiest AI search families — the chart's series. */
export function topSearchFamilies(view: VisibilityView, n = 5): VisibilityFamily[] {
	return view.families
		.filter((f) => f.purpose === 'ai_search')
		.slice()
		.sort((a, b) => b.requests - a.requests || a.id.localeCompare(b.id))
		.slice(0, n);
}

/** "3h", "<1h", "2d", or an em dash when no AI search crawler fetched it. */
export function freshnessLabel(hours: number | null | undefined): string {
	if (hours === null || hours === undefined) return '—';
	if (hours < 1) return t('vis.lessThanHour');
	if (hours < 48) return t('vis.hours', { n: Math.round(hours) });
	return t('vis.days', { n: Math.round(hours / 24) });
}

/** 1234 → "1.2k", 950 → "950" (the callout's "~1.2k fetches/day"). */
function approx(n: number): string {
	return fmtNum(n);
}

/** Which AI product a crawler's reads end up in. */
const FEEDS: Record<string, string> = {
	OpenAI: 'ChatGPT',
	Perplexity: 'Perplexity',
	Anthropic: 'Claude',
	Apple: 'Siri and Apple Intelligence',
	DuckDuckGo: 'DuckDuckGo DuckAssist',
	Amazon: 'Alexa',
	'You.com': 'You.com',
	Meta: 'Meta AI',
	'Mistral AI': 'Le Chat',
	Google: 'Google',
	Microsoft: 'Copilot'
};

const VERB = labelMap<Action>({
	block: 'vis.verb.block',
	limit: 'vis.verb.limit',
	tarpit: 'vis.verb.tarpit',
	cache: 'vis.verb.cache',
	allow: 'vis.verb.allow'
});

/** The callout's plain sentence for one withheld AI crawler. */
export function blockedSentence(b: BlockedButValuable): string {
	const name = b.name ?? b.id;
	const product = (b.operator && FEEDS[b.operator]) || b.operator || 'AI';
	const verb = VERB[b.action] ?? b.action;
	const feeds =
		b.purpose === 'ai_agent' ? t('vis.feedsAgent', { product }) : t('vis.feeds', { product });
	const volume =
		b.requestsPerDay > 0 ? t('vis.volume', { n: approx(b.requestsPerDay) }) : t('vis.noVolume');
	return t('vis.sentence', { verb, name, feeds, volume });
}

/** Where the action comes from, in a few words. */
export function sourceShort(source: string): string {
	if (source === 'family_override') return t('vis.srcOverride');
	if (source.startsWith('route:'))
		return t('vis.srcRule', { route: source.slice('route:'.length) });
	return t('vis.srcDefault');
}

/* ------------------------------------------------------------------ */
/* Deterministic mock                                                  */
/* ------------------------------------------------------------------ */

/** mulberry32 — tiny deterministic PRNG (local copy of the house pattern). */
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

const RANGE_BUCKETS: Record<TimeRange, { count: number; stepMs: number }> = {
	'1h': { count: 12, stepMs: 5 * 60_000 },
	'24h': { count: 24, stepMs: 3600_000 },
	'7d': { count: 28, stepMs: 6 * 3600_000 },
	'30d': { count: 30, stepMs: 86_400_000 }
};

export function visibilityRangeDays(range: TimeRange): number {
	const { count, stepMs } = RANGE_BUCKETS[range];
	return (count * stepMs) / 86_400_000;
}

const MOCK_FAMILIES: Array<{
	id: string;
	operator: string;
	name: string;
	purpose: VisibilityPurpose;
	perDay: number;
	verifiedPct: number;
	minAgo: number;
}> = [
	{
		id: 'google:googlebot',
		operator: 'Google',
		name: 'Googlebot',
		purpose: 'search_engine',
		perDay: 96_000,
		verifiedPct: 99.6,
		minAgo: 1
	},
	{
		id: 'microsoft:bingbot',
		operator: 'Microsoft',
		name: 'bingbot',
		purpose: 'search_engine',
		perDay: 31_000,
		verifiedPct: 99,
		minAgo: 2
	},
	{
		id: 'openai:oai-searchbot',
		operator: 'OpenAI',
		name: 'OAI-SearchBot',
		purpose: 'ai_search',
		perDay: 7_400,
		verifiedPct: 97,
		minAgo: 4
	},
	{
		id: 'perplexity:perplexitybot',
		operator: 'Perplexity',
		name: 'PerplexityBot',
		purpose: 'ai_search',
		perDay: 6_900,
		verifiedPct: 95,
		minAgo: 5
	},
	{
		id: 'anthropic:claude-searchbot',
		operator: 'Anthropic',
		name: 'Claude-SearchBot',
		purpose: 'ai_search',
		perDay: 3_100,
		verifiedPct: 96,
		minAgo: 9
	},
	{
		id: 'apple:applebot',
		operator: 'Apple',
		name: 'Applebot',
		purpose: 'ai_search',
		perDay: 2_600,
		verifiedPct: 98,
		minAgo: 14
	},
	{
		id: 'openai:chatgpt-user',
		operator: 'OpenAI',
		name: 'ChatGPT-User',
		purpose: 'ai_agent',
		perDay: 2_200,
		verifiedPct: 93,
		minAgo: 3
	},
	{
		id: 'duckduckgo:duckassistbot',
		operator: 'DuckDuckGo',
		name: 'DuckAssistBot',
		purpose: 'ai_search',
		perDay: 900,
		verifiedPct: 97,
		minAgo: 38
	},
	{
		id: 'anthropic:claude-user',
		operator: 'Anthropic',
		name: 'Claude-User',
		purpose: 'ai_agent',
		perDay: 640,
		verifiedPct: 94,
		minAgo: 22
	},
	{
		id: 'perplexity:perplexity-user',
		operator: 'Perplexity',
		name: 'Perplexity-User',
		purpose: 'ai_agent',
		perDay: 410,
		verifiedPct: 90,
		minAgo: 51
	}
];

/** Demo policy (mirrors the seeded one): AI search rate-limited by default. */
const MOCK_ACTION: Record<VisibilityPurpose, Action> = {
	ai_search: 'limit',
	ai_agent: 'allow',
	search_engine: 'allow'
};

/** (route, share of a crawler's reads, extra hours of AI-search staleness) */
const MOCK_ROUTES: Array<[string, number, number]> = [
	['/docs/*', 0.3, 0],
	['/blog/*', 0.22, 1.5],
	['/pricing', 0.12, 0.5],
	['/', 0.1, 0.2],
	['/changelog/*', 0.08, 6],
	['/customers/*', 0.07, 18],
	['/api/public/*', 0.06, 30],
	['/sitemap.xml', 0.05, 2]
];

/** Mock visits/day not referred by an AI assistant (the share denominator). */
const MOCK_OTHER_VISITS_PER_DAY = 18_000;

const MOCK_REFERRALS: Array<[string, string, number]> = [
	['chatgpt.com', 'ChatGPT', 410],
	['perplexity.ai', 'Perplexity', 230],
	['gemini.google.com', 'Gemini', 120],
	['claude.ai', 'Claude', 95],
	['copilot.microsoft.com', 'Copilot', 40]
];

function spread(rand: () => number, total: number, points: number): number[] {
	const w = Array.from({ length: points }, () => 0.75 + rand() * 0.5);
	const sum = w.reduce((s, x) => s + x, 0);
	return w.map((x) => Math.round((x / sum) * total));
}

const round1 = (n: number) => Math.round(n * 10) / 10;

/** Deterministic demo view, scaled to the range (shape of the live endpoint). */
export function getVisibilityView(range: TimeRange): VisibilityView {
	const { count, stepMs } = RANGE_BUCKETS[range];
	const days = visibilityRangeDays(range);
	const rand = rng(4207);
	const end = (Math.floor(VISIBILITY_ANCHOR / stepMs) + 1) * stepMs;
	const buckets = Array.from({ length: count }, (_, i) =>
		new Date(end - (count - i) * stepMs).toISOString()
	);

	const routeMap = new Map<string, VisibilityRoute>();
	const families: VisibilityFamily[] = MOCK_FAMILIES.map((def) => {
		const requests = Math.max(1, Math.round(def.perDay * days));
		const trend = spread(rand, requests, count);
		const ai = isAi(def.purpose);
		for (const [route, share, staleH] of MOCK_ROUTES) {
			if (!ai) continue;
			const c = Math.round(requests * share * (0.7 + rand() * 0.6));
			if (c === 0) continue;
			const hours = round1(
				(def.purpose === 'ai_search' ? staleH : staleH / 3) + (def.minAgo + rand() * 30) / 60
			);
			const entry = routeMap.get(route) ?? {
				route,
				requests: 0,
				crawlers: [],
				freshestHours: null
			};
			entry.requests += c;
			entry.crawlers.push({ id: def.id, name: def.name, requests: c, hoursSince: hours });
			if (def.purpose === 'ai_search') {
				entry.freshestHours =
					entry.freshestHours === null ? hours : Math.min(entry.freshestHours, hours);
			}
			routeMap.set(route, entry);
		}
		return {
			id: def.id,
			operator: def.operator,
			name: def.name,
			purpose: def.purpose,
			requests,
			routes: ai ? MOCK_ROUTES.length : 40,
			verifiedPct: def.verifiedPct,
			lastSeen: new Date(VISIBILITY_ANCHOR - def.minAgo * 60_000).toISOString(),
			trend,
			action: MOCK_ACTION[def.purpose],
			source: 'default'
		};
	}).sort(
		(a, b) =>
			Number(!isAi(a.purpose)) - Number(!isAi(b.purpose)) ||
			b.requests - a.requests ||
			a.id.localeCompare(b.id)
	);

	const routes = [...routeMap.values()]
		.map((r) => ({ ...r, crawlers: r.crawlers.sort((a, b) => b.requests - a.requests) }))
		.sort((a, b) => b.requests - a.requests);

	const blockedButValuable: BlockedButValuable[] = families
		.filter((f) => isAi(f.purpose) && ['block', 'limit', 'tarpit'].includes(f.action))
		.map((f) => ({
			id: f.id,
			name: f.name,
			operator: f.operator,
			purpose: f.purpose,
			action: f.action,
			source: f.source,
			requestsPerDay: Math.round(f.requests / days)
		}))
		.sort((a, b) => b.requestsPerDay - a.requestsPerDay);

	const refTrends = MOCK_REFERRALS.map(([, , perDay]) =>
		spread(rand, Math.max(1, Math.round(perDay * days)), count)
	);
	const other = spread(rand, Math.round(MOCK_OTHER_VISITS_PER_DAY * days), count);
	const bucketTotals = other.map((v, i) => v + refTrends.reduce((s, t) => s + t[i], 0));
	const allVisits = bucketTotals.reduce((s, v) => s + v, 0);
	const pct = (part: number, whole: number) =>
		whole === 0 ? 0 : Math.round((part * 10_000) / whole) / 100;
	const referrals: Referral[] = MOCK_REFERRALS.map(([host, assistant], k) => {
		const trend = refTrends[k];
		const visits = trend.reduce((s, v) => s + v, 0);
		return {
			host,
			assistant,
			visits,
			share: pct(visits, allVisits),
			trend,
			shareTrend: trend.map((v, i) => pct(v, bucketTotals[i])),
			demo: true
		};
	});

	const view: VisibilityView = {
		range,
		buckets,
		families,
		routes,
		blockedButValuable,
		referrals,
		demo: true
	};
	return { ...view, totals: visibilityTotals(view) };
}

/* ------------------------------------------------------------------ */
/* API fetcher (control plane with mock fallback)                       */
/* ------------------------------------------------------------------ */

const TIMEOUT_MS = 2500;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

async function get<T>(path: string, fallback: () => T): Promise<T> {
	const base = baseUrl();
	if (!base) return fallback();
	try {
		const res = await fetch(`${base}/api/v1${withSite(path)}`, {
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: { accept: 'application/json' }
		});
		if (!res.ok) throw new Error(`control plane responded ${res.status}`);
		return (await res.json()) as T;
	} catch {
		return fallback();
	}
}

export const visibilityApi = {
	view: (range: TimeRange): Promise<VisibilityView> =>
		get(`/visibility?range=${range}`, () => getVisibilityView(range))
};
