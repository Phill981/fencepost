<script lang="ts">
	import { t } from '$lib/i18n';
	import { fmtDec } from '$lib/utils/format';
	import Sparkline from './Sparkline.svelte';

	let {
		label,
		value,
		delta,
		deltaGood = true,
		deltaLabel,
		trend
	}: {
		label: string;
		value: string;
		delta?: number;
		deltaGood?: boolean;
		deltaLabel?: string;
		trend?: number[];
	} = $props();

	const tone = $derived.by(() => {
		if (delta === undefined || delta === 0) return 'flat';
		return delta > 0 === deltaGood ? 'good' : 'bad';
	});
</script>

<div class="tile panel">
	<div class="label">{label}</div>
	<div class="row">
		<div class="value">{value}</div>
		{#if trend && trend.length > 1}
			<div class="spark"><Sparkline data={trend} width={88} height={28} /></div>
		{/if}
	</div>
	{#if delta !== undefined}
		<div class="delta-row">
			<span class="delta {tone}">
				{#if delta > 0}<span aria-hidden="true">↑</span>{:else if delta < 0}<span aria-hidden="true"
						>↓</span
					>{/if}
				{delta >= 0 ? '+' : ''}{fmtDec(delta, 1)}%
			</span>
			<span class="vs">{deltaLabel ?? t('common.vsPrev')}</span>
		</div>
	{/if}
</div>

<style>
	.tile {
		padding: 18px 20px 16px;
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	.label {
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink-2);
	}
	.row {
		display: flex;
		align-items: flex-end;
		justify-content: space-between;
		gap: 12px;
	}
	.value {
		font-size: 32px;
		font-weight: 600;
		letter-spacing: -0.03em;
		line-height: 1;
		font-variant-numeric: tabular-nums;
		color: var(--ink);
	}
	.spark {
		color: var(--accent);
		opacity: 0.9;
	}
	.delta-row {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.delta {
		display: inline-flex;
		align-items: center;
		gap: 3px;
		height: 20px;
		padding: 0 7px;
		border-radius: var(--radius-pill);
		font-weight: 600;
		font-variant-numeric: tabular-nums;
		background: var(--ink-soft);
		color: var(--ink-2);
	}
	.delta.good {
		background: var(--accent-tint);
		color: var(--accent-text);
	}
	.delta.bad {
		background: var(--warn-tint);
		color: var(--warn-text);
	}
</style>
