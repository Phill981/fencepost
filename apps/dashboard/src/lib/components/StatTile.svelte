<script lang="ts">
	let {
		label,
		value,
		delta,
		deltaGood = true
	}: { label: string; value: string; delta?: number; deltaGood?: boolean } = $props();
</script>

<div class="tile panel">
	<div class="label">{label}</div>
	<div class="value mono">{value}</div>
	{#if delta !== undefined}
		<div class="delta mono" style:color={deltaGood ? 'var(--accent)' : 'var(--warn)'}>
			{delta >= 0 ? '+' : ''}{delta}% vs prev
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
