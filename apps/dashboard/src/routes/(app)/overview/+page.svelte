<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import { goto } from '$app/navigation';
	import { api } from '$lib/api';
	import Badge from '$lib/components/Badge.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import Histogram from '$lib/components/Histogram.svelte';
	import LineChart from '$lib/components/LineChart.svelte';
	import MiniStack from '$lib/components/MiniStack.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import SdkHeartbeat from '$lib/components/install/SdkHeartbeat.svelte';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import StackedBar from '$lib/components/StackedBar.svelte';
	import StatTile from '$lib/components/StatTile.svelte';
	import GeoSection from '$lib/components/metadata/GeoSection.svelte';
	import AsnSection from '$lib/components/metadata/AsnSection.svelte';
	import Ja4Section from '$lib/components/metadata/Ja4Section.svelte';
	import MostScrapedPanel from '$lib/components/report/MostScrapedPanel.svelte';
	import BenchmarksPanel from '$lib/components/benchmarks/BenchmarksPanel.svelte';
	import type { Family, UsagePoint } from '$lib/types';
	import { GROUP_VERDICT, VERDICTS, VERDICT_COLORS } from '$lib/types';
	import { ui } from '$lib/ui.svelte';
	import { fmtDec, fmtNum, fmtPct, shortDate, shortTime } from '$lib/utils/format';
	import { t } from '$lib/i18n';
	import {
		drillRouteClass,
		drillScoreBin,
		drillStackedBar,
		drillVerification
	} from '$lib/utils/trafficFilters';

	const statsP = $derived(api.overviewStats(ui.range));
	const seriesP = $derived(api.classificationSeries(ui.range));
	const routesP = $derived(api.routeBreakdowns(ui.range));
	const scoreP = $derived(api.scoreDistribution(ui.range));
	const mixP = $derived(api.httpMix(ui.range));
	const familiesP = api.families();
	const healthP = api.sdkHealth();
	const statusP = api.sdkStatus();

	/* --- per-bucket series behind the stat-tile sparklines ------------------ */
	const totalOf = (p: UsagePoint) => VERDICTS.reduce((s, v) => s + p.counts[v], 0);
	const automatedOf = (p: UsagePoint) => totalOf(p) - p.counts.human;
	const verifiedOf = (p: UsagePoint) => p.counts.verified_search + p.counts.verified_ai_crawler;
	function tileTrends(points: UsagePoint[]) {
		return {
			requests: points.map(totalOf),
			automatedPct: points.map((p) => (totalOf(p) === 0 ? 0 : automatedOf(p) / totalOf(p))),
			blocked: points.map((p) => automatedOf(p) * 0.31),
			unverified: points.map((p) => p.counts.unverified_automation)
		};
	}

	const sumUnverified = (pts: UsagePoint[]) =>
		pts.reduce((s, p) => s + p.counts.unverified_automation, 0);
	function unverifiedDelta(current: UsagePoint[], previous: UsagePoint[]): number {
		const prev = sumUnverified(previous);
		return prev === 0 ? 0 : Math.round(((sumUnverified(current) - prev) / prev) * 1000) / 10;
	}

	function bucketLabels(points: UsagePoint[]): string[] {
		if (points.length === 0) return [];
		const spanMs = Date.parse(points[points.length - 1].ts) - Date.parse(points[0].ts);
		return points.map((p) => (spanMs > 48 * 3600_000 ? shortDate(p.ts) : shortTime(p.ts)));
	}

	/* --- top families -------------------------------------------------------- */
	function familyChange(f: Family): number {
		const half = Math.floor(f.trend.length / 2);
		const a = f.trend.slice(0, half).reduce((s, n) => s + n, 0);
		const b = f.trend.slice(half).reduce((s, n) => s + n, 0);
		return a === 0 ? 0 : Math.round(((b - a) / a) * 1000) / 10;
	}

	const SCORE_BANDS = $derived([
		{ from: 0, to: 20, label: t('overview.bandHuman') },
		{ from: 20, to: 60, label: t('overview.bandUnsure') },
		{ from: 60, to: 85, label: t('overview.bandLikely') },
		{ from: 85, to: 100, label: t('overview.bandConfirmed') }
	]);

	const shareOf = (n: number, total: number) =>
		total === 0 ? 0 : Math.round((n / total) * 1000) / 10;
</script>

<PageHeader title={t('overview.title')}>
	{#snippet action()}
		<a href="/traffic" class="btn" style="text-decoration: none;">{t('overview.openTraffic')}</a>
	{/snippet}
</PageHeader>

<div class="content grid grid-cols-12 gap-4 p-6">
	<!-- stat tiles with deltas vs the previous period -->
	{#await Promise.all([statsP, seriesP]) then [s, series]}
		{@const trends = tileTrends(series.current)}
		{#if s.demo}
			<p class="col-span-12 muted demo-note" role="status">
				{t('overview.exampleData')}
			</p>
		{/if}
		<div class="col-span-12 sm:col-span-6 md:col-span-3" data-tour="overview-tiles">
			<StatTile
				label={t('overview.requests')}
				value={fmtNum(s.requests)}
				delta={s.deltas.requests}
				deltaLabel={t('overview.vsPrev', { range: ui.range })}
				trend={trends.requests}
			/>
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3" data-tour="overview-tiles">
			<StatTile
				label={t('overview.automated')}
				value={fmtPct(s.automatedPct)}
				delta={s.deltas.automatedPct}
				deltaGood={false}
				deltaLabel={t('overview.vsPrev', { range: ui.range })}
				trend={trends.automatedPct}
			/>
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3" data-tour="overview-tiles">
			<StatTile
				label={t('overview.blocked')}
				value={fmtNum(s.blocked)}
				delta={s.deltas.blocked}
				deltaLabel={t('overview.vsPrev', { range: ui.range })}
				trend={trends.blocked}
			/>
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3" data-tour="overview-tiles">
			<StatTile
				label={t('overview.unverified')}
				value={fmtNum(sumUnverified(series.current))}
				delta={unverifiedDelta(series.current, series.previous)}
				deltaGood={false}
				deltaLabel={t('overview.vsPrev', { range: ui.range })}
				trend={trends.unverified}
			/>
		</div>
	{/await}

	<!-- classification over time -->
	<section class="col-span-12 panel section" data-tour="overview-chart">
		{#await seriesP}
			<p class="muted" role="status">{t('common.loading')}</p>
		{:then series}
			{#if series.current.length === 0}
				<EmptyState title={t('overview.noTraffic')} body={t('overview.noTrafficBody')} />
			{:else}
				<StackedBar
					title={t('overview.classification')}
					points={series.current}
					ondrill={(d) => goto(drillStackedBar(series.current, d.index, d.verdict))}
				/>
			{/if}
		{/await}
	</section>

	<!-- top families -->
	<section class="col-span-12 md:col-span-8 panel section">
		<h2>{t('overview.topFamilies')}</h2>
		{#await familiesP}
			<p class="muted" role="status">{t('common.loading')}</p>
		{:then families}
			{#if families.length === 0}
				<EmptyState title={t('overview.noFamilies')} body={t('overview.noFamiliesBody')} />
			{:else}
				{@const sorted = families
					.slice()
					.sort((a, b) => b.requests - a.requests)
					.slice(0, 10)}
				{@const totalReq = families.reduce((s, f) => s + f.requests, 0)}
				<div class="table-wrap panel-inset" use:scrollRegion>
					<table class="data">
						<thead>
							<tr>
								<th>{t('overview.colFamily')}</th>
								<th>{t('overview.colShare')}</th>
								<th class="num">{t('overview.colRequests')}</th>
								<th>{t('overview.colTrend')}</th>
								<th class="num">{t('overview.colChange')}</th>
								<th class="num">{t('overview.colVerified')}</th>
								<th>{t('overview.colAction')}</th>
							</tr>
						</thead>
						<tbody>
							{#each sorted as f (f.id)}
								{@const change = familyChange(f)}
								<tr>
									<td class="mono">{f.name}</td>
									<td>
										<span
											class="share-track"
											role="img"
											aria-label={t('overview.shareOfFamily', {
												pct: fmtDec((f.requests / totalReq) * 100, 1)
											})}
											title={t('overview.shareOfFamily', {
												pct: fmtDec((f.requests / totalReq) * 100, 1)
											})}
										>
											<span
												class="share-fill"
												style:width="{(f.requests / totalReq) * 100}%"
												style:background={VERDICT_COLORS[GROUP_VERDICT[f.group]]}
											></span>
										</span>
									</td>
									<td class="num">{fmtNum(f.requests)}</td>
									<td><Sparkline data={f.trend} /></td>
									<td class="num change">{change >= 0 ? '+' : ''}{fmtPct(change)}</td>
									<td class="num" class:low-verified={f.verifiedPct < 50}
										>{fmtPct(f.verifiedPct)}</td
									>
									<td><Badge action={f.action} /></td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
				<p class="muted footnote">
					{t('overview.verifiedNote')}
				</p>
			{/if}
		{/await}
	</section>

	<!-- verified vs unverified automation over time -->
	<section class="col-span-12 md:col-span-4 panel section">
		{#await seriesP then series}
			{#if series.current.length === 0}
				<EmptyState title={t('overview.noTraffic')} body={t('overview.noVerification')} />
			{:else}
				<LineChart
					title={t('overview.verification')}
					height={180}
					labels={bucketLabels(series.current)}
					series={[
						{
							key: 'verified',
							label: t('overview.verified'),
							color: 'var(--cat-3)',
							values: series.current.map((p) =>
								automatedOf(p) === 0 ? 0 : Math.round((verifiedOf(p) / automatedOf(p)) * 1000) / 10
							)
						},
						{
							key: 'unverified',
							label: t('overview.unverifiedShort'),
							color: 'var(--cat-4)',
							values: series.current.map((p) =>
								automatedOf(p) === 0
									? 0
									: Math.round(((automatedOf(p) - verifiedOf(p)) / automatedOf(p)) * 1000) / 10
							)
						}
					]}
					format={(n) => fmtPct(n)}
					ondrill={(d) => goto(drillVerification(series.current, d.index, d.key))}
				/>
			{/if}
		{/await}
	</section>

	<!-- traffic by route -->
	<section class="col-span-12 md:col-span-7 panel section">
		<h2>{t('overview.byRoute')}</h2>
		{#await routesP}
			<p class="muted" role="status">{t('common.loading')}</p>
		{:then routes}
			{#if routes.length === 0}
				<EmptyState title={t('overview.noRoutes')} body={t('overview.noRoutesBody')} />
			{:else}
				<div class="table-wrap panel-inset" use:scrollRegion>
					<table class="data">
						<thead>
							<tr>
								<th>{t('overview.colRoute')}</th>
								<th class="num">{t('overview.colRequests')}</th>
								<th>{t('overview.colClassification')}</th>
							</tr>
						</thead>
						<tbody>
							{#each routes as r (r.pattern)}
								<tr>
									<td class="mono">
										<a href="/traffic?route={encodeURIComponent(r.pattern)}">{r.pattern}</a>
									</td>
									<td class="num">{fmtNum(r.requests)}</td>
									<td>
										<MiniStack
											counts={r.counts}
											label={r.pattern}
											ondrill={(v) => goto(drillRouteClass(r.pattern, v))}
										/>
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
				<p class="muted footnote">{t('overview.routeHint')}</p>
			{/if}
		{/await}
	</section>

	<!-- score distribution -->
	<section class="col-span-12 md:col-span-5 panel section">
		{#await scoreP}
			<p class="muted" role="status">{t('common.loading')}</p>
		{:then bins}
			{#if bins.every((b) => b.count === 0)}
				<EmptyState title={t('overview.noScores')} body={t('overview.noScoresBody')} />
			{:else}
				<Histogram
					title={t('overview.scoreDistribution')}
					{bins}
					bands={SCORE_BANDS}
					ondrill={(b) => goto(drillScoreBin(b))}
				/>
			{/if}
		{/await}
	</section>

	<!-- most scraped pages (automated requests by route) -->
	<div class="col-span-12"><MostScrapedPanel range={ui.range} /></div>

	<!-- benchmarks vs similar (consenting) sites -->
	<div class="col-span-12"><BenchmarksPanel range={ui.range} /></div>

	<!-- metadata depth: geography, networks, fingerprints -->
	<div class="col-span-12 md:col-span-6"><GeoSection range={ui.range} /></div>
	<div class="col-span-12 md:col-span-6"><AsnSection range={ui.range} /></div>
	<div class="col-span-12"><Ja4Section range={ui.range} /></div>

	<!-- http & decision mix -->
	<section class="col-span-12 md:col-span-5 panel section">
		<h2>{t('overview.mix')}</h2>
		{#await mixP then mix}
			{@const methodTotal = mix.methods.reduce((s, m) => s + m.requests, 0)}
			{@const methodMax = Math.max(...mix.methods.map((m) => m.requests), 1)}
			{@const statusTotal = mix.statuses.reduce((s, m) => s + m.requests, 0)}
			{@const statusMax = Math.max(...mix.statuses.map((m) => m.requests), 1)}
			{@const modeTotal = mix.modes.monitor + mix.modes.enforce}
			{@const modeMax = Math.max(mix.modes.monitor, mix.modes.enforce, 1)}
			<h3 class="mix-h">{t('overview.methods')}</h3>
			{#each mix.methods as m (m.method)}
				<div class="mix-row">
					<span class="mix-label mono">{m.method}</span>
					<span class="mix-track">
						<span class="mix-fill" style:width="{(m.requests / methodMax) * 100}%"></span>
					</span>
					<span class="mix-val mono">{fmtNum(m.requests)}</span>
					<span class="mix-pct mono">{fmtPct(shareOf(m.requests, methodTotal))}</span>
				</div>
			{/each}

			<h3 class="mix-h">{t('overview.statusClasses')}</h3>
			{#each mix.statuses as s (s.klass)}
				<div class="mix-row">
					<span class="mix-label mono">{s.klass}</span>
					<span class="mix-track">
						<span class="mix-fill" style:width="{(s.requests / statusMax) * 100}%"></span>
					</span>
					<span class="mix-val mono">{fmtNum(s.requests)}</span>
					<span class="mix-pct mono">{fmtPct(shareOf(s.requests, statusTotal))}</span>
				</div>
			{/each}

			<h3 class="mix-h">{t('overview.decisionMode')}</h3>
			{#each [{ label: t('overview.modeMonitor'), n: mix.modes.monitor }, { label: t('overview.modeEnforce'), n: mix.modes.enforce }] as m (m.label)}
				<div class="mix-row">
					<span class="mix-label mono">{m.label}</span>
					<span class="mix-track">
						<span class="mix-fill" style:width="{(m.n / modeMax) * 100}%"></span>
					</span>
					<span class="mix-val mono">{fmtNum(m.n)}</span>
					<span class="mix-pct mono">{fmtPct(shareOf(m.n, modeTotal))}</span>
				</div>
			{/each}
			<p class="muted footnote">{t('overview.mixNote')}</p>
		{/await}
	</section>

	<!-- SDK health -->
	<section class="col-span-12 md:col-span-7 panel section">
		<div class="health-head">
			<h2>{t('overview.sdkHealth')}</h2>
			{#await statusP then st}
				<a href="/install" class="health-status">
					<SdkHeartbeat heartbeat={st.heartbeat} lastSeen={st.lastSeen} />
				</a>
			{/await}
		</div>
		{#await healthP then h}
			<div class="health">
				<dl class="health-stats">
					<div>
						<dt>{t('overview.p50')}</dt>
						<dd>{fmtDec(h.decisionP50Ms, 2)} ms</dd>
					</div>
					<div>
						<dt>{t('overview.p99')}</dt>
						<dd>{fmtDec(h.decisionP99Ms, 2)} ms</dd>
					</div>
					<div>
						<dt>{t('overview.fastPath')}</dt>
						<dd>{fmtPct(h.fastPathRatio * 100)}</dd>
					</div>
					<div>
						<dt>{t('overview.eventsSampled')}</dt>
						<dd>{fmtNum(h.eventsSampled)}</dd>
					</div>
				</dl>
				<div class="health-chart">
					<LineChart
						title={t('overview.latency')}
						height={160}
						labels={h.latency.map((l) => shortTime(l.ts))}
						series={[
							{
								key: 'p50',
								label: 'p50',
								color: 'var(--cat-1)',
								values: h.latency.map((l) => l.p50)
							},
							{
								key: 'p99',
								label: 'p99',
								color: 'var(--cat-2)',
								values: h.latency.map((l) => l.p99)
							}
						]}
						format={(n) => `${fmtDec(n, 2)} ms`}
					/>
				</div>
			</div>
		{/await}
	</section>
</div>

<style>
	.content {
		align-content: start;
	}
	.section h2 {
		margin-bottom: 12px;
	}
	.footnote {
		margin-top: 8px;
	}
	.table-wrap {
		overflow-x: auto;
	}
	.share-track {
		display: inline-block;
		width: 120px;
		height: 6px;
		border-radius: 3px;
		background: var(--bg-panel);
		vertical-align: middle;
	}
	.share-fill {
		display: block;
		height: 100%;
		min-width: 1px;
		border-radius: 3px;
	}
	.change {
		color: var(--ink-2);
	}
	.low-verified {
		color: var(--warn);
	}
	.mix-h {
		font-size: var(--text-xs);
		font-weight: 600;
		color: var(--ink-2);
		margin: 16px 0 6px;
	}
	.mix-h:first-of-type {
		margin-top: 0;
	}
	.mix-row {
		display: grid;
		grid-template-columns: 84px 1fr 52px 48px;
		gap: 8px;
		align-items: center;
		min-height: 24px;
		font-size: var(--text-xs);
	}
	.mix-track {
		display: block;
		height: 6px;
		border-radius: 3px;
		background: var(--bg-panel);
	}
	.mix-fill {
		display: block;
		height: 100%;
		min-width: 1px;
		border-radius: 3px;
		background: var(--accent);
	}
	.mix-val {
		text-align: right;
		color: var(--ink);
	}
	.mix-pct {
		text-align: right;
		color: var(--ink-2);
	}
	.health {
		display: grid;
		/* minmax(0, …): never let the chart's initial render set the column width */
		grid-template-columns: 180px minmax(0, 1fr);
		gap: var(--gutter);
		align-items: start;
	}
	.health-chart {
		min-width: 0;
	}
	.demo-note {
		padding: 10px 14px;
		border: 1px dashed var(--border-strong);
		border-radius: var(--radius);
		font-size: var(--text-sm);
		background: var(--surface-2);
	}
	.health-stats {
		display: flex;
		flex-direction: column;
		gap: 10px;
		font-size: var(--text-sm);
		margin: 0;
	}
	.health-stats dt {
		color: var(--ink-2);
		font-size: var(--text-xs);
	}
	.health-head {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 12px;
	}
	.health-status {
		font-size: var(--text-sm);
		color: var(--ink);
		text-decoration: none;
	}
	.health-status:hover {
		text-decoration: underline;
	}
	.health-stats dd {
		margin: 0;
		font-size: var(--text-lg);
		font-weight: 600;
		letter-spacing: -0.02em;
		font-variant-numeric: tabular-nums;
	}
	@media (max-width: 900px) {
		.health {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
