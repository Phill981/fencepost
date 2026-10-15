/**
 * Bot-free analytics: the human-traffic export and the "analytics check" view.
 *
 * GET /api/v1/export/human-traffic?range=&granularity=hour|day&format=json|csv
 * returns, per route and per period, sample-weighted human vs automated
 * requests. The page shows per-route totals ("how much of a naive count is
 * bots") and links the CSV for comparing against GA4 / Plausible pageviews.
 *
 * Self-contained like ./blocked.ts: own PRNG, fixed anchor and fetch helper,
 * so the mock is deterministic and never races the main api/mock modules.
 */
import { env } from '$env/dynamic/public';
import type { TimeRange } from '../types';
import { withSite } from './site';

export const EXPORT_ANCHOR = Date.parse('2026-10-14T12:00:00Z');

export type Granularity = 'hour' | 'day';
export type ExportFormat = 'json' | 'csv';

/** The CSV header the control plane emits (stable: new columns only append). */
export const CSV_COLUMNS = [
	'period_start',
	'route',
	'total_requests',
	'human_requests',
	'automated_requests',
	'automated_share',
	'verified_bot_requests',
	'unverified_automation_requests',
	'unknown_requests',
	'automated_blocked_requests',
	'top_automated_families'
] as const;

export interface FamilyCount {
	family: string;
	requests: number;
}

export interface TrafficCounts {
	requests: number;
	human: number;
	automated: number;
	/** automated / requests, 0..1 (4 decimals). */
	automatedShare: number;
	verifiedBots: number;
	unverifiedAutomation: number;
	/** No family, but a high automation score. */
	unknown: number;
	/** Automated requests Fencepost blocked (they never got the page). */
	automatedBlocked: number;
	/** requests / human: how much a bot-blind counter overstates people (null: no humans). */
	inflationFactor: number | null;
	topAutomatedFamilies: FamilyCount[];
}

export interface RouteTraffic extends TrafficCounts {
	route: string;
}

export interface PeriodRow extends RouteTraffic {
	periodStart: string;
}

export interface HumanTrafficExport {
	range: TimeRange;
	granularity: Granularity;
	methods: 'get' | 'all';
	from: string;
	to: string;
	weighting: 'sample_rate';
	site?: string;
	generatedAt?: string;
	rows: PeriodRow[];
	routes: RouteTraffic[];
	totals: TrafficCounts;
	demo?: boolean;
}

/* ------------------------------------------------------------------ */
/* Logic shared by the page and the mock (unit-tested)                 */
/* ------------------------------------------------------------------ */

/** Day buckets need a range of at least a day; 1h is exported hourly. */
export function defaultGranularity(range: TimeRange): Granularity {
	return range === '1h' ? 'hour' : 'day';
}

/** Path (under /api/v1, with ?site=) of the export in a given format. */
export function exportPath(
	range: TimeRange,
	format: ExportFormat,
	granularity: Granularity = defaultGranularity(range)
): string {
	return withSite(
		`/export/human-traffic?range=${range}&granularity=${granularity}&format=${format}`
	);
}

/** Absolute CSV download URL, or null when no control plane is configured. */
export function csvUrl(range: TimeRange, granularity?: Granularity): string | null {
	const base = baseUrl();
	return base ? `${base}/api/v1${exportPath(range, 'csv', granularity)}` : null;
}

/** "41%" style share; "—" when there was no traffic. */
export function sharePct(c: Pick<TrafficCounts, 'requests' | 'automatedShare'>): string {
	if (!c.requests) return '—';
	return `${Math.round(c.automatedShare * 100)}%`;
}

/**
 * How much a bot-blind request count overstates human visits, as text:
 * "+150%" (2.5x). "all automated" when no request was human.
 */
export function overstatement(c: Pick<TrafficCounts, 'human' | 'automated'>): string {
	if (c.human === 0) return c.automated > 0 ? 'all automated' : '—';
	return `+${Math.round((c.automated / c.human) * 100)}%`;
}

/** Routes worst first (highest automated share), ties by volume. */
export function rankRoutes(routes: RouteTraffic[]): RouteTraffic[] {
	return [...routes].sort(
		(a, b) =>
			b.automatedShare - a.automatedShare || b.requests - a.requests || (a.route < b.route ? -1 : 1)
	);
}

/** Plain-language headline for the page. */
export function headline(t: TrafficCounts): string {
	if (!t.requests) return 'No requests in this range yet.';
	const pct = Math.round(t.automatedShare * 100);
	if (t.human === 0) return 'Every request in this range was automated.';
	return (
		`${pct}% of requests were automated. A count that cannot tell bots apart ` +
		`(server logs, request counters) overstates human visits by ${overstatement(t)}.`
	);
}

/* ------------------------------------------------------------------ */
/* Deterministic mock                                                  */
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

type Kind = 'verified' | 'unverified' | 'unknown';

/** route, humans/hour, automated families: [label, kind, per hour, blocked share] */
const MOCK_ROUTES: Array<[string, number, Array<[string, Kind, number, number]>]> = [
	[
		'/',
		420,
		[
			['Googlebot', 'verified', 30, 0],
			['unidentified', 'unknown', 24, 0]
		]
	],
	[
		'/blog/*',
		260,
		[
			['GPTBot', 'verified', 90, 1],
			['raw:scrapy', 'unverified', 70, 0.6],
			['headless:chrome', 'unverified', 45, 0],
			['Googlebot', 'verified', 25, 0]
		]
	],
	[
		'/docs/*',
		140,
		[
			['ClaudeBot', 'verified', 60, 1],
			['Googlebot', 'verified', 20, 0],
			['unidentified', 'unknown', 15, 0]
		]
	],
	[
		'/pricing',
		80,
		[
			['headless:chrome', 'unverified', 35, 0],
			['raw:python-requests', 'unverified', 12, 1]
		]
	]
];

const RANGE_HOURS: Record<TimeRange, number> = { '1h': 1, '24h': 24, '7d': 168, '30d': 720 };

function emptyCounts(): TrafficCounts {
	return {
		requests: 0,
		human: 0,
		automated: 0,
		automatedShare: 0,
		verifiedBots: 0,
		unverifiedAutomation: 0,
		unknown: 0,
		automatedBlocked: 0,
		inflationFactor: null,
		topAutomatedFamilies: []
	};
}

function finish(c: TrafficCounts, fams: Map<string, number>): TrafficCounts {
	c.automated = c.requests - c.human;
	c.automatedShare = c.requests ? Math.round((c.automated / c.requests) * 10_000) / 10_000 : 0;
	c.inflationFactor = c.human ? Math.round((c.requests / c.human) * 100) / 100 : null;
	c.topAutomatedFamilies = [...fams]
		.sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))
		.slice(0, 3)
		.map(([family, requests]) => ({ family, requests }));
	return c;
}

/** Deterministic export (per-route totals, one row per route per period). */
export function mockHumanTraffic(
	range: TimeRange,
	granularity: Granularity = defaultGranularity(range)
): HumanTrafficExport {
	const step = granularity === 'hour' ? 1 : 24;
	const periods = Math.max(1, Math.floor(RANGE_HOURS[range] / step));
	const stepMs = step * 3_600_000;
	const end = Math.floor(EXPORT_ANCHOR / stepMs + 1) * stepMs;
	const start = end - periods * stepMs;
	const rand = rng(7207);
	const rows: PeriodRow[] = [];
	const perRoute = new Map<string, { c: TrafficCounts; fams: Map<string, number> }>();
	const all = { c: emptyCounts(), fams: new Map<string, number>() };

	for (let p = 0; p < periods; p++) {
		const periodStart = new Date(start + p * stepMs).toISOString().replace('.000Z', 'Z');
		for (const [route, humanPerHour, bots] of MOCK_ROUTES) {
			const c = emptyCounts();
			const fams = new Map<string, number>();
			c.human = Math.round(humanPerHour * step * (0.85 + 0.3 * rand()));
			c.requests = c.human;
			for (const [label, kind, perHour, blockedShare] of bots) {
				const n = Math.round(perHour * step * (0.7 + 0.6 * rand()));
				c.requests += n;
				if (kind === 'verified') c.verifiedBots += n;
				else if (kind === 'unverified') c.unverifiedAutomation += n;
				else c.unknown += n;
				c.automatedBlocked += Math.round(n * blockedShare);
				fams.set(label, (fams.get(label) ?? 0) + n);
			}
			rows.push({ periodStart, route, ...finish(c, fams) });
			const agg = perRoute.get(route) ?? { c: emptyCounts(), fams: new Map() };
			for (const target of [agg, all]) {
				for (const k of [
					'requests',
					'human',
					'verifiedBots',
					'unverifiedAutomation',
					'unknown',
					'automatedBlocked'
				] as const) {
					target.c[k] += c[k];
				}
				for (const [f, n] of fams) target.fams.set(f, (target.fams.get(f) ?? 0) + n);
			}
			perRoute.set(route, agg);
		}
	}
	const routes = [...perRoute]
		.map(([route, { c, fams }]) => ({ route, ...finish(c, fams) }))
		.sort((a, b) => b.requests - a.requests);
	return {
		range,
		granularity,
		methods: 'get',
		from: new Date(start).toISOString().replace('.000Z', 'Z'),
		to: new Date(end).toISOString().replace('.000Z', 'Z'),
		weighting: 'sample_rate',
		rows,
		routes,
		totals: finish(all.c, all.fams),
		demo: true
	};
}

/* ------------------------------------------------------------------ */
/* Fetcher (control plane with mock fallback)                           */
/* ------------------------------------------------------------------ */

const TIMEOUT_MS = 4000;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

export async function fetchHumanTraffic(
	range: TimeRange,
	granularity: Granularity = defaultGranularity(range)
): Promise<HumanTrafficExport> {
	const base = baseUrl();
	if (!base) return mockHumanTraffic(range, granularity);
	try {
		const res = await fetch(`${base}/api/v1${exportPath(range, 'json', granularity)}`, {
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: { accept: 'application/json' }
		});
		if (!res.ok) throw new Error(`control plane responded ${res.status}`);
		const body = (await res.json()) as HumanTrafficExport;
		if (!Array.isArray(body.routes) || !body.totals) throw new Error('unexpected shape');
		return body;
	} catch {
		return mockHumanTraffic(range, granularity);
	}
}
