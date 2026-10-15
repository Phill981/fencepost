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
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.demo {
		font-size: var(--text-xs);
		font-weight: 400;
		padding: 1px 6px;
		border: 1px dashed var(--rule);
		border-radius: var(--radius);
		color: var(--ink-2);
	}
	.footnote {
		margin-top: 10px;
		font-size: var(--text-xs);
	}
</style>
