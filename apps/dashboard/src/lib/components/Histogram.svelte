<script module lang="ts">
	export interface HistogramBand {
		from: number;
		to: number;
		label: string;
	}
</script>

<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import type { ScoreBucket } from '$lib/types';
	import { clampTooltip, niceMax } from '$lib/utils/chart';
	import { fmtInt, fmtNum, fmtPct } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let {
		title,
		bins,
		bands = [],
		height = 180,
		ondrill
	}: {
		title: string;
		bins: ScoreBucket[];
		bands?: HistogramBand[];
		height?: number;
		/** optional drill-down: click (or Enter on) a bin. Without it, clicks
		 *  only pin the tooltip, as before. */
		ondrill?: (bin: ScoreBucket, index: number) => void;
	} = $props();

	let cw = $state(640);
	const padL = 40;
	const padR = 8;
	const padT = 20; // room for band labels
	const padB = 22;
	const plotW = $derived(Math.max(cw - padL - padR, 40));
	const plotH = $derived(height - padT - padB);

	const domainMin = $derived(bins.length ? bins[0].from : 0);
	const domainMax = $derived(bins.length ? bins[bins.length - 1].to : 100);
	const span = $derived(Math.max(domainMax - domainMin, 1));
	const total = $derived(bins.reduce((s, b) => s + b.count, 0));
	const maxY = $derived(niceMax(Math.max(...bins.map((b) => b.count), 1)));

	const xOf = (v: number) => padL + ((v - domainMin) / span) * plotW;
	const binW = $derived(bins.length ? ((bins[0].to - bins[0].from) / span) * plotW : 0);
	const barW = $derived(Math.max(binW - 2, 1)); // 2px surface gap between bars
	const hOf = (b: ScoreBucket) => (b.count / maxY) * plotH;

	/** rounded data-end: top corners only, square at the baseline */
	function topPath(x: number, y: number, w: number, h: number): string {
		const r = Math.min(4, h / 2, w / 2);
		return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
	}

	/* --- hover / focus tooltip --------------------------------------------- */
	let hoverI: number | null = $state(null);
	let pointer = $state({ x: 0, y: 0 });
	let tipEl: HTMLDivElement | undefined = $state();

	const tipPos = $derived.by(() => {
		if (hoverI === null) return { left: 0, top: 0 };
		const w = tipEl?.offsetWidth ?? 160;
		const h = tipEl?.offsetHeight ?? 70;
		return clampTooltip(pointer.x, pointer.y, w, h, cw, height, 12);
	});

	function onmove(e: PointerEvent) {
		const rect = (e.currentTarget as SVGElement).getBoundingClientRect();
		const x = e.clientX - rect.left;
		if (x < padL || x > padL + plotW || bins.length === 0) {
			hoverI = null;
			return;
		}
		hoverI = Math.min(Math.max(Math.floor(((x - padL) / plotW) * bins.length), 0), bins.length - 1);
		pointer = { x, y: e.clientY - rect.top };
	}
	function onleave() {
		hoverI = null;
	}
	function onBinFocus(i: number) {
		hoverI = i;
		pointer = { x: xOf(bins[i].from) + binW / 2, y: padT + plotH / 2 };
	}
	const pctOf = (b: ScoreBucket) => (total === 0 ? 0 : Math.round((b.count / total) * 1000) / 10);
	const bandOf = (b: ScoreBucket) => {
		const mid = (b.from + b.to) / 2;
		return bands.find((band) => mid >= band.from && mid < band.to)?.label ?? '';
	};

	const binLabel = (b: ScoreBucket) =>
		t('chart.binLabel', {
			from: String(b.from),
			to: String(b.to),
			band: bandOf(b),
			count: b.count,
			pct: fmtPct(pctOf(b))
		});

	let showTable = $state(false);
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
						<th>{t('chart.score')}</th>
						<th>{t('chart.band')}</th>
						<th class="num">{t('chart.requests')}</th>
						<th class="num">{t('chart.share')}</th>
					</tr>
				</thead>
				<tbody>
					{#each bins as b (b.from)}
						<tr>
							<td class="mono">{b.from}–{b.to}</td>
							<td>{bandOf(b)}</td>
							<td class="num">{fmtInt(b.count)}</td>
							<td class="num">{fmtPct(pctOf(b))}</td>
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
				<!-- band annotations: labeled background spans -->
				{#each bands as band, bi (band.label)}
					<rect
						x={xOf(band.from)}
						y={padT}
						width={xOf(band.to) - xOf(band.from)}
						height={plotH}
						fill={bi % 2 === 0 ? 'var(--bg-inset)' : 'transparent'}
						opacity="0.55"
					/>
					{#if bi > 0}
						<line
							x1={xOf(band.from)}
							x2={xOf(band.from)}
							y1={padT - 4}
							y2={padT + plotH}
							stroke="var(--rule)"
							stroke-width="1"
						/>
					{/if}
					<text
						x={(xOf(band.from) + xOf(band.to)) / 2}
						y={padT - 7}
						text-anchor="middle"
						font-size="9"
						fill="var(--ink-2)"
						font-family="var(--font-mono)">{band.label}</text
					>
				{/each}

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
						font-family="var(--font-mono)">{fmtNum(maxY * f)}</text
					>
				{/each}

				{#each bins as b, i (b.from)}
					{@const h = hOf(b)}
					{#if h > 0}
						<path
							d={topPath(xOf(b.from) + 1, padT + plotH - h, barW, h)}
							fill="var(--accent)"
							stroke={hoverI === i ? 'var(--ink)' : 'none'}
							stroke-width="1"
						/>
					{/if}
					<!-- full-column hit target, keyboard reachable -->
					<rect
						x={xOf(b.from)}
						y={padT}
						width={binW}
						height={plotH}
						fill="transparent"
						tabindex="0"
						role="button"
						aria-label={ondrill ? t('chart.openRequests', { label: binLabel(b) }) : binLabel(b)}
						style:cursor={ondrill ? 'pointer' : undefined}
						onfocus={() => onBinFocus(i)}
						onblur={onleave}
						onclick={() => (ondrill ? ondrill(b, i) : onBinFocus(i))}
						onkeydown={(e) => {
							if (e.key === 'Enter' && ondrill) {
								e.preventDefault();
								ondrill(b, i);
							} else if (e.key === 'Enter' || e.key === ' ') {
								e.preventDefault();
								onBinFocus(i);
							}
						}}
					/>
				{/each}

				{#each [0, 20, 40, 60, 80, 100] as tick (tick)}
					<text
						x={xOf(tick)}
						y={height - 6}
						text-anchor="middle"
						font-size="10"
						fill="var(--ink-2)"
						font-family="var(--font-mono)">{tick}</text
					>
				{/each}
			</svg>

			{#if hoverI !== null && bins[hoverI]}
				{@const b = bins[hoverI]}
				<div
					class="tooltip mono"
					bind:this={tipEl}
					style:left="{tipPos.left}px"
					style:top="{tipPos.top}px"
				>
					<div class="tip-title">
						{t('chart.scoreRange', { from: String(b.from), to: String(b.to) })} · {bandOf(b)}
					</div>
					<div class="tip-row">
						<span class="tip-label">{t('chart.requestsLower')}</span>
						<span class="tip-val">{fmtInt(b.count)}</span>
					</div>
					<div class="tip-row">
						<span class="tip-label">{t('chart.shareLower')}</span>
						<span class="tip-val">{fmtPct(pctOf(b))}</span>
					</div>
				</div>
			{/if}
		</div>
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
		display: flex;
		justify-content: space-between;
		gap: 12px;
		line-height: 1.7;
	}
	.tip-label {
		color: var(--ink-2);
	}
	.tip-val {
		color: var(--ink);
		font-weight: 600;
		font-variant-numeric: tabular-nums;
	}
</style>
