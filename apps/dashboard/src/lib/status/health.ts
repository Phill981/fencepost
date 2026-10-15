/**
 * Status-page health checks. Everything here is pure except `probe` and
 * `fetchMetrics`, which take an injectable fetch so they are testable too.
 *
 * Honesty rules: an unset URL, or a failure we cannot tell apart from a
 * browser/CORS restriction, is "unknown" — never green and never red.
 */

export type HealthState = 'ok' | 'degraded' | 'down' | 'unknown';

/** Latency above this makes an otherwise healthy check "degraded". */
export const DEGRADED_MS = 1000;
/** A health call slower than this is abandoned and counts as down. */
export const TIMEOUT_MS = 5000;
export const REFRESH_MS = 30_000;

export interface ProbeResult {
	/** Base URL that was probed; null when not configured. */
	url: string | null;
	/** HTTP status, when a response arrived. */
	status?: number;
	/** Round-trip time of the call, when it completed or timed out. */
	latencyMs?: number;
	/** 'network': fetch rejected (offline, DNS, CORS). 'timeout': no answer within TIMEOUT_MS. */
	error?: 'network' | 'timeout';
	checkedAt?: Date;
}

export function classify(r: ProbeResult): HealthState {
	if (!r.url) return 'unknown';
	if (r.error === 'timeout') return 'down';
	if (r.error === 'network' || r.status === undefined) return 'unknown';
	if (r.status < 200 || r.status >= 300) return 'down';
	if ((r.latencyMs ?? 0) > DEGRADED_MS) return 'degraded';
	return 'ok';
}

export function normalizeBase(url: string | undefined | null): string | null {
	const u = (url ?? '').trim().replace(/\/+$/, '');
	return u || null;
}

type Fetch = typeof fetch;

/** GET `${base}${path}` once, timing it. Never throws. */
export async function probe(
	base: string | null,
	path = '/healthz',
	fetchFn: Fetch = fetch,
	now: () => number = () => performance.now()
): Promise<ProbeResult & { body?: string }> {
	if (!base) return { url: null, checkedAt: new Date() };
	const started = now();
	try {
		const res = await fetchFn(`${base}${path}`, {
			signal: AbortSignal.timeout(TIMEOUT_MS),
			cache: 'no-store',
			headers: { accept: path === '/metrics' ? 'text/plain' : 'application/json' }
		});
		const body = res.ok ? await res.text() : undefined;
		return {
			url: base,
			status: res.status,
			latencyMs: Math.round(now() - started),
			checkedAt: new Date(),
			body
		};
	} catch (e) {
		const timedOut = e instanceof DOMException && e.name === 'TimeoutError';
		return {
			url: base,
			error: timedOut ? 'timeout' : 'network',
			latencyMs: timedOut ? Math.round(now() - started) : undefined,
			checkedAt: new Date()
		};
	}
}

/** Prometheus exposition text → metric name (with labels, as written) → value. */
export function parseMetrics(text: string): Map<string, number> {
	const out = new Map<string, number>();
	for (const raw of text.split('\n')) {
		const line = raw.trim();
		if (!line || line.startsWith('#')) continue;
		const m = /^([a-zA-Z_:][\w:]*(?:\{[^}]*\})?)\s+(\S+)/.exec(line);
		if (!m) continue;
		const v = Number(m[2]);
		if (Number.isFinite(v)) out.set(m[1], v);
	}
	return out;
}

export type PipelineState = 'receiving' | 'idle' | 'unknown';

export interface PipelineStatus {
	state: PipelineState;
	/** Events stored in the last hour, when the control plane reports it. */
	eventsLastHour?: number;
	detail: string;
}

/**
 * Event pipeline from control-plane metrics. `fencepost_events_ingested_total`
 * is a last-hour gauge, omitted (not zero) when ClickHouse is absent — so a
 * missing metric means "unknown", not "no events".
 */
export function derivePipeline(metricsText: string | null): PipelineStatus {
	if (metricsText === null) {
		return { state: 'unknown', detail: 'Control-plane metrics are not available.' };
	}
	const v = parseMetrics(metricsText).get('fencepost_events_ingested_total');
	if (v === undefined) {
		return {
			state: 'unknown',
			detail: 'The control plane does not report event ingestion (no analytics store configured).'
		};
	}
	if (v > 0) {
		return { state: 'receiving', eventsLastHour: v, detail: 'Receiving events.' };
	}
	return { state: 'idle', eventsLastHour: 0, detail: 'No recent events in the last hour.' };
}

/** Control-plane process uptime in seconds, if reported. */
export function controlUptime(metricsText: string | null): number | undefined {
	if (metricsText === null) return undefined;
	return parseMetrics(metricsText).get('fencepost_control_uptime_seconds');
}

export function formatDuration(seconds: number): string {
	const s = Math.max(0, Math.floor(seconds));
	const d = Math.floor(s / 86400);
	const h = Math.floor((s % 86400) / 3600);
	const m = Math.floor((s % 3600) / 60);
	if (d > 0) return `${d}d ${h}h`;
	if (h > 0) return `${h}h ${m}m`;
	if (m > 0) return `${m}m`;
	return `${s}s`;
}

export const STATE_LABEL: Record<HealthState, string> = {
	ok: 'Operational',
	degraded: 'Degraded',
	down: 'Down',
	unknown: 'Unknown'
};
