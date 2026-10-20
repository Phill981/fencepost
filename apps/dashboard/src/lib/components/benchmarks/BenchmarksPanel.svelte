<script lang="ts">
	import { benchRange, fetchBenchmarks } from '$lib/api/benchmarks';
	import type { TimeRange } from '$lib/types';
	import BenchmarksView from './BenchmarksView.svelte';
	import { t } from '$lib/i18n';

	let { range }: { range: TimeRange } = $props();

	const viewP = $derived(fetchBenchmarks(benchRange(range)));
</script>

<section class="panel section">
	<h2>
		{t('bench.title')}
		{#await viewP then view}
			{#if view.demo}<span class="demo mono">{t('bench.demoData')}</span>{/if}
		{/await}
	</h2>
	{#await viewP}
		<p class="muted" role="status">{t('common.loading')}</p>
	{:then view}
		<BenchmarksView {view} />
		<p class="muted footnote">
			{t('bench.footnote')}
		</p>
	{/await}
</section>

<style>
	.section h2 {
		margin-bottom: 12px;
		display: flex;
		align-items: center;
		gap: 8px;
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
	.footnote {
		margin-top: 10px;
		font-size: var(--text-xs);
	}
</style>
