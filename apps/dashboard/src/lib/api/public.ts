/**
 * The website's public control-plane calls (apps/control …/api/public.py):
 * Scraper Radar and the agency inquiry. No session, no cookies, no mock
 * fallback — without a control plane the page says the tool is unavailable
 * instead of inventing a result. `env` is read inside the functions only,
 * because these pages are prerendered and dynamic env does not exist then.
 */
import { env } from '$env/dynamic/public';

const TIMEOUT_MS = 20_000;

export type RadarStatus = 'allowed' | 'blocked' | 'partial';
export type FileStatus = 'ok' | 'missing' | 'not_text' | 'too_large' | 'unreachable' | 'error';

export interface RadarEntry {
	id: string;
	slug: string;
	name: string;
	operator: string;
	purpose: 'training' | 'search' | 'agent' | null;
	token: string;
	verify: string[];
	status: RadarStatus;
	mentioned: boolean;
}

export interface RadarResult {
	domain: string;
	checked_at: string;
	catalog_version: string;
	cached: boolean;
	robots: { status: FileStatus; url: string; http_status: number | null; groups: number };
	llms: { status: FileStatus; url: string; http_status: number | null };
	families: RadarEntry[];
	search_engines: RadarEntry[];
	summary: {
		allowed: number;
		blocked: number;
		partial: number;
		not_mentioned: number;
		wildcard: RadarStatus;
		search_blocked: number;
	};
}

export type RadarErrorCode =
	'invalid' | 'not_public' | 'unresolvable' | 'rate' | 'unavailable' | 'generic';

export type Outcome<T> =
	{ ok: true; value: T } | { ok: false; code: RadarErrorCode; reason?: string };

export function publicBase(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

/** The UI's error code for a refused scan. */
export function radarErrorCode(status: number, body: unknown): RadarErrorCode {
	if (status === 429) return 'rate';
	if (status === 503) return 'unavailable';
	const code = (body as { detail?: { code?: unknown } } | null)?.detail?.code;
	if (code === 'invalid' || code === 'not_public' || code === 'unresolvable') return code;
	return 'generic';
}

export async function fetchRadar(
	domain: string,
	fetchFn: typeof fetch = fetch,
	base: string = publicBase()
): Promise<Outcome<RadarResult>> {
	base = base.replace(/\/$/, '');
	if (!base) return { ok: false, code: 'unavailable' };
	let res: Response;
	try {
		res = await fetchFn(`${base}/public/radar?domain=${encodeURIComponent(domain)}`, {
			credentials: 'omit',
			signal: AbortSignal.timeout(TIMEOUT_MS),
			headers: { accept: 'application/json' }
		});
	} catch {
		return { ok: false, code: 'unavailable' };
	}
	const body = await res.json().catch(() => null);
	if (!res.ok) return { ok: false, code: radarErrorCode(res.status, body) };
	return { ok: true, value: body as RadarResult };
}

export interface Inquiry {
	email: string;
	company: string;
	sites: number | null;
	message: string;
	website: string;
}

export async function sendInquiry(
	inquiry: Inquiry,
	fetchFn: typeof fetch = fetch,
	base: string = publicBase()
): Promise<Outcome<true>> {
	base = base.replace(/\/$/, '');
	if (!base) return { ok: false, code: 'unavailable' };
	try {
		const res = await fetchFn(`${base}/public/agency-inquiry`, {
			method: 'POST',
			credentials: 'omit',
			signal: AbortSignal.timeout(TIMEOUT_MS),
			headers: { 'content-type': 'application/json', accept: 'application/json' },
			body: JSON.stringify(inquiry)
		});
		if (res.status === 429) return { ok: false, code: 'rate' };
		if (!res.ok) return { ok: false, code: 'generic', reason: `HTTP ${res.status}` };
		return { ok: true, value: true };
	} catch {
		return { ok: false, code: 'unavailable' };
	}
}

/** The domain a shared result URL carries (`/radar?d=example.com`), cleaned for the input. */
export function domainFromQuery(search: string): string {
	const d = new URLSearchParams(search).get('d') ?? '';
	return d.trim().slice(0, 253);
}

/** Highlights for the verdict card: the best-known crawlers first, in this order. */
export const HIGHLIGHT_SLUGS = ['gptbot', 'claudebot', 'google-extended', 'perplexitybot', 'ccbot'];

export function highlights(result: RadarResult): RadarEntry[] {
	return HIGHLIGHT_SLUGS.map((s) => result.families.find((f) => f.slug === s)).filter(
		(f): f is RadarEntry => Boolean(f && f.mentioned)
	);
}
