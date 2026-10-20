<script lang="ts">
	import { goto } from '$app/navigation';
	import {
		familyColors,
		topSearchFamilies,
		visibilityApi,
		visibilityTotals,
		type VisibilityView
	} from '$lib/api/visibility';
	import LineChart, { type LineSeries } from '$lib/components/LineChart.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import StatTile from '$lib/components/StatTile.svelte';
	import AiRoutesTable from '$lib/components/visibility/AiRoutesTable.svelte';
	import BlockedValuableCallout from '$lib/components/visibility/BlockedValuableCallout.svelte';
	import CrawlerFamiliesTable from '$lib/components/visibility/CrawlerFamiliesTable.svelte';
	import ReferralsPanel from '$lib/components/visibility/ReferralsPanel.svelte';
	import { ui } from '$lib/ui.svelte';
	import { fmtNum, shortDate, shortTime } from '$lib/utils/format';
	import { drillFamilyPoint } from '$lib/utils/trafficFilters';
	import { t } from '$lib/i18n';

	const STEP_MS: Record<string, number> = {
		'1h': 5 * 60_000,
		'24h': 3600_000,
		'7d': 6 * 3600_000,
		'30d': 86_400_000
	};
	function drillCrawler(index: number, key: string | null) {
		const name = key ? (top.find((f) => f.id === key)?.name ?? null) : null;
		goto(drillFamilyPoint(view?.buckets ?? [], index, name, STEP_MS[ui.range]));
	}

	let view = $state<VisibilityView | null>(null);

	$effect(() => {
		visibilityApi.view(ui.range).then((v) => (view = v));
	});

	const totals = $derived(view ? visibilityTotals(view) : null);
	const top = $derived(view ? topSearchFamilies(view, 5) : []);
	const colors = $derived(familyColors(top.map((f) => f.id)));
	const series: LineSeries[] = $derived(
		top.map((f) => ({ key: f.id, label: f.name, color: colors[f.id], values: f.trend }))
	);
	const searchTrend = $derived.by(() => {
		if (!view) return [];
		const fams = view.families.filter((f) => f.purpose === 'ai_search');
		const n = Math.max(0, ...fams.map((f) => f.trend.length));
		return Array.from({ length: n }, (_, i) => fams.reduce((s, f) => s + (f.trend[i] ?? 0), 0));
	});
	// null = the events store cannot answer yet (ReferralsPanel explains why).
	const aiReferrals = $derived(
		totals?.aiReferrals !== undefined
			? totals.aiReferrals
			: view?.referrals
				? view.referrals.reduce((s, r) => s + r.visits, 0)
				: null
	);
	const referralTrend = $derived.by(() => {
		const refs = view?.referrals ?? [];
		const n = Math.max(0, ...refs.map((r) => r.trend.length));
		return Array.from({ length: n }, (_, i) => refs.reduce((s, r) => s + (r.trend[i] ?? 0), 0));
	});
	const labels = $derived.by(() => {
		const b = view?.buckets ?? [];
		if (b.length === 0) return (top[0]?.trend ?? []).map((_, i) => String(i + 1));
		const spanMs = Date.parse(b[b.length - 1]) - Date.parse(b[0]);
		return b.map((ts) => (spanMs > 48 * 3600_000 ? shortDate(ts) : shortTime(ts)));
	});
</script>

<PageHeader title={t('vis.title')}>
	{#snippet action()}
		<a href="/blocked" class="btn" style="text-decoration: none;">{t('vis.openBlocked')}</a>
	{/snippet}
</PageHeader>

<div class="content grid grid-cols-12 gap-4 p-6">
	{#if !view || !totals}
		<p class="col-span-12 muted mono" role="status">{t('vis.loading')}</p>
	{:else}
		<p class="col-span-12 lede">
			{t('vis.lede')}{#if view.demo}&nbsp;<span class="demo mono">{t('vis.demoData')}</span>{/if}
		</p>

		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile
				label={t('vis.searchRequests')}
				value={fmtNum(totals.aiSearchRequests)}
				trend={searchTrend}
			/>
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label={t('vis.crawlersSeen')} value={String(totals.crawlersSeen)} />
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label={t('vis.routesIndexed')} value={fmtNum(totals.routesIndexed)} />
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile
				label={t('vis.visitsFromAi')}
				value={aiReferrals == null ? '—' : fmtNum(aiReferrals)}
				trend={referralTrend}
			/>
		</div>

		{#if view.blockedButValuable.length > 0}
			<div class="col-span-12">
				<BlockedValuableCallout items={view.blockedButValuable} />
			</div>
		{/if}

		<section class="col-span-12 panel section">
			{#if series.length === 0}
				<h2>{t('vis.overTime')}</h2>
				<p class="muted">{t('vis.noSearch')}</p>
			{:else}
				<LineChart
					title={t('vis.overTimeTop', { n: series.length })}
					{labels}
					{series}
					height={200}
					ondrill={(d) => drillCrawler(d.index, d.key)}
				/>
			{/if}
		</section>

		<section class="col-span-12 panel section">
			<h2>{t('vis.families')}</h2>
			{#if view.families.length === 0}
				<p class="muted">{t('vis.noFamilies')}</p>
			{:else}
				<CrawlerFamiliesTable families={view.families} />
			{/if}
		</section>

		<section class="col-span-12 panel section">
			<h2>{t('vis.whatReads')}</h2>
			{#if view.routes.length === 0}
				<p class="muted">{t('vis.noRoutes')}</p>
			{:else}
				<AiRoutesTable routes={view.routes} />
			{/if}
		</section>

		<div class="col-span-12">
			<ReferralsPanel referrals={view.referrals} note={view.referralsNote} demo={view.demo} />
		</div>
	{/if}
</div>

<style>
	.content {
		align-content: start;
	}
	.lede {
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.demo {
		display: inline-flex;
		align-items: center;
		height: 18px;
		padding: 0 7px;
		font-size: 11px;
		font-weight: 600;
		font-family: var(--font-ui);
		color: var(--ink-2);
		background: var(--ink-soft);
		border-radius: var(--radius-pill);
		vertical-align: middle;
	}
	.section h2 {
		margin-bottom: 12px;
	}
</style>
