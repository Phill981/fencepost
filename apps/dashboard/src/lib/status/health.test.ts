import { describe, expect, it } from 'vitest';
import {
	classify,
	controlUptime,
	derivePipeline,
	formatDuration,
	normalizeBase,
	parseMetrics,
	probe
} from './health';
import { INCIDENTS } from './incidents';

// Shape of apps/control /metrics (api/metrics.py).
const METRICS = `# HELP fencepost_decisions_total Decisions evaluated for a site.
# TYPE fencepost_decisions_total counter
fencepost_decisions_total{site="site_dev",name="Demo"} 12345
# HELP fencepost_blocked_total Requests blocked for a site.
# TYPE fencepost_blocked_total counter
fencepost_blocked_total{site="site_dev",name="Demo"} 321
# HELP fencepost_sites_total Sites configured in this control plane.
# TYPE fencepost_sites_total gauge
fencepost_sites_total 1
# HELP fencepost_events_ingested_total Events stored in the last hour.
# TYPE fencepost_events_ingested_total gauge
fencepost_events_ingested_total 4821
# HELP fencepost_control_uptime_seconds Control-plane process uptime.
# TYPE fencepost_control_uptime_seconds gauge
fencepost_control_uptime_seconds 93784
`;

const URL_ = 'https://control.example';

describe('classify', () => {
	it('is unknown when the URL is unset', () => {
		expect(classify({ url: null })).toBe('unknown');
	});
	it('is ok on a fast 2xx', () => {
		expect(classify({ url: URL_, status: 200, latencyMs: 42 })).toBe('ok');
	});
	it('is degraded when a 2xx takes longer than 1 s', () => {
		expect(classify({ url: URL_, status: 200, latencyMs: 1000 })).toBe('ok');
		expect(classify({ url: URL_, status: 200, latencyMs: 1001 })).toBe('degraded');
	});
	it('is down on an error status or a timeout', () => {
		expect(classify({ url: URL_, status: 503, latencyMs: 20 })).toBe('down');
		expect(classify({ url: URL_, status: 404, latencyMs: 20 })).toBe('down');
		expect(classify({ url: URL_, error: 'timeout', latencyMs: 5000 })).toBe('down');
	});
	it('is unknown (not down) on a network/CORS failure', () => {
		expect(classify({ url: URL_, error: 'network' })).toBe('unknown');
	});
});

describe('probe', () => {
	it('does not fetch when unconfigured', async () => {
		let called = false;
		const r = await probe(null, '/healthz', (async () => {
			called = true;
			return new Response('');
		}) as typeof fetch);
		expect(called).toBe(false);
		expect(classify(r)).toBe('unknown');
	});

	it('times the call and reads the body', async () => {
		const ticks = [100, 1350];
		const r = await probe(
			URL_,
			'/healthz',
			(async (u: string) => {
				expect(u).toBe(`${URL_}/healthz`);
				return new Response('{"ok":true}', { status: 200 });
			}) as typeof fetch,
			() => ticks.shift()!
		);
		expect(r).toMatchObject({ status: 200, latencyMs: 1250, body: '{"ok":true}' });
		expect(classify(r)).toBe('degraded');
	});

	it('maps a rejected fetch to a network error', async () => {
		const r = await probe(URL_, '/healthz', (async () => {
			throw new TypeError('Failed to fetch');
		}) as typeof fetch);
		expect(r.error).toBe('network');
		expect(classify(r)).toBe('unknown');
	});

	it('maps an abort timeout to down', async () => {
		const r = await probe(URL_, '/healthz', (async () => {
			throw new DOMException('signal timed out', 'TimeoutError');
		}) as typeof fetch);
		expect(r.error).toBe('timeout');
		expect(classify(r)).toBe('down');
	});

	it('normalizes base URLs', () => {
		expect(normalizeBase(' https://x.dev/ ')).toBe('https://x.dev');
		expect(normalizeBase('')).toBeNull();
		expect(normalizeBase(undefined)).toBeNull();
	});
});

describe('event pipeline from metrics', () => {
	it('parses exposition text, labels included', () => {
		const m = parseMetrics(METRICS);
		expect(m.get('fencepost_sites_total')).toBe(1);
		expect(m.get('fencepost_decisions_total{site="site_dev",name="Demo"}')).toBe(12345);
	});

	it('is receiving when events were ingested in the last hour', () => {
		expect(derivePipeline(METRICS)).toMatchObject({ state: 'receiving', eventsLastHour: 4821 });
	});

	it('reports no recent events at zero', () => {
		const zero = METRICS.replace(
			'fencepost_events_ingested_total 4821',
			'fencepost_events_ingested_total 0'
		);
		expect(derivePipeline(zero)).toMatchObject({ state: 'idle', eventsLastHour: 0 });
	});

	it('is unknown when the metric is omitted (no ClickHouse) or metrics are unavailable', () => {
		const omitted = METRICS.split('\n')
			.filter((l) => !l.includes('events_ingested'))
			.join('\n');
		expect(derivePipeline(omitted).state).toBe('unknown');
		expect(derivePipeline(null).state).toBe('unknown');
	});

	it('reads process uptime', () => {
		expect(controlUptime(METRICS)).toBe(93784);
		expect(controlUptime(null)).toBeUndefined();
		expect(formatDuration(93784)).toBe('1d 2h');
		expect(formatDuration(59)).toBe('59s');
	});
});

describe('incidents', () => {
	it('is a typed list, currently empty', () => {
		expect(INCIDENTS).toEqual([]);
	});
});
