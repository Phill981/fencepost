<script lang="ts">
	/**
	 * Policy recommendations from what similar (consenting) sites do. Applying
	 * one goes through the existing one-click override (POST /blocked/action),
	 * after a ConfirmLine.
	 */
	import {
		confirmApply,
		fetchRecommendations,
		startApply,
		type ApplyState,
		type RecommendationsView
	} from '$lib/api/benchmarks';
	import RecommendationCard from './RecommendationCard.svelte';

	let view: RecommendationsView | null = $state(null);
	let flow: ApplyState = $state({ step: 'idle' });

	$effect(() => {
		fetchRecommendations().then((v) => (view = v));
	});

	async function confirm() {
		if (flow.step !== 'confirming') return;
		const pending = flow;
		flow = { step: 'applying', rec: pending.rec };
		flow = await confirmApply(pending);
	}
</script>

<section class="panel section" data-testid="recommendations">
	<h2>
		Recommended for you
		{#if view?.demo}<span class="demo mono">demo data</span>{/if}
	</h2>
	{#if view === null}
		<p class="muted">Loading…</p>
	{:else if !view.available}
		<p class="muted" data-state="unavailable">
			{view.reason}
			{#if !view.consent}<a href="/settings#benchmarks">Benchmark settings</a>{/if}
		</p>
	{:else if view.recommendations.length === 0}
		<p class="muted" data-state="empty">
			Your policy matches what most similar sites do ({view.cohort.label.toLowerCase()}, {view
				.cohort.size}).
		</p>
	{:else}
		<p class="muted intro">
			Where at least {Math.round(view.threshold * 100)}% of {view.cohort.label.toLowerCase()} ({view
				.cohort.size}) treat a bot you see differently. Search engines are never suggested for
			blocking.
		</p>
		<ul class="cards">
			{#each view.recommendations as rec (rec.family)}
				<RecommendationCard
					{rec}
					state={flow}
					onapply={() => (flow = startApply(rec))}
					onconfirm={confirm}
					oncancel={() => (flow = { step: 'idle' })}
				/>
			{/each}
		</ul>
	{/if}
</section>

<style>
	.section {
		padding: var(--gutter);
		margin-bottom: var(--gutter);
	}
	.section h2 {
		margin-bottom: 10px;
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
	.intro {
		font-size: var(--text-sm);
		margin-bottom: 10px;
	}
	.cards {
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
</style>
