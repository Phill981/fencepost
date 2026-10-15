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
	import { t } from '$lib/i18n';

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
		{t('bench.recTitle')}
		{#if view?.demo}<span class="demo mono">{t('bench.demoData')}</span>{/if}
	</h2>
	{#if view === null}
		<p class="muted" role="status">{t('common.loading')}</p>
	{:else if !view.available}
		<p class="muted" data-state="unavailable">
			{view.reason}
			{#if !view.consent}<a href="/settings#benchmarks">{t('bench.settings')}</a>{/if}
		</p>
	{:else if view.recommendations.length === 0}
		<p class="muted" data-state="empty">
			{t('bench.recEmpty', { cohort: view.cohort.label.toLowerCase(), size: view.cohort.size })}
		</p>
	{:else}
		<p class="muted intro">
			{t('bench.recIntro', {
				pct: Math.round(view.threshold * 100),
				cohort: view.cohort.label.toLowerCase(),
				size: view.cohort.size
			})}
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
