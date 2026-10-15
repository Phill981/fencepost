/**
 * Server-side filtered, cursor-paged Traffic listing: `GET /api/v1/traffic`.
 *
 * The control plane applies every filter in SQL and returns
 * `{ rows, nextCursor, totalApprox }` (`totalApprox` is the sample-weighted
 * number of matching requests, not the number of rows loaded). Without a
 * control plane (or when it fails) the deterministic mock rows are filtered
 * and paged locally with the same semantics, so the screen always works.
 */
import { env } from '$env/dynamic/public';
import type { TimeRange, TrafficEntry } from '../types';
import { applyFilters, apiQuery, sortRows, SERVER_SORTS } from '../utils/trafficFilters';
import type { TrafficFilters } from '../utils/trafficFilters';
import { getTraffic } from './mock';
import { withSite } from './site';

export const PAGE_SIZE = 100;
const TIMEOUT_MS = 4000;

export interface TrafficPage {
	rows: TrafficEntry[];
	nextCursor: string | null;
	totalApprox: number;
	demo?: boolean;
}

/** Older control planes answered a bare array of the latest rows. */
export function normalizePage(body: unknown): TrafficPage {
	if (Array.isArray(body)) {
		return { rows: body as TrafficEntry[], nextCursor: null, totalApprox: body.length };
	}
	const b = (body ?? {}) as Partial<TrafficPage>;
	return {
		rows: Array.isArray(b.rows) ? b.rows : [],
		nextCursor: typeof b.nextCursor === 'string' && b.nextCursor ? b.nextCursor : null,
		totalApprox: typeof b.totalApprox === 'number' ? b.totalApprox : 0,
		demo: b.demo
	};
}

const MOCK_CURSOR = 'mock:';

/** The offline page: mock rows through the same filters, offset cursor. */
export function mockPage(
	filters: TrafficFilters,
	range: TimeRange,
	cursor: string | null = null,
	limit = PAGE_SIZE
): TrafficPage {
	const sort = SERVER_SORTS.includes(filters.sort) ? filters.sort : 'ts';
	const dir = SERVER_SORTS.includes(filters.sort) ? filters.dir : 'desc';
	const matching = sortRows(applyFilters(getTraffic(range), { ...filters, flag: '' }), sort, dir);
	const offset =
		cursor && cursor.startsWith(MOCK_CURSOR) ? Number(cursor.slice(MOCK_CURSOR.length)) || 0 : 0;
	const rows = matching.slice(offset, offset + limit);
	const next = offset + limit < matching.length ? `${MOCK_CURSOR}${offset + limit}` : null;
	return { rows, nextCursor: next, totalApprox: matching.length, demo: true };
}

export async function fetchTrafficPage(
	filters: TrafficFilters,
	range: TimeRange,
	cursor: string | null = null,
	limit = PAGE_SIZE
): Promise<TrafficPage> {
	const base = (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
	const fallback = () => mockPage(filters, range, cursor, limit);
	if (!base || (cursor && cursor.startsWith(MOCK_CURSOR))) return fallback();
	try {
		const qs = apiQuery(filters, range, { cursor, limit });
		const res = await fetch(`${base}/api/v1${withSite(`/traffic?${qs}`)}`, {
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: { accept: 'application/json' }
		});
		if (!res.ok) throw new Error(`control plane responded ${res.status}`);
		return normalizePage(await res.json());
	} catch {
		return fallback();
	}
}
