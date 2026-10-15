/**
 * Request-metadata analytics: geo, ASN and JA4 breakdowns.
 *
 * Self-contained on purpose — it carries its own PRNG, anchor and control-plane
 * `get` helper (mirroring `./index.ts` / `./mock.ts`) so it never races the
 * main api/mock modules. Everything derives from a fixed seed and anchor, so
 * the dashboard demos standalone and tests can assert exact values.
 */
import { env } from '$env/dynamic/public';
import type { TimeRange } from '../types';
import { withSite } from './site';

/** Fixed anchor so every series is deterministic (same instant as mock.ts). */
export const METADATA_ANCHOR = Date.parse('2026-10-14T12:00:00Z');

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

/** How many days (possibly fractional) a time range spans. */
export function metadataRangeDays(range: TimeRange): number {
	switch (range) {
		case '1h':
			return 1 / 24;
		case '24h':
			return 1;
		case '7d':
			return 7;
		case '30d':
			return 30;
	}
}

const round1 = (n: number) => Math.round(n * 10) / 10;

/* ------------------------------------------------------------------ */
/* Types                                                               */
/* ------------------------------------------------------------------ */

/** One country row of the geo breakdown (derived from truncated prefixes). */
export interface GeoRow {
	/** ISO 3166-1 alpha-2 code. */
	code: string;
	name: string;
	requests: number;
	/** Share of all requests in range, percent, one decimal. */
	sharePct: number;
	/** Share of this country's requests classified automated, percent. */
	automatedPct: number;
	/** The family contributing most automated requests here. */
	topFamily: string;
}

export type AsnType = 'datacenter' | 'residential' | 'mobile';

/** One origin-network row of the ASN breakdown. */
export interface AsnRow {
	/** 'AS14618' */
	asn: string;
	org: string;
	type: AsnType;
	requests: number;
	automatedPct: number;
	topFamily: string;
	/** ~16-point request trend across the selected range. */
	trend: number[];
}

/** One TLS-fingerprint row of the JA4 breakdown. */
export interface Ja4Row {
	/** Full JA4 string, e.g. t13d1516h2_8daaf6152771_02713d6af862. */
	ja4: string;
	requests: number;
	/** Distinct user-agent strings seen under this fingerprint. */
	distinctUserAgents: number;
	/** Distinct families seen under this fingerprint. */
	distinctFamilies: number;
	/** Verdict split; the three counts sum to `requests`. */
	verdicts: { allow: number; limit: number; block: number };
}

/* ------------------------------------------------------------------ */
/* Geo                                                                 */
/* ------------------------------------------------------------------ */

const GEO_DEFS: Array<{
	code: string;
	name: string;
	perDay: number;
	automatedPct: number;
	topFamily: string;
}> = [
	{ code: 'US', name: 'United States', perDay: 182_000, automatedPct: 34, topFamily: 'Googlebot' },
	{ code: 'DE', name: 'Germany', perDay: 54_000, automatedPct: 63, topFamily: 'GPTBot' },
	{ code: 'CN', name: 'China', perDay: 41_000, automatedPct: 88, topFamily: 'Bytespider' },
	{
		code: 'SG',
		name: 'Singapore',
		perDay: 33_000,
		automatedPct: 79,
		topFamily: 'scrapy/unlabelled'
	},
	{ code: 'NL', name: 'Netherlands', perDay: 28_000, automatedPct: 74, topFamily: 'ClaudeBot' },
	{ code: 'FR', name: 'France', perDay: 21_000, automatedPct: 41, topFamily: 'ClaudeBot' },
	{ code: 'GB', name: 'United Kingdom', perDay: 19_000, automatedPct: 37, topFamily: 'Googlebot' },
	{ code: 'IN', name: 'India', perDay: 14_000, automatedPct: 56, topFamily: 'GPTBot' },
	{ code: 'BR', name: 'Brazil', perDay: 9_800, automatedPct: 44, topFamily: 'Amazonbot' },
	{ code: 'IE', name: 'Ireland', perDay: 8_600, automatedPct: 68, topFamily: 'CCBot' }
];

/** Top countries by request volume, sorted descending. */
export function getGeoRows(range: TimeRange): GeoRow[] {
	const days = metadataRangeDays(range);
	const rand = rng(4101);
	const rows = GEO_DEFS.map((def) => {
		const jitter = 0.92 + rand() * 0.16; // fixed per row, so ranges scale monotonically
		const requests = Math.max(1, Math.round(def.perDay * days * jitter));
		return {
			code: def.code,
			name: def.name,
			requests,
			automatedPct: round1(Math.min(99, def.automatedPct * (0.96 + rand() * 0.08))),
			topFamily: def.topFamily
		};
	});
	// These ten cover ~93% of traffic; the long tail is not listed.
	const total = rows.reduce((s, r) => s + r.requests, 0) / 0.93;
	return rows
		.map((r) => ({ ...r, sharePct: round1((r.requests / total) * 100) }))
		.sort((a, b) => b.requests - a.requests);
}

/* ------------------------------------------------------------------ */
/* ASN                                                                 */
/* ------------------------------------------------------------------ */

const ASN_DEFS: Array<{
	asn: string;
	org: string;
	type: AsnType;
	perDay: number;
	automatedPct: number;
	topFamily: string;
}> = [
	{
		asn: 'AS14618',
		org: 'Amazon.com',
		type: 'datacenter',
		perDay: 72_000,
		automatedPct: 94,
		topFamily: 'GPTBot'
	},
	{
		asn: 'AS15169',
		org: 'Google',
		type: 'datacenter',
		perDay: 64_000,
		automatedPct: 97,
		topFamily: 'Googlebot'
	},
	{
		asn: 'AS16509',
		org: 'Amazon',
		type: 'datacenter',
		perDay: 58_000,
		automatedPct: 91,
		topFamily: 'ClaudeBot'
	},
	{
		asn: 'AS8075',
		org: 'Microsoft',
		type: 'datacenter',
		perDay: 31_000,
		automatedPct: 89,
		topFamily: 'GPTBot'
	},
	{
		asn: 'AS24940',
		org: 'Hetzner Online',
		type: 'datacenter',
		perDay: 26_000,
		automatedPct: 96,
		topFamily: 'scrapy/unlabelled'
	},
	{
		asn: 'AS4134',
		org: 'Chinanet',
		type: 'datacenter',
		perDay: 24_000,
		automatedPct: 93,
		topFamily: 'Bytespider'
	},
	{
		asn: 'AS7922',
		org: 'Comcast',
		type: 'residential',
		perDay: 21_000,
		automatedPct: 8,
		topFamily: 'ChatGPT-User'
	},
	{
		asn: 'AS13335',
		org: 'Cloudflare',
		type: 'datacenter',
		perDay: 18_000,
		automatedPct: 71,
		topFamily: 'PerplexityBot'
	},
	{
		asn: 'AS3320',
		org: 'Deutsche Telekom',
		type: 'residential',
		perDay: 15_000,
		automatedPct: 11,
		topFamily: 'Claude-User'
	},
	{
		asn: 'AS9009',
		org: 'M247 Europe',
		type: 'datacenter',
		perDay: 12_000,
		automatedPct: 98,
		topFamily: 'scrapy/unlabelled'
	}
];

const TREND_POINTS = 16;

function trendFor(seed: number, total: number): number[] {
	const rand = rng(seed);
	const out: number[] = [];
	let level = total / TREND_POINTS;
	for (let i = 0; i < TREND_POINTS; i++) {
		level = Math.max(1, level * (0.86 + rand() * 0.3));
		out.push(Math.round(level));
	}
	return out;
}

/** Top origin networks by request volume, sorted descending. */
export function getAsnRows(range: TimeRange): AsnRow[] {
	const days = metadataRangeDays(range);
	const rand = rng(4202);
	return ASN_DEFS.map((def, i) => {
		const jitter = 0.92 + rand() * 0.16; // fixed per row, so ranges scale monotonically
		const requests = Math.max(1, Math.round(def.perDay * days * jitter));
		return {
			asn: def.asn,
			org: def.org,
			type: def.type,
			requests,
			automatedPct: round1(Math.min(99, def.automatedPct * (0.96 + rand() * 0.08))),
			topFamily: def.topFamily,
			trend: trendFor(4300 + i, requests)
		};
	}).sort((a, b) => b.requests - a.requests);
}

/* ------------------------------------------------------------------ */
/* JA4                                                                 */
/* ------------------------------------------------------------------ */

const JA4_DEFS: Array<{
	ja4: string;
	perDay: number;
	distinctUserAgents: number;
	distinctFamilies: number;
	/** allow / limit / block mix, summing to 1. */
	mix: [number, number, number];
}> = [
	// browser-grade stacks: one or two UAs, almost all allowed
	{
		ja4: 't13d1516h2_8daaf6152771_02713d6af862',
		perDay: 96_000,
		distinctUserAgents: 4,
		distinctFamilies: 2,
		mix: [0.91, 0.07, 0.02]
	},
	{
		ja4: 't13d1715h2_5b57614c22b0_93c746dc12af',
		perDay: 54_000,
		distinctUserAgents: 2,
		distinctFamilies: 1,
		mix: [0.88, 0.1, 0.02]
	},
	{
		ja4: 't13d1517h2_5b57614c22b0_3d5424432f57',
		perDay: 38_000,
		distinctUserAgents: 3,
		distinctFamilies: 2,
		mix: [0.72, 0.21, 0.07]
	},
	// golang default TLS stack rotating UAs — the classic scraper tell
	{
		ja4: 't12d1413h1_c866b44c5a26_e3b0cb8ad9e3',
		perDay: 31_000,
		distinctUserAgents: 14,
		distinctFamilies: 4,
		mix: [0.06, 0.22, 0.72]
	},
	{
		ja4: 't13d1908h2_0d8feac7bc37_7395dae3b2f3',
		perDay: 22_000,
		distinctUserAgents: 9,
		distinctFamilies: 3,
		mix: [0.11, 0.31, 0.58]
	},
	{
		ja4: 't13d1414h2_a09f3c656075_14788d8d241b',
		perDay: 14_000,
		distinctUserAgents: 1,
		distinctFamilies: 1,
		mix: [0.64, 0.28, 0.08]
	},
	// python-requests default
	{
		ja4: 't12d0908h1_e3b0c44298fc_d41d8cd98f00',
		perDay: 9_000,
		distinctUserAgents: 5,
		distinctFamilies: 2,
		mix: [0.09, 0.4, 0.51]
	},
	{
		ja4: 't13d1516h2_02713d6af862_8daaf6152771',
		perDay: 6_200,
		distinctUserAgents: 1,
		distinctFamilies: 1,
		mix: [0.83, 0.12, 0.05]
	}
];

/** Top TLS fingerprints by request volume, sorted descending. */
export function getJa4Rows(range: TimeRange): Ja4Row[] {
	const days = metadataRangeDays(range);
	const rand = rng(4404);
	return JA4_DEFS.map((def) => {
		const jitter = 0.92 + rand() * 0.16; // fixed per row, so ranges scale monotonically
		const requests = Math.max(3, Math.round(def.perDay * days * jitter));
		const allow = Math.round(requests * def.mix[0]);
		const limit = Math.round(requests * def.mix[1]);
		const block = requests - allow - limit; // remainder, so the split sums exactly
		return {
			ja4: def.ja4,
			requests,
			distinctUserAgents: def.distinctUserAgents,
			distinctFamilies: def.distinctFamilies,
			verdicts: { allow, limit, block }
		};
	}).sort((a, b) => b.requests - a.requests);
}

/** One fingerprint rotating through many UAs is the flagged pattern. */
export const UA_ROTATION_THRESHOLD = 5;

export function hasUaRotation(row: Pick<Ja4Row, 'distinctUserAgents'>): boolean {
	return row.distinctUserAgents > UA_ROTATION_THRESHOLD;
}

/* ------------------------------------------------------------------ */
/* API fetchers (control plane with mock fallback)                      */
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

export const metadataApi = {
	geo: (range: TimeRange): Promise<GeoRow[]> =>
		get(`/stats/geo?range=${range}`, () => getGeoRows(range)),

	asns: (range: TimeRange): Promise<AsnRow[]> =>
		get(`/stats/asns?range=${range}`, () => getAsnRows(range)),

	ja4: (range: TimeRange): Promise<Ja4Row[]> =>
		get(`/stats/ja4?range=${range}`, () => getJa4Rows(range))
};
