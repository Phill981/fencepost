/**
 * Benchmarks vs similar sites, policy recommendations, and the opt-in toggle.
 *
 * Self-contained like `./report.ts` (own control-plane helpers and mock) and
 * with the same strict rule: the mock is served ONLY when no control plane is
 * configured (`PUBLIC_CONTROL_URL` unset — the standalone demo) and is always
 * flagged `demo: true`. On a real deployment a failed fetch is an honest
 * "unavailable" state, never invented cohort numbers.
 *
 * Applying a recommendation reuses the existing one-click override endpoint
 * (`POST /api/v1/blocked/action`); there is no recommendations write API.
 * Unlike `blockedApi.setAction`, errors propagate here: a card must not say
 * "applied" when the policy did not change.
 */
import { env } from '$env/dynamic/public';
import { catalogue, type MessageKey } from '$lib/i18n/catalogue';
import { labelList, t } from '$lib/i18n/translate';
import { fmtPct } from '$lib/utils/format';
import { ACTION_LABELS, type FamilyGroup, type TimeRange } from '../types';
import { csrfHeaders } from './csrf';
import { withSite } from './site';

const TIMEOUT_MS = 10_000;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

export function hasControlPlane(): boolean {
	return baseUrl() !== '';
}

/* ------------------------------------------------------------------ */
/* Types — mirror apps/control services/benchmarks.py                  */
/* ------------------------------------------------------------------ */

export type BenchRange = '7d' | '30d';
export type MetricKey = 'automated' | 'verifiedAi' | 'unverified' | 'blocked' | 'aiReferral';
export type ActionBucket = 'allow' | 'limit' | 'block';

export interface Cohort {
	label: string;
	tier: string | null;
	/** Bucketed, e.g. "5–9 sites" — the exact number is not shared. */
	size: string;
	/** The bucket alone ("5–9"), for the translated size. */
	sizeRange?: string;
}

export interface BenchmarkMetric {
	key: MetricKey;
	label: string;
	/** "of requests are automated" — completes "38% …". */
	means: string;
	/** null when this site had no traffic in the range. */
	site: number | null;
	median: number;
	p25: number;
	p75: number;
	/** Share of cohort sites below this site (ties half), 0–100. */
	percentile: number | null;
}

export interface Unavailable {
	available: false;
	consent: boolean;
	/** English; `reasonCode` + `reasonParams` give the translated text. */
	reason: string;
	reasonCode?: string;
	reasonParams?: Record<string, number>;
	minSites?: number;
	demo?: boolean;
}

export type BenchmarksView =
	| {
			available: true;
			consent: true;
			range: BenchRange;
			cohort: Cohort;
			metrics: BenchmarkMetric[];
			demo?: boolean;
	  }
	| Unavailable;

export interface Recommendation {
	family: string;
	name: string;
	operator: string;
	group: FamilyGroup;
	current: ActionBucket;
	currentSource: string;
	suggested: ActionBucket;
	direction: 'stricter' | 'looser';
	sharePct: number;
	text: string;
	apply: { family: string; action: ActionBucket };
}

export type RecommendationsView =
	| {
			available: true;
			consent: true;
			cohort: Cohort;
			threshold: number;
			recommendations: Recommendation[];
			demo?: boolean;
	  }
	| Unavailable;

export interface Consent {
	shareBenchmarks: boolean;
	minSites: number;
	minOrgs: number;
	shared: string[];
	neverShared: string[];
	demo?: boolean;
}

export interface ApplyResult {
	ok: boolean;
	family: string;
	action: string;
	version: number;
	demo?: boolean;
}

/* ------------------------------------------------------------------ */
/* Helpers (unit-tested)                                               */
/* ------------------------------------------------------------------ */

/** Benchmarks support 7d and 30d; shorter overview ranges compare on 7d. */
export function benchRange(range: TimeRange): BenchRange {
	return range === '30d' ? '30d' : '7d';
}

export function fmtShare(n: number | null): string {
	return n === null ? '—' : fmtPct(n, 1);
}

/** "above 60% of similar sites" — plain-language percentile rank. */
export function percentilePhrase(p: number | null): string {
	if (p === null) return t('bench.noTraffic');
	if (p >= 50) return t('bench.higher', { p: Math.round(p) });
	return t('bench.lower', { p: Math.round(100 - p) });
}

/** Position (0–100) of a value on a metric's track, scaled to fit all markers. */
export function trackScale(m: BenchmarkMetric): (v: number) => number {
	const max = Math.max(m.p75, m.median, m.site ?? 0, 1) * 1.15;
	return (v: number) => Math.max(0, Math.min(100, (v / max) * 100));
}

/** The one-line ConfirmLine summary before applying a recommendation. */
export function applySummary(r: Recommendation): string {
	return t('bench.applySummary', {
		verb: t(`bench.verb.${r.suggested}`),
		name: r.name,
		family: r.family,
		current: ACTION_LABELS[r.current]
	});
}

/** Why benchmarks are unavailable, in the UI language (the server's English as a fallback). */
export function unavailableReason(v: Unavailable): string {
	const key = `bench.reason.${v.reasonCode ?? ''}`;
	return v.reasonCode && key in catalogue.en ? t(key as MessageKey, v.reasonParams) : v.reason;
}

/** "All consenting sites" / "Consenting sites on the Growth plan" in the UI language;
 *  `inline` for the middle of a sentence ("… of all consenting sites"). */
export function cohortLabel(c: Cohort, inline = false): string {
	if (!c.tier) return t(inline ? 'bench.cohort.allInline' : 'bench.cohort.all');
	const key = `plan.name.${c.tier}`;
	const plan = key in catalogue.en ? t(key as MessageKey) : c.tier;
	return t(inline ? 'bench.cohort.tierInline' : 'bench.cohort.tier', { plan });
}

export function cohortSize(c: Cohort): string {
	return c.sizeRange ? t('bench.cohort.size', { range: c.sizeRange }) : c.size;
}

/** Metric label in the UI language (the server sends English). */
export function metricLabel(m: BenchmarkMetric): string {
	return t(`bench.metric.${m.key}`);
}

/** "93% of similar sites block Bytespider (you: limit)", rebuilt client-side
 *  from the fields so it follows the UI language. */
export function recommendationText(r: Recommendation): string {
	return t('bench.recText', {
		pct: Math.round(r.sharePct),
		action: ACTION_LABELS[r.suggested],
		name: r.name,
		current: ACTION_LABELS[r.current]
	});
}

/* ------------------------------------------------------------------ */
/* Mocks (standalone demo only, always flagged)                        */
/* ------------------------------------------------------------------ */

const DEMO_COHORT: Cohort = {
	label: 'All consenting sites',
	tier: null,
	size: '25–99 sites',
	sizeRange: '25–99'
};

export const DEMO_METRICS: BenchmarkMetric[] = [
	{
		key: 'automated',
		label: 'Automated share',
		means: 'of requests are automated',
		site: 38.2,
		median: 31.4,
		p25: 22.9,
		p75: 41.7,
		percentile: 64
	},
	{
		key: 'verifiedAi',
		label: 'Verified AI crawlers',
		means: 'of requests are verified AI crawlers',
		site: 17.5,
		median: 14.2,
		p25: 9.8,
		p75: 19.6,
		percentile: 61
	},
	{
		key: 'unverified',
		label: 'Unverified automation',
		means: 'of requests are unverified automation',
		site: 12.1,
		median: 8.4,
		p25: 5.1,
		p75: 13.3,
		percentile: 70
	},
	{
		key: 'blocked',
		label: 'Blocked share',
		means: 'of requests are blocked',
		site: 4.3,
		median: 7.9,
		p25: 3.2,
		p75: 12.6,
		percentile: 34
	},
	{
		key: 'aiReferral',
		label: 'AI-assistant referrals',
		means: 'of human visits come from AI assistants',
		site: 1.9,
		median: 1.2,
		p25: 0.6,
		p75: 2.4,
		percentile: 62
	}
];

export const DEMO_RECOMMENDATIONS: Recommendation[] = [
	{
		family: 'bytedance:bytespider',
		name: 'Bytespider',
		operator: 'ByteDance',
		group: 'unverified_automation',
		current: 'limit',
		currentSource: 'default',
		suggested: 'block',
		direction: 'stricter',
		sharePct: 93.1,
		text: '93% of similar sites block Bytespider (you: limit)',
		apply: { family: 'bytedance:bytespider', action: 'block' }
	},
	{
		family: 'openai:oai-searchbot',
		name: 'OAI-SearchBot',
		operator: 'OpenAI',
		group: 'ai_search',
		current: 'limit',
		currentSource: 'default',
		suggested: 'allow',
		direction: 'looser',
		sharePct: 76.4,
		text: '76% of similar sites allow OAI-SearchBot (you: limit)',
		apply: { family: 'openai:oai-searchbot', action: 'allow' }
	}
];

const SERVER_SHARED = [
	'Per-site shares of your traffic: automated, verified AI crawlers, unverified automation, blocked, and AI-assistant referrals (percentages, not counts)',
	'The action your current policy takes per family group and per bot family (block / limit / allow)',
	'Your plan tier, to compare like with like'
];
const SERVER_NEVER = [
	'Routes or page paths',
	'IP addresses, ASNs, countries, fingerprints or user agents',
	'Request counts of any kind',
	'Site names, domains, org names or ids'
];

let demoConsent = true;
let demoApplied = new Set<string>();

/** Reset the standalone-demo state (tests). */
export function resetDemo(): void {
	demoConsent = true;
	demoApplied = new Set();
}

const NO_CONSENT_DEMO: Unavailable = {
	available: false,
	consent: false,
	reason:
		'Benchmarks are opt-in. Turn on benchmark sharing in Settings to compare with similar sites.',
	reasonCode: 'no_consent',
	demo: true
};

export function demoBenchmarks(range: BenchRange): BenchmarksView {
	if (!demoConsent) return NO_CONSENT_DEMO;
	return {
		available: true,
		consent: true,
		range,
		cohort: DEMO_COHORT,
		metrics: DEMO_METRICS,
		demo: true
	};
}

export function demoRecommendations(): RecommendationsView {
	if (!demoConsent) return NO_CONSENT_DEMO;
	return {
		available: true,
		consent: true,
		cohort: DEMO_COHORT,
		threshold: 0.7,
		recommendations: DEMO_RECOMMENDATIONS.filter((r) => !demoApplied.has(r.family)),
		demo: true
	};
}

/* ------------------------------------------------------------------ */
/* Fetchers                                                            */
/* ------------------------------------------------------------------ */

export const UNAVAILABLE_REASON = 'Benchmarks are temporarily unavailable.';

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
	return (await res.json()) as T;
}

function failed(): Unavailable {
	return {
		available: false,
		consent: true,
		reason: UNAVAILABLE_REASON,
		reasonCode: 'unavailable'
	};
}

export async function fetchBenchmarks(range: BenchRange): Promise<BenchmarksView> {
	if (!hasControlPlane()) return demoBenchmarks(range);
	try {
		return await call<BenchmarksView>('GET', `/benchmarks?range=${range}`);
	} catch {
		return failed();
	}
}

export async function fetchRecommendations(): Promise<RecommendationsView> {
	if (!hasControlPlane()) return demoRecommendations();
	try {
		return await call<RecommendationsView>('GET', '/recommendations');
	} catch {
		return failed();
	}
}

/** Apply via the existing one-click override path. Errors propagate. */
export async function applyRecommendation(r: Recommendation): Promise<ApplyResult> {
	if (!hasControlPlane()) {
		demoApplied.add(r.family);
		return { ok: true, family: r.apply.family, action: r.apply.action, version: 0, demo: true };
	}
	return call<ApplyResult>('POST', '/blocked/action', r.apply);
}

const SHARED_KEYS = ['bench.share.0', 'bench.share.1', 'bench.share.2'] as const;
const NEVER_KEYS = ['bench.never.0', 'bench.never.1', 'bench.never.2', 'bench.never.3'] as const;

/** The consent copy is fixed server text (api/benchmarks.py SHARED / NEVER_SHARED):
 *  worded from the catalogue when it is the known list, kept as sent otherwise. */
export function localizeConsent(c: Consent): Consent {
	const same = (got: string[], want: string[]) =>
		got.length === want.length && got.every((x, i) => x === want[i]);
	return {
		...c,
		shared: same(c.shared, SERVER_SHARED) ? (labelList([...SHARED_KEYS]) as string[]) : c.shared,
		neverShared: same(c.neverShared, SERVER_NEVER)
			? (labelList([...NEVER_KEYS]) as string[])
			: c.neverShared
	};
}

export const consentApi = {
	get: async (): Promise<Consent> => {
		if (!hasControlPlane()) {
			return {
				shareBenchmarks: demoConsent,
				minSites: 5,
				minOrgs: 3,
				shared: labelList([...SHARED_KEYS]) as string[],
				neverShared: labelList([...NEVER_KEYS]) as string[],
				demo: true
			};
		}
		return localizeConsent(await call<Consent>('GET', '/benchmarks/consent'));
	},
	set: async (shareBenchmarks: boolean): Promise<Consent> => {
		if (!hasControlPlane()) {
			demoConsent = shareBenchmarks;
			return consentApi.get();
		}
		return localizeConsent(await call<Consent>('PUT', '/benchmarks/consent', { shareBenchmarks }));
	}
};

/* ------------------------------------------------------------------ */
/* Apply flow (card → ConfirmLine → applied | error), UI-agnostic      */
/* ------------------------------------------------------------------ */

export type ApplyState =
	| { step: 'idle' }
	| { step: 'confirming'; rec: Recommendation; summary: string }
	| { step: 'applying'; rec: Recommendation }
	| { step: 'applied'; rec: Recommendation; version: number; demo: boolean }
	| { step: 'error'; rec: Recommendation; message: string };

export function startApply(rec: Recommendation): ApplyState {
	return { step: 'confirming', rec, summary: applySummary(rec) };
}

export async function confirmApply(
	state: ApplyState,
	apply: (r: Recommendation) => Promise<ApplyResult> = applyRecommendation
): Promise<ApplyState> {
	if (state.step !== 'confirming') return state;
	try {
		const out = await apply(state.rec);
		return { step: 'applied', rec: state.rec, version: out.version, demo: Boolean(out.demo) };
	} catch {
		return {
			step: 'error',
			rec: state.rec,
			message: t('bench.applyFailed', { name: state.rec.name })
		};
	}
}
