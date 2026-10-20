/**
 * Deterministic mock data for the Fencepost dashboard.
 *
 * Everything here is derived from a fixed seed and a fixed anchor time, so
 * `pnpm dev` demos the full product standalone with stable, plausible data,
 * and tests can assert exact values.
 */
import { t } from '$lib/i18n/translate';
import { CATALOG, COMMISSION_PCT, OVERAGE_CENTS_PER_1M, catalogPlan } from '$lib/plans';
import type {
	AlertDestination,
	AlertEvent,
	AlertRule,
	ApiToken,
	BillingInfo,
	Family,
	FamilyGroup,
	Member,
	ObservedRoute,
	OrgSettings,
	OverviewStats,
	PolicyDoc,
	SdkStatus,
	Signal,
	Site,
	TimeRange,
	ClassificationSeries,
	HttpMix,
	RouteBreakdown,
	ScoreBucket,
	SdkHealth,
	StatSnapshot,
	TrafficEntry,
	UsagePoint,
	Verdict
} from '../types';
import { GROUP_VERDICT, VERDICTS } from '../types';

/** Fixed anchor so every series is deterministic. */
export const ANCHOR = Date.parse('2026-10-14T12:00:00Z');

/** mulberry32 — tiny deterministic PRNG. */
export function rng(seed: number): () => number {
	let a = seed >>> 0;
	return () => {
		a |= 0;
		a = (a + 0x6d2b79f5) | 0;
		let t = Math.imul(a ^ (a >>> 15), 1 | a);
		t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
		return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
	};
}

export function bucketsFor(range: TimeRange): { count: number; stepMs: number } {
	switch (range) {
		case '1h':
			return { count: 12, stepMs: 5 * 60_000 };
		case '24h':
			return { count: 24, stepMs: 60 * 60_000 };
		case '7d':
			return { count: 28, stepMs: 6 * 60 * 60_000 };
		case '30d':
			return { count: 30, stepMs: 24 * 60 * 60_000 };
	}
}

/* ------------------------------------------------------------------ */
/* Sites                                                               */
/* ------------------------------------------------------------------ */

export function getSites(): Site[] {
	return [
		{ id: 'site_8f3k2m', name: 'acme-docs', domain: 'docs.acme.dev' },
		{ id: 'site_2p9x7q', name: 'acme-www', domain: 'www.acme.dev' }
	];
}

/* ------------------------------------------------------------------ */
/* Families                                                            */
/* ------------------------------------------------------------------ */

const FAMILY_DEFS: Array<
	Omit<Family, 'requests' | 'trend' | 'firstSeen'> & { base: number; seenDaysAgo: number }
> = [
	{
		id: 'fam_googlebot',
		name: 'Googlebot',
		operator: 'Google',
		purpose: 'search',
		group: 'search_engine',
		verified: true,
		verifiedPct: 99.6,
		docsUrl: 'https://developers.google.com/search/docs/crawling-indexing/googlebot',
		action: 'allow',
		base: 96000,
		seenDaysAgo: 420
	},
	{
		id: 'fam_gptbot',
		name: 'GPTBot',
		operator: 'OpenAI',
		purpose: 'training',
		group: 'ai_training',
		verified: true,
		verifiedPct: 98.2,
		docsUrl: 'https://platform.openai.com/docs/bots',
		action: 'block',
		base: 41200,
		seenDaysAgo: 210
	},
	{
		id: 'fam_claudebot',
		name: 'ClaudeBot',
		operator: 'Anthropic',
		purpose: 'training',
		group: 'ai_training',
		verified: true,
		verifiedPct: 97.8,
		docsUrl: 'https://support.anthropic.com/en/articles/8896518',
		action: 'block',
		base: 28400,
		seenDaysAgo: 180
	},
	{
		id: 'fam_perplexitybot',
		name: 'PerplexityBot',
		operator: 'Perplexity',
		purpose: 'search',
		group: 'ai_search',
		verified: true,
		verifiedPct: 96.1,
		docsUrl: 'https://docs.perplexity.ai/guides/bots',
		action: 'limit',
		base: 17800,
		seenDaysAgo: 120
	},
	{
		id: 'fam_bytespider',
		name: 'Bytespider',
		operator: 'ByteDance',
		purpose: 'training',
		group: 'unverified_automation',
		verified: false,
		verifiedPct: 7.4,
		docsUrl: 'https://www.bytedance.com',
		action: 'tarpit',
		base: 22600,
		seenDaysAgo: 96
	},
	{
		id: 'fam_amazonbot',
		name: 'Amazonbot',
		operator: 'Amazon',
		purpose: 'search',
		group: 'search_engine',
		verified: true,
		verifiedPct: 95.3,
		docsUrl: 'https://developer.amazon.com/amazonbot',
		action: 'allow',
		base: 9400,
		seenDaysAgo: 300
	},
	{
		id: 'fam_chatgpt_user',
		name: 'ChatGPT-User',
		operator: 'OpenAI',
		purpose: 'agent',
		group: 'ai_agent',
		verified: true,
		verifiedPct: 97.2,
		docsUrl: 'https://platform.openai.com/docs/bots',
		action: 'allow',
		base: 6100,
		seenDaysAgo: 40
	},
	{
		id: 'fam_claude_user',
		name: 'Claude-User',
		operator: 'Anthropic',
		purpose: 'agent',
		group: 'ai_agent',
		verified: true,
		verifiedPct: 96.8,
		docsUrl: 'https://support.anthropic.com/en/articles/8896518',
		action: 'allow',
		base: 4300,
		seenDaysAgo: 33
	},
	{
		id: 'fam_ccbot',
		name: 'CCBot',
		operator: 'Common Crawl',
		purpose: 'training',
		group: 'ai_training',
		verified: false,
		verifiedPct: 38.5,
		docsUrl: 'https://commoncrawl.org/ccbot',
		action: 'limit',
		base: 7600,
		seenDaysAgo: 365
	},
	{
		id: 'fam_scrapy',
		name: 'scrapy/unlabelled',
		operator: 'Unknown',
		purpose: 'training',
		group: 'unverified_automation',
		verified: false,
		verifiedPct: 1.2,
		docsUrl: 'https://scrapy.org',
		action: 'tarpit',
		base: 12900,
		seenDaysAgo: 3
	}
];

function trendFor(seed: number, base: number, points = 12): number[] {
	const rand = rng(seed);
	const out: number[] = [];
	let level = base / points;
	for (let i = 0; i < points; i++) {
		level = Math.max(1, level * (0.86 + rand() * 0.3));
		out.push(Math.round(level));
	}
	return out;
}

export function getFamilies(): Family[] {
	return FAMILY_DEFS.map((def, i) => {
		const { base, seenDaysAgo, ...rest } = def;
		return {
			...rest,
			requests: base,
			trend: trendFor(100 + i, base),
			firstSeen: new Date(ANCHOR - seenDaysAgo * 86_400_000).toISOString()
		};
	});
}

/** Families first seen in the last 45 days, newest first. */
export function getRecentFamilies(): Family[] {
	return getFamilies()
		.filter((f) => ANCHOR - Date.parse(f.firstSeen) <= 45 * 86_400_000)
		.sort((a, b) => Date.parse(b.firstSeen) - Date.parse(a.firstSeen));
}

/* ------------------------------------------------------------------ */
/* Verdict time series + stats                                         */
/* ------------------------------------------------------------------ */

const VERDICT_SHARE: Record<Verdict, number> = {
	human: 0.62,
	verified_search: 0.14,
	verified_ai_crawler: 0.11,
	unverified_automation: 0.09,
	unknown: 0.04
};

/**
 * One period of the per-verdict bucketed series. `periodsBack = 0` is the
 * current window ending at ANCHOR; `1` is the window immediately before it.
 */
function seriesFor(range: TimeRange, periodsBack: number): UsagePoint[] {
	const { count, stepMs } = bucketsFor(range);
	const rand = rng(7 + count + periodsBack * 101);
	const end = ANCHOR - periodsBack * count * stepMs;
	// the previous period runs a little lighter, so deltas trend positive
	const perBucketBase =
		(range === '1h' ? 900 : range === '24h' ? 4200 : 16000) * (periodsBack === 0 ? 1 : 0.93);
	const out: UsagePoint[] = [];
	for (let i = 0; i < count; i++) {
		// a gentle diurnal swell plus noise
		const swell = 1 + 0.35 * Math.sin((i / count) * Math.PI * 2);
		const total = perBucketBase * swell * (0.85 + rand() * 0.3);
		const counts = {} as Record<Verdict, number>;
		for (const v of VERDICTS) {
			counts[v] = Math.round(total * VERDICT_SHARE[v] * (0.8 + rand() * 0.4));
		}
		out.push({ ts: new Date(end - (count - 1 - i) * stepMs).toISOString(), counts });
	}
	return out;
}

export function getVerdictSeries(range: TimeRange): UsagePoint[] {
	return seriesFor(range, 0);
}

/** Current + previous period, so charts and deltas agree on one dataset. */
export function getClassificationSeries(range: TimeRange): ClassificationSeries {
	return { current: seriesFor(range, 0), previous: seriesFor(range, 1) };
}

function snapshotOf(series: UsagePoint[]): StatSnapshot {
	let requests = 0;
	let automated = 0;
	for (const p of series) {
		for (const v of VERDICTS) requests += p.counts[v];
		automated +=
			p.counts.verified_search +
			p.counts.verified_ai_crawler +
			p.counts.unverified_automation +
			p.counts.unknown;
	}
	let verified = 0;
	for (const p of series) verified += p.counts.verified_search + p.counts.verified_ai_crawler;
	const blocked = Math.round(automated * 0.31);
	return {
		requests,
		automatedPct: requests === 0 ? 0 : Math.round((automated / requests) * 1000) / 10,
		blocked,
		verifiedPct: automated === 0 ? 0 : Math.round((verified / automated) * 1000) / 10
	};
}

function pctChange(cur: number, prev: number): number {
	if (prev === 0) return 0;
	return Math.round(((cur - prev) / prev) * 1000) / 10;
}

export function getOverviewStats(range: TimeRange): OverviewStats {
	const { current, previous } = getClassificationSeries(range);
	const cur = snapshotOf(current);
	const prev = snapshotOf(previous);
	return {
		...cur,
		previous: prev,
		deltas: {
			requests: pctChange(cur.requests, prev.requests),
			automatedPct: pctChange(cur.automatedPct, prev.automatedPct),
			blocked: pctChange(cur.blocked, prev.blocked),
			verifiedPct: pctChange(cur.verifiedPct, prev.verifiedPct)
		}
	};
}

/** How many days (possibly fractional) a time range spans. */
export function rangeDays(range: TimeRange): number {
	const { count, stepMs } = bucketsFor(range);
	return (count * stepMs) / 86_400_000;
}

/**
 * Method / status-class / decision-mode mix of the sampled events. Each group
 * sums exactly to the period's request total, so the bars and the stat tiles
 * always agree.
 */
export function getHttpMix(range: TimeRange): HttpMix {
	const total = snapshotOf(seriesFor(range, 0)).requests;
	const split = <K extends string>(shares: Array<[K, number]>): Array<[K, number]> => {
		let assigned = 0;
		const out = shares.map(([key, share], i) => {
			if (i === shares.length - 1) return [key, total - assigned] as [K, number];
			const n = Math.round(total * share);
			assigned += n;
			return [key, n] as [K, number];
		});
		// remainder lands on the largest (last) bucket by construction
		return out;
	};
	const methods = split([
		['PUT', 0.004],
		['DELETE', 0.002],
		['HEAD', 0.031],
		['POST', 0.088],
		['GET', 0.875]
	] as Array<[string, number]>)
		.map(([method, requests]) => ({ method, requests }))
		.sort((a, b) => b.requests - a.requests);
	const statuses = split([
		['5xx', 0.008],
		['3xx', 0.064],
		['4xx', 0.147],
		['2xx', 0.781]
	] as Array<[HttpMix['statuses'][number]['klass'], number]>)
		.map(([klass, requests]) => ({ klass, requests }))
		.sort((a, b) => a.klass.localeCompare(b.klass));
	const monitor = Math.round(total * 0.63);
	return { methods, statuses, modes: { monitor, enforce: total - monitor } };
}

/** Per-route share of each verdict — routes differ in who crawls them. */
const ROUTE_MIX: Record<string, Partial<Record<Verdict, number>>> = {
	'/blog/*': { human: 0.48, verified_ai_crawler: 0.22, unverified_automation: 0.14 },
	'/docs/*': { human: 0.42, verified_ai_crawler: 0.28, unverified_automation: 0.12 },
	'/api/public/*': { human: 0.1, unverified_automation: 0.52, unknown: 0.18 },
	'/sitemap.xml': { human: 0.02, verified_search: 0.66, verified_ai_crawler: 0.22 }
};

/** Traffic per observed route with its classification mix. */
export function getRouteBreakdowns(range: TimeRange): RouteBreakdown[] {
	const days = rangeDays(range);
	const rand = rng(313);
	return getObservedRoutes()
		.slice(0, 7)
		.map((r) => {
			const requests = Math.round(r.requestsPerDay * days * (0.9 + rand() * 0.2));
			const mix = { ...VERDICT_SHARE, ...ROUTE_MIX[r.pattern] };
			const weight = VERDICTS.reduce((s, v) => s + (mix[v] ?? 0), 0);
			const counts = {} as Record<Verdict, number>;
			let assigned = 0;
			for (const v of VERDICTS) {
				counts[v] = Math.round((requests * (mix[v] ?? 0)) / weight);
				assigned += counts[v];
			}
			counts.human += requests - assigned; // rounding remainder, so Σcounts === requests
			return { pattern: r.pattern, requests, counts };
		})
		.sort((a, b) => b.requests - a.requests);
}

/**
 * Automation-score distribution over 20 five-point bins (score 0..100).
 * Bimodal: verified traffic clusters low, scrapers cluster high.
 */
export function getScoreDistribution(range: TimeRange): ScoreBucket[] {
	const days = rangeDays(range);
	const rand = rng(577);
	const total = 9000 * days;
	const out: ScoreBucket[] = [];
	for (let i = 0; i < 20; i++) {
		const mid = i * 5 + 2.5;
		const humanHump = Math.exp(-((mid - 8) ** 2) / (2 * 9 ** 2));
		const botHump = 0.38 * Math.exp(-((mid - 88) ** 2) / (2 * 8 ** 2));
		const floor = 0.015;
		out.push({
			from: i * 5,
			to: i * 5 + 5,
			count: Math.round(total * 0.06 * (humanHump + botHump + floor) * (0.85 + rand() * 0.3))
		});
	}
	return out;
}

/** SDK decision-path health: latency, fast-path ratio, sampling volume. */
export function getSdkHealth(): SdkHealth {
	const rand = rng(1234);
	const latency: SdkHealth['latency'] = [];
	for (let i = 0; i < 24; i++) {
		const p50 = Math.round((0.34 + rand() * 0.14) * 100) / 100;
		latency.push({
			ts: new Date(ANCHOR - (23 - i) * 3600_000).toISOString(),
			p50,
			p99: Math.round((p50 * 4.2 + rand() * 0.9) * 100) / 100
		});
	}
	const last = latency[latency.length - 1];
	return {
		decisionP50Ms: last.p50,
		decisionP99Ms: last.p99,
		fastPathRatio: 0.968,
		eventsSampled: 184_320,
		latency
	};
}

/* ------------------------------------------------------------------ */
/* Traffic                                                             */
/* ------------------------------------------------------------------ */

const ROUTES = ['/blog/*', '/docs/*', '/api/public/*', '/pricing', '/'];
const ASNS: Record<string, string> = {
	Googlebot: 'AS15169 Google',
	GPTBot: 'AS14618 Amazon (OpenAI)',
	ClaudeBot: 'AS16509 Amazon (Anthropic)',
	PerplexityBot: 'AS396982 Google Cloud',
	Bytespider: 'AS4134 ChinaNet',
	Amazonbot: 'AS16509 Amazon',
	'ChatGPT-User': 'AS14618 Amazon (OpenAI)',
	'Claude-User': 'AS16509 Amazon (Anthropic)',
	CCBot: 'AS14618 Amazon',
	'scrapy/unlabelled': 'AS9009 M247'
};
const COUNTRIES = ['US', 'US', 'US', 'DE', 'SG', 'CN', 'NL', 'IE'];

function signalsFor(
	family: string,
	verified: boolean,
	score: number,
	rand: () => number
): Signal[] {
	return [
		{ name: 'user_agent', value: `${family}/2.1`, weight: 0.4 },
		{
			name: 'ua_verified',
			value: verified ? 'rdns + ip-range match' : 'FAILED: ip outside published range',
			weight: verified ? -0.3 : 0.6
		},
		{
			name: 'tls_fingerprint',
			value: verified ? 'known-crawler ja4' : 'golang/default ja4',
			weight: verified ? -0.1 : 0.3
		},
		{ name: 'req_rate', value: `${Math.round(6 + rand() * 90)}/min from /24`, weight: 0.2 },
		{ name: 'robots_txt_fetched', value: rand() > 0.3 ? 'yes, 4h ago' : 'no', weight: -0.05 },
		{ name: 'score', value: score.toFixed(2), weight: 0 }
	];
}

export function getTraffic(range: TimeRange = '24h'): TrafficEntry[] {
	const families = getFamilies();
	const rand = rng(42);
	const { count, stepMs } = bucketsFor(range);
	const windowMs = count * stepMs;
	const out: TrafficEntry[] = [];
	for (let i = 0; i < 60; i++) {
		const fam = families[Math.floor(rand() * families.length)];
		const verdict = GROUP_VERDICT[fam.group];
		const score = fam.verified ? 0.05 + rand() * 0.2 : 0.55 + rand() * 0.42;
		const monitor = fam.action !== 'allow' && rand() < 0.25;
		out.push({
			id: `req_${(1000 + i).toString(36)}${Math.floor(rand() * 1e6).toString(36)}`,
			ts: new Date(ANCHOR - Math.floor(rand() * windowMs)).toISOString(),
			family: fam.name,
			verdict,
			route: ROUTES[Math.floor(rand() * ROUTES.length)],
			asn: ASNS[fam.name] ?? 'AS0 Unknown',
			country: COUNTRIES[Math.floor(rand() * COUNTRIES.length)],
			score: Math.round(score * 100) / 100,
			action: fam.action,
			monitor,
			sparkline: trendFor(500 + i, 400 + rand() * 2000, 16),
			signals: signalsFor(fam.name, fam.verified, score, rand),
			policyFired:
				fam.action === 'allow'
					? `Site default: ${fam.group} → allow`
					: `Rule "${ROUTES[Math.floor(rand() * 3)]}": ${fam.group} → ${fam.action}${monitor ? ' (monitor)' : ''}`
		});
	}
	return out.sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts));
}

/* ------------------------------------------------------------------ */
/* Policy                                                              */
/* ------------------------------------------------------------------ */

export function getPolicy(): PolicyDoc {
	return {
		site: 'site_8f3k2m',
		version: 7,
		default_mode: 'monitor',
		default_actions: {
			search_engine: 'allow',
			ai_training: 'block',
			ai_search: 'limit',
			ai_agent: 'allow',
			unverified_automation: 'limit',
			unknown: 'allow'
		},
		routes: [
			{ pattern: '/blog/*', mode: 'enforce', actions: { ai_training: 'block' } },
			{
				pattern: '/docs/*',
				mode: 'enforce',
				actions: { ai_training: 'cache', ai_search: 'cache' }
			},
			{ pattern: '/api/public/*', mode: 'monitor', actions: { unverified_automation: 'tarpit' } }
		],
		allowlist: [
			{ kind: 'ua', value: 'UptimeRobot/2.0' },
			{ kind: 'asn', value: 'AS13335' }
		]
	};
}

/**
 * Route patterns inferred from observed traffic (variable segments collapsed),
 * ranked by volume. In production the control plane derives these from
 * ClickHouse events; new patterns appear here as soon as they are seen.
 */
export function getObservedRoutes(): ObservedRoute[] {
	const rand = rng(77);
	const patterns = [
		'/blog/*',
		'/docs/*',
		'/api/public/*',
		'/pricing',
		'/',
		'/changelog/*',
		'/customers/*',
		'/api/v2/search',
		'/sitemap.xml'
	];
	return patterns.map((pattern, i) => ({
		pattern,
		requestsPerDay: Math.round(42000 / (i + 1) + rand() * 900),
		lastSeen: new Date(ANCHOR - Math.floor(rand() * 3_600_000)).toISOString()
	}));
}

/** Approximate requests/day per family group — used for diff previews. */
export function getGroupVolumes(): Record<FamilyGroup, number> {
	const volumes = {
		search_engine: 0,
		ai_training: 0,
		ai_search: 0,
		ai_agent: 0,
		unverified_automation: 0,
		unknown: 2400
	} as Record<FamilyGroup, number>;
	for (const f of getFamilies()) volumes[f.group] += f.requests;
	return volumes;
}

/* ------------------------------------------------------------------ */
/* Install / SDK                                                       */
/* ------------------------------------------------------------------ */

export function getSdkStatus(): SdkStatus {
	return {
		heartbeat: 'ok',
		lastSeen: new Date(ANCHOR - 42_000).toISOString(),
		sdkVersion: '0.4.2',
		fastPathVersion: 7,
		siteKey: 'fp_live_8f3k2mQxWvY4tZnR6bJd'
	};
}

/* ------------------------------------------------------------------ */
/* Alerts                                                              */
/* ------------------------------------------------------------------ */

const rule = (
	id: string,
	kind: AlertRule['kind'],
	label: string,
	threshold: string,
	extra: Partial<AlertRule> = {}
): AlertRule => ({
	id,
	kind,
	label,
	threshold,
	thresholdValue: null,
	enabled: true,
	system: false,
	destinations: [],
	apiDestinations: 0,
	createdAt: null,
	...extra
});

/** Same shape as the control plane's GET /alerts/rules (api/dashboard_alerts.py). */
export function getAlertRules(): AlertRule[] {
	return [
		rule(
			'al_new_family',
			'new_family',
			'New family seen',
			'a bot family was added to or updated in the catalog in the last 24 h',
			{ destinations: ['dst_slack', 'dst_email'] }
		),
		rule(
			'al_spike',
			'spike',
			'Traffic spike',
			"last full hour's decisions > 3× the trailing 24 h hourly average",
			{ thresholdValue: 3, destinations: ['dst_slack'] }
		),
		rule(
			'al_blockrate',
			'block_rate_change',
			'Block-rate change',
			"last hour's block rate > 2× the trailing 24 h rate (and above 5%)",
			{ enabled: false, destinations: ['dst_email'] }
		),
		rule(
			'sys_low_confidence',
			'low_confidence',
			'Low-confidence traffic',
			'≥ 50 unsure-band (score 20–60) requests/hour from one family on one enforced route',
			{ system: true, destinations: ['owner'] }
		),
		rule(
			'sys_weekly_digest',
			'weekly_digest',
			'Weekly digest',
			"every Monday: last week's numbers",
			{ system: true, destinations: ['owner'] }
		),
		rule(
			'sys_anomaly',
			'anomaly',
			'Traffic anomaly',
			'a route or family deviates from its 14-day baseline (robust z ≥ 4 and ≥ 30 requests/hour)',
			{ system: true, destinations: ['owner'] }
		),
		rule(
			'sys_content_theft',
			'content_theft',
			'Fresh content scraped fast',
			'a page first seen in the last 48 h is fetched within 15 min by ≥ 3 automated families or ≥ 2 unverified networks',
			{ system: true, destinations: ['owner'] }
		)
	];
}

export function getAlertDestinations(): AlertDestination[] {
	return [
		{
			id: 'dst_slack',
			kind: 'slack',
			target: 'hooks.slack.com/services/…demo',
			label: '#fencepost-alerts',
			enabled: true,
			createdAt: null,
			rules: 2
		},
		{
			id: 'dst_email',
			kind: 'email',
			target: 'ops@acme.dev',
			label: null,
			enabled: true,
			createdAt: null,
			rules: 2
		}
	];
}

export function getAlertEvents(): AlertEvent[] {
	return [
		{
			id: 'ev_1',
			ts: new Date(ANCHOR - 2 * 3600_000).toISOString(),
			kind: 'new_family',
			ruleId: 'al_new_family',
			message: 'New family "scrapy/unlabelled" first seen on /api/public/* (AS9009, NL)',
			delivered: ['slack:hooks.slack.com/services/…demo', 'email:ops@acme.dev']
		},
		{
			id: 'ev_2',
			ts: new Date(ANCHOR - 26 * 3600_000).toISOString(),
			kind: 'spike',
			ruleId: 'al_spike',
			message: 'Bytespider at 4.1× baseline on /blog/* for 22 min (tarpit applied)',
			delivered: ['slack:hooks.slack.com/services/…demo']
		},
		{
			id: 'ev_3',
			ts: new Date(ANCHOR - 5 * 86_400_000).toISOString(),
			kind: 'block_rate_change',
			ruleId: 'al_blockrate',
			message: 'Blocked share rose from 8% to 19% after policy v6 → v7',
			delivered: ['email:ops@acme.dev']
		},
		{
			id: 'ev_4',
			ts: new Date(ANCHOR - 6 * 86_400_000).toISOString(),
			kind: 'weekly_digest',
			ruleId: 'sys_weekly_digest',
			message:
				'Weekly digest for acme-docs (2026-W41): 1204331 requests, 38.2% automated; owner emailed',
			delivered: ['email:you@example.com']
		}
	];
}

/* ------------------------------------------------------------------ */
/* Billing                                                             */
/* ------------------------------------------------------------------ */

export function getBilling(): BillingInfo {
	const trialEnd = new Date(Date.UTC(2026, 9, 24, 12)).toISOString();
	const growth = catalogPlan('growth');
	return {
		plan: 'Growth',
		planId: 'growth',
		pricePerMonthUsd: growth.price_eur,
		currency: 'EUR',
		includedRequests: growth.included_requests,
		usedRequests: 1_064_000,
		overageCents: 0,
		overagePer1mCents: OVERAGE_CENTS_PER_1M,
		commissionPct: COMMISSION_PCT,
		features: growth.features,
		trialPlan: 'growth',
		spendCapUsd: 250,
		spendCapCents: 25_000,
		trialDaysLeft: 9,
		trialEndsAt: trialEnd,
		graceUntil: null,
		sitesSuspended: false,
		subscription: null,
		invoices: [
			{ id: 'in_0914', number: 'DEMO-0003', date: '2026-09-14', amountUsd: 178.8, status: 'paid' },
			{ id: 'in_0814', number: 'DEMO-0002', date: '2026-08-14', amountUsd: 178.8, status: 'paid' },
			{ id: 'in_0714', number: 'DEMO-0001', date: '2026-07-14', amountUsd: 184.8, status: 'paid' }
		],
		portalUrl: '',
		plans: CATALOG.plans.map((p) => ({
			id: p.id,
			name: p.name,
			priceEur: p.price_eur,
			priceFrom: p.price_from,
			maxSites: p.max_sites,
			includedDecisions: p.included_requests,
			features: p.features
		})),
		canManage: false,
		manageReason: t('billing.demoReason'),
		hasBillingAccount: false,
		testMode: true,
		demo: true
	};
}

/* ------------------------------------------------------------------ */
/* Settings                                                            */
/* ------------------------------------------------------------------ */

export function getMembers(): Member[] {
	return [
		{ id: 'u_1', name: 'Demo Owner', email: 'you@example.com', role: 'owner', you: true },
		{ id: 'u_2', name: 'Dana Reeve', email: 'dana@acme.dev', role: 'admin', you: false },
		{ id: 'u_3', name: 'Sam Iyer', email: 'sam@acme.dev', role: 'member', you: false }
	];
}

export function getApiTokens(): ApiToken[] {
	return [
		{
			id: 'tok_1',
			label: 'terraform',
			prefix: 'fp_mgmt_k3J9…',
			createdAt: '2026-08-02',
			lastUsed: '2026-10-13',
			expiresAt: null
		},
		{
			id: 'tok_2',
			label: 'ci-deploy',
			prefix: 'fp_mgmt_p7Qw…',
			createdAt: '2026-09-18',
			lastUsed: null,
			expiresAt: '2026-12-17'
		}
	];
}

export function getOrgSettings(): OrgSettings {
	return { orgName: 'Acme Dev', dataRegion: 'eu-central', retentionDays: 30 };
}
