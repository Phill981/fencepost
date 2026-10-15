<script lang="ts">
	/**
	 * One "N% of similar sites block X (you: allow)" card. Pure: the apply flow
	 * state is owned by the parent (RecommendationsPanel) so every state can be
	 * rendered in tests.
	 */
	import { recommendationText, type ApplyState, type Recommendation } from '$lib/api/benchmarks';
	import { t } from '$lib/i18n';
	import { ACTION_LABELS } from '$lib/types';
	import Badge from '$lib/components/Badge.svelte';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';

	let {
		rec,
		state,
		onapply,
		onconfirm,
		oncancel
	}: {
		rec: Recommendation;
		state: ApplyState;
		onapply: () => void;
		onconfirm: () => void;
		oncancel: () => void;
	} = $props();

	const mine = $derived('rec' in state && state.rec.family === rec.family ? state : null);
</script>

<li class="card panel-inset" data-family={rec.family} data-step={mine?.step ?? 'idle'}>
	<div class="row">
		<div class="text">
			<p class="headline">{recommendationText(rec)}</p>
			<p class="muted small">
				{rec.operator} · {t('bench.thanPolicy', {
					direction: rec.direction === 'stricter' ? t('bench.stricter') : t('bench.looser')
				})} ·
				<Badge action={rec.current} /> → <Badge action={rec.suggested} />
			</p>
		</div>
		{#if !mine || mine.step === 'error'}
			<button class="btn" onclick={onapply}
				>{t('bench.apply', { action: ACTION_LABELS[rec.suggested] })}</button
			>
		{:else if mine.step === 'applying'}
			<button class="btn" disabled>{t('bench.applying')}</button>
		{/if}
	</div>
	{#if mine?.step === 'confirming'}
		<div class="confirm">
			<ConfirmLine
				summary={mine.summary}
				confirmLabel={t('bench.apply', { action: ACTION_LABELS[rec.suggested] })}
				danger={rec.suggested === 'block'}
				{onconfirm}
				{oncancel}
			/>
		</div>
	{:else if mine?.step === 'applied'}
		<p class="ok small" role="status">
			{mine.demo ? t('bench.appliedDemo') : t('bench.applied', { version: String(mine.version) })}
		</p>
	{:else if mine?.step === 'error'}
		<p class="err small" role="alert">{mine.message}</p>
	{/if}
</li>

<style>
	.card {
		list-style: none;
		padding: 10px 12px;
	}
	.row {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--gutter);
	}
	.headline {
		font-weight: 600;
		margin-bottom: 2px;
	}
	.small {
		font-size: var(--text-xs);
	}
	.confirm {
		margin-top: 8px;
	}
	.ok {
		margin-top: 6px;
		color: var(--accent);
	}
	.err {
		margin-top: 6px;
		color: var(--block);
	}
</style>
