<script module lang="ts">
	export interface LineSeries {
		key: string;
		label: string;
		color: string; // a --cat-N token; marks only, never text
		values: number[];
	}
</script>

<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import { clampTooltip, niceMax } from '$lib/utils/chart';
	import { fmtDec } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let {
		title,
		labels,
		series,
		height = 160,
		format = (n: number) => fmtDec(n),
		ondrill
	}: {
		title: string;
		labels: string[]; // one per x position
		series: LineSeries[];
		height?: number;
		format?: (n: number) => string;
		/** optional drill-down: a click on column `index`, with the series whose
		 *  point is nearest the pointer (null when none is close, or on Enter).
		 *  Without it, clicks only pin the tooltip, as before. */
		ondrill?: (d: { index: number; key: string | null }) => void;
	} = $props();

	let cw = $state(640);
	const padL = 40;
	const padR = 8;
	const padT = 8;
	const padB = 22;
	const plotW = $derived(Math.max(cw - padL - padR, 40));
	const plotH = $derived(height - padT - padB);
	const n = $derived(Math.max(labels.length, 1));
	const maxY = $derived(niceMax(Math.max(...series.flatMap((s) => s.values), 0.001)));

	const xAt = (i: number) => padL + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW);
	const yAt = (v: number) => padT + plotH - (v / maxY) * plotH;
	const pathOf = (s: LineSeries) =>
		s.values
			.map((v, i) => `${i === 0 ? 'M' : 'L'}${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`)
			.join(' ');

	/* --- crosshair + shared tooltip ---------------------------------------- */
	let hoverI: number | null = $state(null);
	let pointer = $state({ x: 0, y: 0 });
	let tipEl: HTMLDivElement | undefined = $state();

	const tipPos = $derived.by(() => {
		if (hoverI === null) return { left: 0, top: 0 };
		const w = tipEl?.offsetWidth ?? 170;
		const h = tipEl?.offsetHeight ?? 80;
		return clampTooltip(pointer.x, pointer.y, w, h, cw, height, 12);
	});

	function onmove(e: PointerEvent) {
		const rect = (e.currentTarget as SVGElement).getBoundingClientRect();
		const x = e.clientX - rect.left;
		if (x < padL - 8 || x > padL + plotW + 8 || n === 0) {
			hoverI = null;
			return;
		}
		const col = n === 1 ? 0 : Math.round(((x - padL) / plotW) * (n - 1));
		hoverI = Math.min(Math.max(col, 0), n - 1);
		pointer = { x, y: e.clientY - rect.top };
	}
	function onleave() {
		hoverI = null;
	}
	function onColFocus(i: number) {
		hoverI = i;
		pointer = { x: xAt(i), y: padT + plotH / 2 };
	}
	/** the series whose point in column `i` is within 12px of client-y, if any */
	function seriesAt(i: number, target: SVGElement, clientY: number): string | null {
		const svg = target.ownerSVGElement ?? target;
		const y = clientY - svg.getBoundingClientRect().top;
		let best: string | null = null;
		let bestD = 12;
		for (const s of series) {
			const d = Math.abs(yAt(s.values[i] ?? 0) - y);
			if (d <= bestD) {
				best = s.key;
				bestD = d;
			}
		}
		return best;
	}
	function onColClick(e: MouseEvent, i: number) {
		if (!ondrill) {
			onColFocus(i);
			return;
		}
		ondrill({ index: i, key: seriesAt(i, e.currentTarget as SVGElement, e.clientY) });
	}
	function colLabel(i: number): string {
		return `${labels[i]}: ${series.map((s) => `${s.label} ${format(s.values[i] ?? 0)}`).join(', ')}`;
	}

	let showTable = $state(false);
	const tickStep = $derived(Math.max(Math.ceil(n / 6), 1));
</script>

<figure class="chart">
	<div class="chart-head">
		<h3>{title}</h3>
		<button
			type="button"
			class="btn table-toggle"
			aria-pressed={showTable}
			onclick={() => (showTable = !showTable)}
		>
			{showTable ? t('chart.viewChart') : t('chart.viewTable')}
		</button>
	</div>

	{#if showTable}
		<div class="panel-inset table-wrap" use:scrollRegion>
			<table class="data">
				<thead>
					<tr>
						<th>{t('chart.bucket')}</th>
						{#each series as s (s.key)}
							<th class="num">{s.label}</th>
						{/each}
					</tr>
				</thead>
				<tbody>
					{#each labels as l, i (i)}
						<tr>
							<td class="mono">{l}</td>
							{#each series as s (s.key)}
								<td class="num">{format(s.values[i] ?? 0)}</td>
							{/each}
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{:else}
		<div class="plot" bind:clientWidth={cw}>
			<svg
				width={cw}
				{height}
				viewBox="0 0 {cw} {height}"
				role="group"
				aria-label={title}
				onpointermove={onmove}
				onpointerleave={onleave}
			>
				{#each [0, 0.5, 1] as f (f)}
					<line
						x1={padL}
						x2={cw - padR}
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
						font-family="var(--font-mono)">{format(maxY * f)}</text
					>
				{/each}

				{#if hoverI !== null}
					<line
						x1={xAt(hoverI)}
						x2={xAt(hoverI)}
						y1={padT}
						y2={padT + plotH}
						stroke="var(--ink-2)"
						stroke-width="1"
					/>
				{/if}

				{#each series as s (s.key)}
					<path
						d={pathOf(s)}
						fill="none"
						stroke={s.color}
						stroke-width="2"
						stroke-linejoin="round"
						stroke-linecap="round"
					/>
				{/each}

				{#if hoverI !== null}
					{#each series as s (s.key)}
						<!-- ≥8px marker with a 2px surface ring -->
						<circle
							cx={xAt(hoverI)}
							cy={yAt(s.values[hoverI] ?? 0)}
							r="4"
							fill={s.color}
							stroke="var(--bg-panel)"
							stroke-width="2"
						/>
					{/each}
				{/if}

				{#each labels as l, i (i)}
					<!-- full-column hit target, keyboard reachable -->
					<rect
						x={xAt(i) - plotW / n / 2}
						y={padT}
						width={plotW / n}
						height={plotH}
						fill="transparent"
						tabindex="0"
						role="button"
						aria-label={ondrill ? t('chart.openRequests', { label: colLabel(i) }) : colLabel(i)}
						style:cursor={ondrill ? 'pointer' : undefined}
						onfocus={() => onColFocus(i)}
						onblur={onleave}
						onclick={(e) => onColClick(e, i)}
						onkeydown={(e) => {
							if (e.key === 'Enter' && ondrill) {
								e.preventDefault();
								ondrill({ index: i, key: null });
							} else if (e.key === 'Enter' || e.key === ' ') {
								e.preventDefault();
								onColFocus(i);
							}
						}}
					/>
					{#if i % tickStep === 0}
						<text
							x={xAt(i)}
							y={height - 6}
							text-anchor="middle"
							font-size="10"
							fill="var(--ink-2)"
							font-family="var(--font-mono)">{l}</text
						>
					{/if}
				{/each}
			</svg>

			{#if hoverI !== null}
				<div
					class="tooltip mono"
					bind:this={tipEl}
					style:left="{tipPos.left}px"
					style:top="{tipPos.top}px"
				>
					<div class="tip-title">{labels[hoverI]}</div>
					{#each series as s (s.key)}
						<div class="tip-row">
							<span class="key" style:background={s.color}></span>
							<span class="tip-label">{s.label}</span>
							<span class="tip-val">{format(s.values[hoverI] ?? 0)}</span>
						</div>
					{/each}
				</div>
			{/if}
		</div>
	{/if}

	{#if series.length >= 2}
		<figcaption class="legend">
			{#each series as s (s.key)}
				<span class="legend-item">
					<span class="key-line" style:background={s.color}></span>
					{s.label}
				</span>
			{/each}
		</figcaption>
	{/if}
</figure>

<style>
	.chart-head {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		margin-bottom: 8px;
	}
	.chart-head h3 {
		font-size: 16px;
		font-weight: 600;
		letter-spacing: -0.01em;
	}
	.table-toggle {
		height: 28px;
		padding: 0 10px;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.plot {
		position: relative;
		/* the svg is sized from a measured width; never let its initial render widen the page */
		overflow: hidden;
		min-width: 0;
	}
	.plot svg {
		display: block;
	}
	.table-wrap {
		overflow-x: auto;
		max-height: 320px;
		overflow-y: auto;
	}
	.tooltip {
		position: absolute;
		z-index: 5;
		min-width: 150px;
		padding: 8px 10px;
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		box-shadow: var(--shadow-md);
		font-size: var(--text-xs);
		pointer-events: none;
	}
	.tip-title {
		color: var(--ink-2);
		margin-bottom: 4px;
	}
	.tip-row {
		display: grid;
		grid-template-columns: 10px 1fr auto;
		gap: 6px;
		align-items: center;
		line-height: 1.7;
	}
	.key {
		width: 10px;
		height: 3px;
		border-radius: 1px;
		display: inline-block;
	}
	.tip-label {
		color: var(--ink-2);
	}
	.tip-val {
		color: var(--ink);
		font-weight: 600;
		text-align: right;
		font-variant-numeric: tabular-nums;
	}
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
	}
	.key-line {
		width: 12px;
		height: 2px;
		border-radius: 1px;
		display: inline-block;
	}
</style>
