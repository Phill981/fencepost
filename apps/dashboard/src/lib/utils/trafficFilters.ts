/**
 * Traffic-screen filter state ↔ URL query params, plus the pure filtering and
 * sorting applied to the sampled rows. Kept DOM-free so it is unit-testable
 * and so overview deep-links (`/traffic?route=/docs/*`) stay stable.
 */
import type { TrafficEntry, Verdict } from '../types';
import { VERDICTS } from '../types';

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

export interface TrafficFilters {
	family: string; // '' = all
	verdict: Verdict | ''; // '' = all
	route: string; // '' = all
	country: string; // '' = all
	/** '' = all, 'any' = any flag, 'none' = unflagged, otherwise a flag id. */
	flag: string;
	q: string; // free text over route + ASN
	sort: SortKey;
	dir: 'asc' | 'desc';
}

export const DEFAULT_FILTERS: TrafficFilters = {
	family: '',
	verdict: '',
	route: '',
	country: '',
	flag: '',
	q: '',
	sort: 'ts',
	dir: 'desc'
};

export function parseFilters(params: URLSearchParams): TrafficFilters {
	const verdict = params.get('verdict') ?? '';
	const sort = params.get('sort') ?? '';
	const dir = params.get('dir') ?? '';
	return {
		family: params.get('family') ?? '',
		verdict: (VERDICTS as string[]).includes(verdict) ? (verdict as Verdict) : '',
		route: params.get('route') ?? '',
		country: params.get('country') ?? '',
		flag: params.get('flag') ?? '',
		q: params.get('q') ?? '',
		sort: (SORT_KEYS as string[]).includes(sort) ? (sort as SortKey) : DEFAULT_FILTERS.sort,
		dir: dir === 'asc' || dir === 'desc' ? dir : DEFAULT_FILTERS.dir
	};
}

/** Serialize, omitting defaults so URLs stay short and canonical. */
export function buildQuery(f: TrafficFilters): string {
	const params = new URLSearchParams();
	if (f.family) params.set('family', f.family);
	if (f.verdict) params.set('verdict', f.verdict);
	if (f.route) params.set('route', f.route);
	if (f.country) params.set('country', f.country);
	if (f.flag) params.set('flag', f.flag);
	if (f.q) params.set('q', f.q);
	if (f.sort !== DEFAULT_FILTERS.sort) params.set('sort', f.sort);
	if (f.dir !== DEFAULT_FILTERS.dir) params.set('dir', f.dir);
	return params.toString();
}

/**
 * `flagOf` resolves a request id to its flag id (or null) — injected so this
 * module stays DOM-free while the flag store lives in localStorage.
 */
export function applyFilters(
	rows: TrafficEntry[],
	f: TrafficFilters,
	flagOf: (id: string) => string | null = () => null
): TrafficEntry[] {
	const q = f.q.trim().toLowerCase();
	return rows.filter((r) => {
		if (f.family && r.family !== f.family) return false;
		if (f.verdict && r.verdict !== f.verdict) return false;
		if (f.route && r.route !== f.route) return false;
		if (f.country && r.country !== f.country) return false;
		if (f.flag) {
			const flag = flagOf(r.id);
			if (f.flag === 'any' && flag === null) return false;
			if (f.flag === 'none' && flag !== null) return false;
			if (f.flag !== 'any' && f.flag !== 'none' && flag !== f.flag) return false;
		}
		if (q && !r.route.toLowerCase().includes(q) && !r.asn.toLowerCase().includes(q)) return false;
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
