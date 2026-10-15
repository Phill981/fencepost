/**
 * Traffic-screen filter state ↔ URL query params, the API query built from it,
 * chart drill-down → filter mappings, and the pure filtering/sorting used for
 * the offline mock. Kept DOM-free so it is unit-testable and so deep links
 * (`/traffic?route=/docs/*`, drill-downs, saved views) stay stable.
 *
 * The URL is the source of truth. Keys:
 *   family, cls (comma list of classes), verdict (enforcement action), route
 *   (exact or trailing "*" prefix), country, asn, q, from/to (ISO window),
 *   score_min/score_max (0–100), flag (client-side review flags), sort, dir.
 * Older links used `verdict=<class>`; those parse into `cls`.
 */
import { intlTag } from '$lib/i18n/locale.svelte';
import { t } from '$lib/i18n/translate';
import type { Action, ScoreBucket, TrafficEntry, UsagePoint, Verdict } from '../types';
import { ACTIONS, VERDICTS } from '../types';

export type SortKey = 'ts' | 'family' | 'verdict' | 'route' | 'country' | 'score' | 'action';

export const SORT_KEYS: SortKey[] = [
	'ts',
	'family',
	'verdict',
	'route',
	'country',
	'score',
	'action'
];

/** Sorts the API performs (keyset-paged); the rest sort within loaded rows. */
export const SERVER_SORTS: SortKey[] = ['ts', 'score', 'route', 'country', 'action'];

export interface TrafficFilters {
	family: string; // '' = all
	cls: Verdict[]; // [] = all classes
	verdict: Action | ''; // enforcement action; '' = all
	route: string; // '' = all; "/docs/*" = prefix
	country: string; // '' = all
	asn: string; // '' = all; "AS14618"
	/** '' = all, 'any' = any flag, 'none' = unflagged, otherwise a flag id. */
	flag: string;
	q: string; // free text over route, family and ASN
	from: string; // ISO timestamp ('' = range start)
	to: string; // ISO timestamp, exclusive ('' = now)
	scoreMin: number | null; // 0–100, inclusive
	scoreMax: number | null; // 0–100, exclusive (100 includes 100)
	sort: SortKey;
	dir: 'asc' | 'desc';
}

export const DEFAULT_FILTERS: TrafficFilters = {
	family: '',
	cls: [],
	verdict: '',
	route: '',
	country: '',
	asn: '',
	flag: '',
	q: '',
	from: '',
	to: '',
	scoreMin: null,
	scoreMax: null,
	sort: 'ts',
	dir: 'desc'
};

/** Filter fields cleared by "Clear" (sort/dir survive). */
export const CLEARED: Partial<TrafficFilters> = {
	family: '',
	cls: [],
	verdict: '',
	route: '',
	country: '',
	asn: '',
	flag: '',
	q: '',
	from: '',
	to: '',
	scoreMin: null,
	scoreMax: null
};

function parseScore(raw: string | null): number | null {
	if (raw === null || raw.trim() === '') return null;
	const n = Number(raw);
	return Number.isInteger(n) && n >= 0 && n <= 100 ? n : null;
}

function parseIso(raw: string | null): string {
	if (!raw) return '';
	return Number.isNaN(Date.parse(raw)) ? '' : raw;
}

function normAsn(raw: string | null): string {
	const m = /^\s*(?:AS)?(\d{1,10})\b/i.exec(raw ?? '');
	return m ? `AS${m[1]}` : '';
}

export function parseFilters(params: URLSearchParams): TrafficFilters {
	const sort = params.get('sort') ?? '';
	const dir = params.get('dir') ?? '';
	const verdictRaw = params.get('verdict') ?? '';
	const cls = (params.get('cls') ?? '')
		.split(',')
		.map((c) => c.trim())
		.filter((c): c is Verdict => (VERDICTS as string[]).includes(c));
	let verdict: Action | '' = '';
	if ((ACTIONS as string[]).includes(verdictRaw)) verdict = verdictRaw as Action;
	else if ((VERDICTS as string[]).includes(verdictRaw)) cls.push(verdictRaw as Verdict);
	return {
		family: params.get('family') ?? '',
		cls: VERDICTS.filter((v) => cls.includes(v)), // canonical order, no dupes
		verdict,
		route: params.get('route') ?? '',
		country: params.get('country') ?? '',
		asn: normAsn(params.get('asn')),
		flag: params.get('flag') ?? '',
		q: params.get('q') ?? '',
		from: parseIso(params.get('from')),
		to: parseIso(params.get('to')),
		scoreMin: parseScore(params.get('score_min')),
		scoreMax: parseScore(params.get('score_max')),
		sort: (SORT_KEYS as string[]).includes(sort) ? (sort as SortKey) : DEFAULT_FILTERS.sort,
		dir: dir === 'asc' || dir === 'desc' ? dir : DEFAULT_FILTERS.dir
	};
}

function filterParams(f: TrafficFilters, withFlag: boolean): URLSearchParams {
	const params = new URLSearchParams();
	if (f.family) params.set('family', f.family);
	if (f.cls.length) params.set('cls', VERDICTS.filter((v) => f.cls.includes(v)).join(','));
	if (f.verdict) params.set('verdict', f.verdict);
	if (f.route) params.set('route', f.route);
	if (f.country) params.set('country', f.country);
	if (f.asn) params.set('asn', f.asn);
	if (f.q) params.set('q', f.q);
	if (f.from) params.set('from', f.from);
	if (f.to) params.set('to', f.to);
	if (f.scoreMin !== null) params.set('score_min', String(f.scoreMin));
	if (f.scoreMax !== null) params.set('score_max', String(f.scoreMax));
	if (withFlag && f.flag) params.set('flag', f.flag);
	return params;
}

/** Serialize for the URL, omitting defaults so URLs stay short and canonical. */
export function buildQuery(f: TrafficFilters): string {
	const params = filterParams(f, true);
	if (f.sort !== DEFAULT_FILTERS.sort) params.set('sort', f.sort);
	if (f.dir !== DEFAULT_FILTERS.dir) params.set('dir', f.dir);
	return params.toString();
}

/** True when any filter (not just sort) is set. */
export function hasFilters(f: TrafficFilters): boolean {
	return buildQuery({ ...f, sort: DEFAULT_FILTERS.sort, dir: DEFAULT_FILTERS.dir }) !== '';
}

/**
 * The GET /api/v1/traffic query for one page. Flags are browser-local, so
 * they never reach the server; client-only sorts ask for the default order.
 */
export function apiQuery(
	f: TrafficFilters,
	range: string,
	opts: { cursor?: string | null; limit?: number } = {}
): string {
	const params = filterParams(f, false);
	params.set('range', range);
	if (SERVER_SORTS.includes(f.sort) && (f.sort !== 'ts' || f.dir !== 'desc')) {
		params.set('sort', f.sort);
		params.set('dir', f.dir);
	}
	if (opts.cursor) params.set('cursor', opts.cursor);
	if (opts.limit) params.set('limit', String(opts.limit));
	return params.toString();
}

function routeMatches(pattern: string, route: string): boolean {
	if (route === pattern) return true;
	return pattern.endsWith('*') && route.startsWith(pattern.slice(0, -1));
}

/**
 * Client-side filtering with the server's semantics (used for the offline
 * mock and for flags). `flagOf` resolves a request id to its flag id (or
 * null) — injected so this module stays DOM-free.
 */
export function applyFilters(
	rows: TrafficEntry[],
	f: TrafficFilters,
	flagOf: (id: string) => string | null = () => null
): TrafficEntry[] {
	const q = f.q.trim().toLowerCase();
	const from = f.from ? Date.parse(f.from) : -Infinity;
	const to = f.to ? Date.parse(f.to) : Infinity;
	return rows.filter((r) => {
		if (f.family && r.family.toLowerCase() !== f.family.toLowerCase()) return false;
		if (f.cls.length && !f.cls.includes(r.verdict)) return false;
		if (f.verdict && r.action !== f.verdict) return false;
		if (f.route && !routeMatches(f.route, r.route)) return false;
		if (f.country && r.country.toUpperCase() !== f.country.toUpperCase()) return false;
		if (f.asn && normAsn(r.asn) !== f.asn) return false;
		const ts = Date.parse(r.ts);
		if (ts < from || ts >= to) return false;
		const score = Math.round(r.score * 100);
		if (f.scoreMin !== null && score < f.scoreMin) return false;
		if (f.scoreMax !== null && f.scoreMax < 100 && score >= f.scoreMax) return false;
		if (f.flag) {
			const flag = flagOf(r.id);
			if (f.flag === 'any' && flag === null) return false;
			if (f.flag === 'none' && flag !== null) return false;
			if (f.flag !== 'any' && f.flag !== 'none' && flag !== f.flag) return false;
		}
		if (
			q &&
			!r.route.toLowerCase().includes(q) &&
			!r.asn.toLowerCase().includes(q) &&
			!r.family.toLowerCase().includes(q)
		)
			return false;
		return true;
	});
}

export function sortRows(rows: TrafficEntry[], sort: SortKey, dir: 'asc' | 'desc'): TrafficEntry[] {
	const sign = dir === 'asc' ? 1 : -1;
	return rows.slice().sort((a, b) => {
		let cmp: number;
		switch (sort) {
			case 'ts':
				cmp = Date.parse(a.ts) - Date.parse(b.ts);
				break;
			case 'score':
				cmp = a.score - b.score;
				break;
			default:
				cmp = String(a[sort]).localeCompare(String(b[sort]));
		}
		// stable, deterministic tiebreak
		return sign * (cmp || a.id.localeCompare(b.id));
	});
}

/** Append a page of rows, dropping ids already shown (cursor pages never overlap,
 *  but a refetch racing "Load more" must not duplicate rows). */
export function appendPage(rows: TrafficEntry[], next: TrafficEntry[]): TrafficEntry[] {
	const seen = new Set(rows.map((r) => r.id));
	return [...rows, ...next.filter((r) => !seen.has(r.id))];
}

/* ------------------------------------------------------------------ */
/* Drill-down: chart element → Traffic filters                         */
/* ------------------------------------------------------------------ */

/** [from, to) of bucket `i` of a series of bucket starts (ISO strings). */
export function bucketWindow(
	starts: string[],
	i: number,
	fallbackStepMs = 3600_000
): { from: string; to: string } {
	const start = Date.parse(starts[i]);
	let step = fallbackStepMs;
	if (i + 1 < starts.length) step = Date.parse(starts[i + 1]) - start;
	else if (i > 0) step = start - Date.parse(starts[i - 1]);
	return { from: new Date(start).toISOString(), to: new Date(start + step).toISOString() };
}

/** The /traffic URL showing exactly `patch` (all other filters default). */
export function drillHref(patch: Partial<TrafficFilters>): string {
	const qs = buildQuery({ ...DEFAULT_FILTERS, ...patch });
	return qs ? `/traffic?${qs}` : '/traffic';
}

/** StackedBar (classification over time): a column, or one class segment of it. */
export function drillStackedBar(points: UsagePoint[], i: number, verdict: Verdict | null): string {
	const win = bucketWindow(
		points.map((p) => p.ts),
		i
	);
	return drillHref({ ...win, cls: verdict ? [verdict] : [] });
}

/** Overview "verification of automated traffic" line: a bucket, or one series point. */
export const VERIFICATION_CLASSES: Record<string, Verdict[]> = {
	verified: ['verified_search', 'verified_ai_crawler'],
	unverified: ['unverified_automation', 'unknown']
};

export function drillVerification(points: UsagePoint[], i: number, key: string | null): string {
	const win = bucketWindow(
		points.map((p) => p.ts),
		i
	);
	const cls = key
		? (VERIFICATION_CLASSES[key] ?? [])
		: ['verified_search', 'verified_ai_crawler', 'unverified_automation', 'unknown'];
	return drillHref({ ...win, cls: cls as Verdict[] });
}

/** Histogram (score distribution): one bin → score range. */
export function drillScoreBin(bin: Pick<ScoreBucket, 'from' | 'to'>): string {
	return drillHref({ scoreMin: bin.from, scoreMax: bin.to });
}

/** MiniStack (route classification): the route, or one class of it. */
export function drillRouteClass(route: string, verdict: Verdict | null): string {
	return drillHref({ route, cls: verdict ? [verdict] : [] });
}

/** Per-family line chart (AI visibility): a bucket, or one family's point. */
export function drillFamilyPoint(
	buckets: string[],
	i: number,
	family: string | null,
	fallbackStepMs?: number
): string {
	const win = buckets[i] ? bucketWindow(buckets, i, fallbackStepMs) : { from: '', to: '' };
	return drillHref({ ...win, family: family ?? '' });
}

/* ------------------------------------------------------------------ */
/* Presentation helpers                                                */
/* ------------------------------------------------------------------ */

export interface FilterChip {
	key: 'cls' | 'asn' | 'window' | 'score';
	label: string;
	/** the patch that removes this chip's filter */
	clear: Partial<TrafficFilters>;
}

function utcMinute(iso: string): string {
	const d = new Date(Date.parse(iso));
	return Number.isNaN(d.getTime()) ? iso : d.toISOString().slice(0, 16).replace('T', ' ');
}

/** Removable chips for the filters that have no dropdown (mostly drill-downs). */
export function filterChips(
	f: TrafficFilters,
	classLabel: (v: Verdict) => string = (v) => v
): FilterChip[] {
	const chips: FilterChip[] = [];
	if (f.cls.length) {
		chips.push({
			key: 'cls',
			label: t('traffic.chipClass', { list: f.cls.map(classLabel).join(' + ') }),
			clear: { cls: [] }
		});
	}
	if (f.asn)
		chips.push({ key: 'asn', label: t('traffic.chipAsn', { asn: f.asn }), clear: { asn: '' } });
	if (f.from || f.to) {
		const from = f.from ? utcMinute(f.from) : t('traffic.rangeStart');
		let to = f.to ? utcMinute(f.to) : t('traffic.now');
		if (f.from && f.to && from.slice(0, 10) === to.slice(0, 10)) to = to.slice(11);
		chips.push({ key: 'window', label: `${from} – ${to} UTC`, clear: { from: '', to: '' } });
	}
	if (f.scoreMin !== null || f.scoreMax !== null) {
		const lo = f.scoreMin ?? 0;
		const hi = f.scoreMax ?? 100;
		chips.push({
			key: 'score',
			label: t('traffic.chipScore', { lo: fmtDec2(lo / 100), hi: fmtDec2(hi / 100) }),
			clear: { scoreMin: null, scoreMax: null }
		});
	}
	return chips;
}

/** "~12,400 matching requests" (sample-weighted, hence approximate). */
export function totalLine(total: number): string {
	return t('traffic.matching', { count: total, n: Math.round(total) });
}

/** Two fixed decimals in the UI locale (0.60 / 0,60). */
function fmtDec2(n: number): string {
	return new Intl.NumberFormat(intlTag(), {
		minimumFractionDigits: 2,
		maximumFractionDigits: 2
	}).format(n);
}
