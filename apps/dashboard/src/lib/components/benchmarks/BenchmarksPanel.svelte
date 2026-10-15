<script lang="ts">
	import { benchRange, fetchBenchmarks } from '$lib/api/benchmarks';
	import type { TimeRange } from '$lib/types';
	import BenchmarksView from './BenchmarksView.svelte';

	let { range }: { range: TimeRange } = $props();

	const viewP = $derived(fetchBenchmarks(benchRange(range)));
</script>

<section class="panel section">
	<h2>
		Benchmarks
		{#await viewP then view}
			{#if view.demo}<span class="demo mono">demo data</span>{/if}
		{/await}
	</h2>
	{#await viewP}
		<p class="muted">Loading…</p>
	{:then view}
		<BenchmarksView {view} />
		<p class="muted footnote">
			Only anonymized shares from sites that opted in, never fewer than 5 sites from 3
			organizations. Your own organization's sites are left out.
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
