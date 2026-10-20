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
	import { t } from '$lib/i18n';
	import { fmtClock, fmtDateTime, fmtInt } from '$lib/utils/format';

	// Same source as the API client (src/lib/api/index.ts): $env/dynamic/public,
	// baked in at build time for the static SPA.
	const controlBase = normalizeBase(env.PUBLIC_CONTROL_URL);
	const decideBase = normalizeBase(env.PUBLIC_DECIDE_URL);

	const unmonitored = () => t('status.unmonitored');

	let decide = $state<ProbeResult | null>(null);
	let control = $state<ProbeResult | null>(null);
	let metricsText = $state<string | null>(null);
	let metricsStatus = $state<number | undefined>(undefined);
	let lastChecked = $state<Date | null>(null);
	let checking = $state(false);

	const pipeline = $derived<PipelineStatus>(
		controlBase ? derivePipeline(metricsText) : { state: 'unknown', detail: unmonitored() }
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
		if (!r) return t('status.checking');
		if (!r.url) return unmonitored();
		if (r.error === 'timeout') return t('status.timeout');
		if (r.error === 'network') return t('status.network');
		if (state === 'down') return t('status.httpDown', { status: String(r.status) });
		if (state === 'degraded') return t('status.slow', { s: DEGRADED_MS / 1000 });
		return t('status.passing');
	}

	const BADGE: Record<HealthState, string> = {
		ok: 'badge-allow',
		degraded: 'badge-warn',
		down: 'badge-block',
		unknown: ''
	};

	// "No recent events" is not a fault (a quiet hour looks the same), so it
	// never colours the summary — only the two health checks do.
	const PIPELINE_LABEL = $derived({
		receiving: t('status.receiving'),
		idle: t('status.idle'),
		unknown: t('status.unknown')
	});
	const PIPELINE_BADGE = { receiving: 'badge-allow', idle: 'badge-ink', unknown: '' };

	const components = $derived.by(() => {
		const ds = decide ? classify(decide) : 'unknown';
		const cs = control ? classify(control) : 'unknown';
		let pipelineDetail = pipeline.detail;
		if (controlBase && metricsText === null && metricsStatus === 401)
			pipelineDetail = t('status.metricsToken');
		return [
			{
				id: 'decide',
				name: t('status.decide'),
				note: t('status.decideNote'),
				state: ds,
				label: STATE_LABEL[ds],
				badge: BADGE[ds],
				detail: detailFor(decide, ds),
				latency: decide?.latencyMs
			},
			{
				id: 'control',
				name: t('status.control'),
				note: t('status.controlNote'),
				state: cs,
				label: STATE_LABEL[cs],
				badge: BADGE[cs],
				detail: detailFor(control, cs),
				latency: control?.latencyMs
			},
			{
				id: 'pipeline',
				name: t('status.pipeline'),
				note: t('status.pipelineNote'),
				state: null,
				label: PIPELINE_LABEL[pipeline.state],
				badge: PIPELINE_BADGE[pipeline.state],
				detail:
					pipeline.state === 'receiving'
						? t('status.receivingN', { n: fmtInt(pipeline.eventsLastHour ?? 0) })
						: pipelineDetail,
				latency: undefined
			}
		];
	});

	const overall = $derived.by(() => {
		const states = components.flatMap((c) => (c.state ? [c.state] : []));
		if (states.every((s) => s === 'unknown'))
			return { tone: 'unknown', text: t('status.allUnknown') };
		if (states.includes('down')) return { tone: 'down', text: t('status.someDown') };
		if (states.includes('degraded')) return { tone: 'degraded', text: t('status.someDegraded') };
		if (states.includes('unknown')) return { tone: 'unknown', text: t('status.monitoredOk') };
		return { tone: 'ok', text: t('status.allOk') };
	});

	function fmtTime(d: Date | null): string {
		return d ? fmtClock(d) : '—';
	}
	function fmtDate(iso: string): string {
		return fmtDateTime(iso);
	}
</script>

<svelte:head>
	<title>{t('status.title')}</title>
	<meta name="description" content={t('status.description')} />
</svelte:head>

<main class="wrap" id="main" tabindex="-1">
	<header class="head">
		<h1>{t('status.h1')}</h1>
		<p class="sub">{t('status.sub')}</p>
	</header>

	<section class="panel summary tone-{overall.tone}" aria-live="polite">
		<span class="dot" aria-hidden="true"></span>
		<span class="summary-text">{overall.text}</span>
		<span class="muted checked mono">
			{checking ? t('status.checking') : t('status.lastChecked', { time: fmtTime(lastChecked) })}
		</span>
		<button type="button" class="btn" onclick={refresh} disabled={checking}
			>{t('status.checkNow')}</button
		>
	</section>

	<section aria-label={t('status.components')}>
		<table class="data components">
			<thead>
				<tr>
					<th>{t('status.component')}</th>
					<th>{t('status.status')}</th>
					<th>{t('status.detail')}</th>
					<th class="num">{t('status.healthCall')}</th>
				</tr>
			</thead>
			<tbody>
				{#each components as c (c.id)}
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
				{t('status.uptime1')} <span class="mono">{formatDuration(uptime)}</span>
				{t('status.uptime2')}
				<span class="mono">/metrics</span>{t('status.uptime3')}
			</p>
		{/if}
	</section>

	<section class="incidents" aria-labelledby="incidents-h">
		<h2 id="incidents-h">{t('status.incidents')}</h2>
		{#if INCIDENTS.length === 0}
			<p class="panel empty">{t('status.noIncidents')}</p>
		{:else}
			{#each INCIDENTS as inc (inc.id)}
				<article class="panel incident">
					<header>
						<h3>{inc.title}</h3>
						<span class="badge {inc.resolvedAt ? 'badge-allow' : 'badge-warn'}"
							>{inc.resolvedAt ? t('status.resolved') : t('status.ongoing')}</span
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
		<h2 id="about-h">{t('status.how')}</h2>
		<ul>
			<li>
				<strong>{t('status.decide')}</strong> — <span class="mono">GET /healthz</span>
				{t('status.on')}
				<span class="mono">PUBLIC_DECIDE_URL</span>{decideBase ? '' : t('status.notSet')}.
			</li>
			<li>
				<strong>{t('status.control')}</strong> — <span class="mono">GET /healthz</span>
				{t('status.on')}
				<span class="mono">PUBLIC_CONTROL_URL</span>{controlBase ? '' : t('status.notSet')}.
			</li>
			<li>
				<strong>{t('status.pipeline')}</strong> —
				<span class="mono">fencepost_events_ingested_total</span>
				{t('status.pipelineHow1')} <span class="mono">/metrics</span>
				{t('status.pipelineHow2')}
			</li>
			<li>{t('status.thresholds', { s: DEGRADED_MS / 1000 })}</li>
		</ul>
	</section>
</main>

<style>
	.wrap {
		max-width: 1120px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
		padding-bottom: 96px;
	}
	.head {
		padding: 80px 0 36px;
	}
	h1 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.1;
		margin: 0 0 14px;
	}
	.sub {
		margin: 0;
		max-width: 60ch;
		font-size: var(--text-lg);
		color: var(--ink-2);
		line-height: 1.55;
	}
	h2 {
		margin: 48px 0 16px;
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.015em;
	}
	.summary {
		display: flex;
		align-items: center;
		gap: 14px;
		padding: 20px 24px;
		margin-bottom: 20px;
	}
	.dot {
		width: 12px;
		height: 12px;
		border-radius: 50%;
		background: var(--ink-2);
		box-shadow: 0 0 0 4px color-mix(in srgb, currentColor 15%, transparent);
	}
	.tone-ok .dot {
		background: var(--accent);
		color: var(--accent);
	}
	.tone-degraded .dot {
		background: var(--warn);
		color: var(--warn);
	}
	.tone-down .dot {
		background: var(--block);
		color: var(--block);
	}
	.summary-text {
		font-weight: 600;
		font-size: var(--text-md);
	}
	.checked {
		margin-left: auto;
	}
	.components {
		border: 1px solid var(--border);
		border-radius: var(--radius-lg);
		background: var(--surface);
		box-shadow: var(--shadow-sm);
		overflow: hidden;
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
		padding: 18px 22px;
		margin-bottom: 12px;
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
