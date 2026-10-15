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

<PageHeader title="AI visibility">
	{#snippet action()}
		<a href="/blocked" class="btn" style="text-decoration: none;">Open blocked</a>
	{/snippet}
</PageHeader>

<div class="content grid grid-cols-12 gap-4 p-6">
	{#if !view || !totals}
		<p class="col-span-12 muted mono">loading…</p>
	{:else}
		<p class="col-span-12 lede">
			Which AI search engines and assistants read this site, what they read, and how fresh their
			copy is.{#if view.demo}&nbsp;<span class="demo mono">demo data</span>{/if}
		</p>

		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile
				label="AI search requests"
				value={fmtNum(totals.aiSearchRequests)}
				trend={searchTrend}
			/>
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label="AI crawlers seen" value={String(totals.crawlersSeen)} />
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label="Routes indexed by AI search" value={fmtNum(totals.routesIndexed)} />
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile
				label="Visits from AI assistants"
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
				<h2>AI search requests over time</h2>
				<p class="muted">
					No AI search crawler fetched this site in the selected range. Once OAI-SearchBot,
					Claude-SearchBot, PerplexityBot and friends start reading, their requests chart here.
				</p>
			{:else}
				<LineChart
					title="AI search requests over time, top {series.length} crawlers"
					{labels}
					{series}
					height={200}
					ondrill={(d) => drillCrawler(d.index, d.key)}
				/>
			{/if}
		</section>

		<section class="col-span-12 panel section">
			<h2>AI crawler families</h2>
			{#if view.families.length === 0}
				<p class="muted">No AI search or agent crawler seen in the selected range.</p>
			{:else}
				<CrawlerFamiliesTable families={view.families} />
			{/if}
		</section>

		<section class="col-span-12 panel section">
			<h2>What AI reads</h2>
			{#if view.routes.length === 0}
				<p class="muted">No route was fetched by an AI crawler in the selected range.</p>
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
		font-size: var(--text-xs);
		padding: 1px 6px;
		border: 1px dashed var(--rule);
		border-radius: var(--radius);
	}
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
	}
</style>
