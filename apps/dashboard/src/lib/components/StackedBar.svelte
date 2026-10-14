<script lang="ts">
	import type { UsagePoint, Verdict } from '$lib/types';
	import { VERDICTS } from '$lib/types';
	import { fmtNum, shortDate, shortTime } from '$lib/utils/format';

	let { points, height = 180 }: { points: UsagePoint[]; height?: number } = $props();

	let selected: Verdict | null = $state(null);

	const LABELS: Record<Verdict, string> = {
		human: 'human',
		verified_search: 'verified search',
		verified_ai_crawler: 'verified AI crawler',
		unverified_automation: 'unverified automation',
		unknown: 'unknown'
	};

	/* Monochrome stack in --ink at stepped opacities; --accent for the selected series. */
	const OPACITY: Record<Verdict, number> = {
		human: 0.85,
		verified_search: 0.6,
		verified_ai_crawler: 0.42,
		unverified_automation: 0.26,
		unknown: 0.14
	};

	const width = 720;
	const padL = 44;
	const padB = 20;
	const padT = 8;

	const maxTotal = $derived(
		Math.max(...points.map((p) => VERDICTS.reduce((s, v) => s + p.counts[v], 0)), 1)
	);
	const barW = $derived((width - padL - 8) / Math.max(points.length, 1));
	const plotH = $derived(height - padB - padT);

	function fill(v: Verdict): string {
		if (selected === v) return 'var(--accent)';
		return 'var(--ink)';
	}
	function opacity(v: Verdict): number {
		if (selected === null) return OPACITY[v];
		return selected === v ? 1 : 0.12;
	}
	function toggle(v: Verdict) {
		selected = selected === v ? null : v;
	}
	function xLabel(p: UsagePoint): string {
		const spanMs = Date.parse(points[points.length - 1].ts) - Date.parse(points[0].ts);
		return spanMs > 48 * 3600_000 ? shortDate(p.ts) : shortTime(p.ts);
	}
</script>

<figure>
	<svg
		viewBox="0 0 {width} {height}"
		role="img"
		aria-label="verdicts over time"
		style="width: 100%; height: auto; display: block;"
	>
		<!-- horizontal grid lines + axis labels -->
		{#each [0, 0.5, 1] as f (f)}
			<line
				x1={padL}
				x2={width - 4}
				y1={padT + plotH * (1 - f)}
				y2={padT + plotH * (1 - f)}
				stroke="var(--rule)"
				stroke-width="1"
			/>
			<text
				x={padL - 6}
				y={padT + plotH * (1 - f) + 4}
				text-anchor="end"
				font-size="10"
				fill="var(--ink-2)"
				font-family="var(--font-mono)">{fmtNum(maxTotal * f)}</text
			>
		{/each}

		{#each points as p, i (p.ts)}
			{@const total = VERDICTS.reduce((s, v) => s + p.counts[v], 0)}
			{#each VERDICTS as v, vi (v)}
				{@const below = VERDICTS.slice(0, vi).reduce((s, u) => s + p.counts[u], 0)}
				{@const h = (p.counts[v] / maxTotal) * plotH}
				{@const y = padT + plotH - (below / maxTotal) * plotH - h}
				<rect
					x={padL + i * barW + 1}
					{y}
					width={Math.max(barW - 2, 1)}
					height={h}
					fill={fill(v)}
					opacity={opacity(v)}
				>
					<title
						>{xLabel(p)} · {LABELS[v]}: {p.counts[v].toLocaleString()} of {total.toLocaleString()}</title
					>
				</rect>
			{/each}
			{#if i % Math.ceil(points.length / 6) === 0}
				<text
					x={padL + i * barW + barW / 2}
					y={height - 6}
					text-anchor="middle"
					font-size="10"
					fill="var(--ink-2)"
					font-family="var(--font-mono)">{xLabel(p)}</text
				>
			{/if}
		{/each}
	</svg>
	<figcaption class="legend">
		{#each VERDICTS as v (v)}
			<button
				type="button"
				class="legend-item"
				class:selected={selected === v}
				onclick={() => toggle(v)}
			>
				<span
					class="swatch"
					style:background={selected === v ? 'var(--accent)' : 'var(--ink)'}
					style:opacity={selected === v ? 1 : OPACITY[v]}
				></span>
				{LABELS[v]}
			</button>
		{/each}
	</figcaption>
</figure>

<style>
	.legend {
		display: flex;
		flex-wrap: wrap;
		gap: 4px 12px;
		margin-top: 8px;
	}
	.legend-item {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-size: var(--text-xs);
		color: var(--ink-2);
		background: none;
		border: none;
		padding: 2px 0;
		cursor: pointer;
	}
	.legend-item.selected {
		color: var(--accent);
	}
	.swatch {
		width: 10px;
		height: 10px;
		border-radius: 2px;
		display: inline-block;
	}
</style>
