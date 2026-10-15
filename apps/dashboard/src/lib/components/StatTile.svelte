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

	const deltaColor = $derived.by(() => {
		if (delta === undefined || delta === 0) return 'var(--ink-2)';
		const up = delta > 0;
		return up === deltaGood ? 'var(--accent)' : 'var(--warn)';
	});
</script>

<div class="tile panel">
	<div class="label">{label}</div>
	<div class="row">
		<div class="value mono">{value}</div>
		{#if trend && trend.length > 1}
			<Sparkline data={trend} width={72} height={22} />
		{/if}
	</div>
	{#if delta !== undefined}
		<div class="delta mono" style:color={deltaColor}>
			{delta >= 0 ? '+' : ''}{fmtDec(delta, 1)}% {deltaLabel ?? t('common.vsPrev')}
		</div>
	{/if}
</div>

<style>
	.tile {
		padding: 12px 16px;
	}
	.label {
		font-size: var(--text-xs);
		color: var(--ink-2);
		margin-bottom: 4px;
	}
	.row {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 8px;
	}
	.value {
		font-size: var(--text-xl);
		font-weight: 500;
		line-height: 1.2;
		color: var(--ink);
	}
	.delta {
		font-size: var(--text-xs);
		margin-top: 4px;
	}
</style>
