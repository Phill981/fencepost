<script lang="ts">
	import { env } from '$env/dynamic/public';
	import { onMount } from 'svelte';
	import {
		DEGRADED_MS,
		REFRESH_MS,
		STATE_LABEL,
		classify,
		controlUptime,
		derivePipeline,
		formatDuration,
		normalizeBase,
		probe,
		type HealthState,
		type PipelineStatus,
		type ProbeResult
	} from '$lib/status/health';
	import { INCIDENTS } from '$lib/status/incidents';

	// Same source as the API client (src/lib/api/index.ts): $env/dynamic/public,
	// baked in at build time for the static SPA.
	const controlBase = normalizeBase(env.PUBLIC_CONTROL_URL);
	const decideBase = normalizeBase(env.PUBLIC_DECIDE_URL);

	const UNMONITORED = 'Unknown — not monitored from this deployment';

	let decide = $state<ProbeResult | null>(null);
	let control = $state<ProbeResult | null>(null);
	let metricsText = $state<string | null>(null);
	let metricsStatus = $state<number | undefined>(undefined);
	let lastChecked = $state<Date | null>(null);
	let checking = $state(false);

	const pipeline = $derived<PipelineStatus>(
		controlBase ? derivePipeline(metricsText) : { state: 'unknown', detail: UNMONITORED }
	);
	const uptime = $derived(controlUptime(metricsText));

	async function refresh() {
		if (checking) return;
		checking = true;
		const [d, c, m] = await Promise.all([
			probe(decideBase),
			probe(controlBase),
			probe(controlBase, '/metrics')
		]);
		decide = d;
		control = c;
		metricsStatus = m.status;
		metricsText =
			m.status !== undefined && m.status >= 200 && m.status < 300 ? (m.body ?? null) : null;
		lastChecked = new Date();
		checking = false;
	}

	onMount(() => {
		let timer: ReturnType<typeof setInterval> | undefined;
		const start = () => {
			clearInterval(timer);
			timer = setInterval(refresh, REFRESH_MS);
		};
		const onVisibility = () => {
			if (document.hidden) {
				clearInterval(timer);
				timer = undefined;
			} else {
				refresh();
				start();
			}
		};
		refresh();
		if (!document.hidden) start();
		document.addEventListener('visibilitychange', onVisibility);
		return () => {
			clearInterval(timer);
			document.removeEventListener('visibilitychange', onVisibility);
		};
	});

	function detailFor(r: ProbeResult | null, state: HealthState): string {
		if (!r) return 'Checking…';
		if (!r.url) return UNMONITORED;
		if (r.error === 'timeout') return 'No answer from the health check within 5 s.';
		if (r.error === 'network')
			return 'Unknown — the health endpoint could not be reached from this browser (network or CORS).';
		if (state === 'down') return `Health check answered HTTP ${r.status}.`;
		if (state === 'degraded') return `Health check is slower than ${DEGRADED_MS / 1000} s.`;
		return 'Health check passing.';
	}

	const BADGE: Record<HealthState, string> = {
		ok: 'badge-allow',
		degraded: 'badge-warn',
		down: 'badge-block',
		unknown: ''
	};

	// "No recent events" is not a fault (a quiet hour looks the same), so it
	// never colours the summary — only the two health checks do.
	const PIPELINE_LABEL = {
		receiving: 'Receiving events',
		idle: 'No recent events',
		unknown: 'Unknown'
	};
	const PIPELINE_BADGE = { receiving: 'badge-allow', idle: 'badge-ink', unknown: '' };

	const components = $derived.by(() => {
		const ds = decide ? classify(decide) : 'unknown';
		const cs = control ? classify(control) : 'unknown';
		let pipelineDetail = pipeline.detail;
		if (controlBase && metricsText === null && metricsStatus === 401)
			pipelineDetail = 'Unknown — control-plane metrics require a token.';
		return [
			{
				name: 'Decision API',
				note: 'POST /v1/decide — the hot path your SDK calls',
				state: ds,
				label: STATE_LABEL[ds],
				badge: BADGE[ds],
				detail: detailFor(decide, ds),
				latency: decide?.latencyMs
			},
			{
				name: 'Control plane',
				note: 'dashboard, management API, policy sync',
				state: cs,
				label: STATE_LABEL[cs],
				badge: BADGE[cs],
				detail: detailFor(control, cs),
				latency: control?.latencyMs
			},
			{
				name: 'Event pipeline',
				note: 'events stored in the last hour',
				state: null,
				label: PIPELINE_LABEL[pipeline.state],
				badge: PIPELINE_BADGE[pipeline.state],
				detail:
					pipeline.state === 'receiving'
						? `Receiving events — ${pipeline.eventsLastHour?.toLocaleString('en')} in the last hour.`
						: pipelineDetail,
				latency: undefined
			}
		];
	});

	const overall = $derived.by(() => {
		const states = components.flatMap((c) => (c.state ? [c.state] : []));
		if (states.every((s) => s === 'unknown')) return { tone: 'unknown', text: 'Status unknown' };
		if (states.includes('down')) return { tone: 'down', text: 'Some components are down' };
		if (states.includes('degraded'))
			return { tone: 'degraded', text: 'Some components are degraded' };
		if (states.includes('unknown'))
			return { tone: 'unknown', text: 'Monitored components operational' };
		return { tone: 'ok', text: 'All monitored components operational' };
	});

	function fmtTime(d: Date | null): string {
		return d ? d.toLocaleTimeString('en-GB', { hour12: false }) : '—';
	}
	function fmtDate(iso: string): string {
		return new Date(iso).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
	}
</script>

<svelte:head>
	<title>Status — Fencepost</title>
	<meta
		name="description"
		content="Live health of the Fencepost decision API, control plane and event pipeline, checked from your browser."
	/>
</svelte:head>

<main class="wrap">
	<header class="head">
		<h1>System status</h1>
		<p class="sub">
			Checked live from your browser every 30 seconds while this tab is visible. Nothing here is
			cached or assumed: a component we cannot check is shown as unknown.
		</p>
	</header>

	<section class="panel summary tone-{overall.tone}" aria-live="polite">
		<span class="dot" aria-hidden="true"></span>
		<span class="summary-text">{overall.text}</span>
		<span class="muted checked mono">
			{checking ? 'Checking…' : `Last checked ${fmtTime(lastChecked)}`}
		</span>
		<button type="button" class="btn" onclick={refresh} disabled={checking}>Check now</button>
	</section>

	<section aria-label="Components">
		<table class="data components">
			<thead>
				<tr>
					<th>Component</th>
					<th>Status</th>
					<th>Detail</th>
					<th class="num">Health call</th>
				</tr>
			</thead>
			<tbody>
				{#each components as c (c.name)}
					<tr>
						<td>
							<span class="c-name">{c.name}</span>
							<span class="muted c-note">{c.note}</span>
						</td>
						<td><span class="badge {c.badge}">{c.label}</span></td>
						<td class="detail">{c.detail}</td>
						<td class="num">{c.latency !== undefined ? `${c.latency} ms` : '—'}</td>
					</tr>
				{/each}
			</tbody>
		</table>
		{#if uptime !== undefined}
			<p class="muted foot-note">
				Control-plane process up for <span class="mono">{formatDuration(uptime)}</span> (from
				<span class="mono">/metrics</span>; this is process uptime, not an availability figure).
			</p>
		{/if}
	</section>

	<section class="incidents" aria-labelledby="incidents-h">
		<h2 id="incidents-h">Incidents</h2>
		{#if INCIDENTS.length === 0}
			<p class="panel empty">No incidents reported.</p>
		{:else}
			{#each INCIDENTS as inc (inc.id)}
				<article class="panel incident">
					<header>
						<h3>{inc.title}</h3>
						<span class="badge {inc.resolvedAt ? 'badge-allow' : 'badge-warn'}"
							>{inc.resolvedAt ? 'Resolved' : 'Ongoing'}</span
						>
					</header>
					<p class="muted mono">
						{fmtDate(inc.startedAt)}{inc.resolvedAt ? ` – ${fmtDate(inc.resolvedAt)}` : ''} · {inc.impact}
						· {inc.components.join(', ')}
					</p>
					<ul>
						{#each inc.updates as u (u.at)}
							<li><span class="mono muted">{fmtDate(u.at)}</span> {u.text}</li>
						{/each}
					</ul>
				</article>
			{/each}
		{/if}
	</section>

	<section class="about" aria-labelledby="about-h">
		<h2 id="about-h">How this page works</h2>
		<ul>
			<li>
				<strong>Decision API</strong> — <span class="mono">GET /healthz</span> on
				<span class="mono">PUBLIC_DECIDE_URL</span>{decideBase ? '' : ' (not set)'}.
			</li>
			<li>
				<strong>Control plane</strong> — <span class="mono">GET /healthz</span> on
				<span class="mono">PUBLIC_CONTROL_URL</span>{controlBase ? '' : ' (not set)'}.
			</li>
			<li>
				<strong>Event pipeline</strong> — <span class="mono">fencepost_events_ingested_total</span>
				from the control plane’s <span class="mono">/metrics</span> (events stored in the last hour).
			</li>
			<li>
				Operational below {DEGRADED_MS / 1000} s, degraded above, down on an error status or no answer
				within 5 s.
			</li>
		</ul>
	</section>
</main>

<style>
	.wrap {
		max-width: 1040px;
		margin: 0 auto;
		padding-left: var(--gutter);
		padding-right: var(--gutter);
	}
	.head {
		padding: 48px 0 24px;
	}
	h1 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.01em;
		margin: 0 0 10px;
	}
	.sub {
		margin: 0;
		max-width: 64ch;
		color: var(--ink-2);
		line-height: 1.55;
	}
	h2 {
		margin: 32px 0 10px;
		font-size: var(--text-lg);
		font-weight: 600;
	}
	.summary {
		display: flex;
		align-items: center;
		gap: 12px;
		padding: 14px 16px;
		margin-bottom: 16px;
	}
	.dot {
		width: 10px;
		height: 10px;
		border-radius: 2px;
		background: var(--ink-2);
	}
	.tone-ok .dot {
		background: var(--accent);
	}
	.tone-degraded .dot {
		background: var(--warn);
	}
	.tone-down .dot {
		background: var(--block);
	}
	.summary-text {
		font-weight: 600;
	}
	.checked {
		margin-left: auto;
	}
	.components {
		border: 1px solid var(--rule);
		background: var(--bg-inset);
	}
	.components td {
		height: auto;
		padding-top: 10px;
		padding-bottom: 10px;
		vertical-align: top;
	}
	.c-name {
		display: block;
		font-weight: 500;
	}
	.c-note {
		display: block;
		margin-top: 2px;
	}
	.detail {
		white-space: normal;
		color: var(--ink-2);
		font-size: var(--text-sm);
	}
	.foot-note {
		margin: 8px 0 0;
	}
	.empty {
		margin: 0;
		padding: 16px;
		color: var(--ink-2);
	}
	.incident {
		padding: 14px 16px;
		margin-bottom: 10px;
	}
	.incident header {
		display: flex;
		align-items: center;
		gap: 10px;
	}
	.incident h3 {
		margin: 0;
		font-size: var(--text-md);
		font-weight: 600;
	}
	.incident p {
		margin: 4px 0 8px;
	}
	.incident ul,
	.about ul {
		margin: 0;
		padding-left: 18px;
		list-style: disc;
		line-height: 1.6;
	}
	.about ul {
		color: var(--ink-2);
		font-size: var(--text-sm);
	}
</style>
