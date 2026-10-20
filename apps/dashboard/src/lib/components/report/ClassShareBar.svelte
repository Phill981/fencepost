<script lang="ts">
	import { shareWidth, type ReportClass } from '$lib/api/report';
	import { VERDICT_COLORS, VERDICT_LABELS } from '$lib/types';

	const label = (c: ReportClass) => {
		const l = VERDICT_LABELS[c.class] ?? c.label;
		return l.charAt(0).toUpperCase() + l.slice(1);
	};

	let { classes }: { classes: ReportClass[] } = $props();

	// Normalise widths so rounding and "<1%" slivers still fill the bar exactly.
	const widths = $derived.by(() => {
		const raw = classes.map((c) => (c.pct === 0 ? 0 : shareWidth(c)));
		const sum = raw.reduce((s, n) => s + n, 0) || 1;
		return raw.map((n) => (n / sum) * 100);
	});
</script>

<div class="bar" role="img" aria-label={classes.map((c) => `${label(c)} ${c.text}`).join(', ')}>
	{#each classes as c, i (c.class)}
		{#if widths[i] > 0}
			<span
				class="seg"
				style:width="{widths[i]}%"
				style:background={VERDICT_COLORS[c.class]}
				title="{label(c)}: {c.text}"
			></span>
		{/if}
	{/each}
</div>
<ul class="legend">
	{#each classes as c (c.class)}
		<li>
			<span class="swatch" style:background={VERDICT_COLORS[c.class]} aria-hidden="true"></span>
			<span class="label">{label(c)}</span>
			<span class="mono val">{c.text}</span>
		</li>
	{/each}
</ul>

<style>
	.bar {
		display: flex;
		height: 28px;
		border-radius: var(--radius);
		overflow: hidden;
		background: var(--bg-inset);
		border: 1px solid var(--border);
	}
	.seg {
		display: block;
		height: 100%;
		min-width: 2px;
	}
	.seg + .seg {
		border-left: 1px solid var(--bg);
	}
	.legend {
		list-style: none;
		margin: 12px 0 0;
		padding: 0;
		display: flex;
		flex-wrap: wrap;
		gap: 8px 20px;
		font-size: var(--text-sm);
	}
	.legend li {
		display: inline-flex;
		align-items: center;
		gap: 6px;
	}
	.swatch {
		width: 10px;
		height: 10px;
		border-radius: 2px;
	}
	.label {
		color: var(--ink-2);
	}
	.val {
		color: var(--ink);
	}
</style>
