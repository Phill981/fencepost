<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import type { UsagePoint, Verdict } from '$lib/types';
	import { VERDICTS, VERDICT_COLORS, VERDICT_LABELS } from '$lib/types';
	import { clampTooltip, niceMax, stackSegments } from '$lib/utils/chart';
	import { fmtInt, fmtNum, fmtPct, shortDate, shortTime } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let {
		title,
		points,
		height = 220,
		emphasis = null,
		ondrill
	}: {
		title: string;
		points: UsagePoint[];
		height?: number;
		/** optional series to emphasize; the rest recede */
		emphasis?: Verdict | null;
		/** optional drill-down: a column click (verdict null) or a segment click.
		 *  Enter on a focused column drills the column. Without it, clicks only
		 *  pin the tooltip, as before. */
		ondrill?: (d: { index: number; ts: string; verdict: Verdict | null }) => void;
	} = $props();

	/* --- series visibility (legend toggles; all-off impossible) ----------- */
	let hidden: Record<Verdict, boolean> = $state({
		human: false,
		verified_search: false,
		verified_ai_crawler: false,
		unverified_automation: false,
		unknown: false
	});
	const visible = $derived(VERDICTS.filter((v) => !hidden[v]));

	function toggle(v: Verdict) {
		if (!hidden[v] && visible.length === 1) return; // never all-off
		hidden[v] = !hidden[v];
	}

	/* --- geometry (real pixels: the svg is sized to the container) -------- */
	let cw = $state(720);
	const padL = 48;
	const padR = 8;
	const padT = 8;
	const padB = 22;
	const plotW = $derived(Math.max(cw - padL - padR, 40));
	const plotH = $derived(height - padT - padB);
	const n = $derived(Math.max(points.length, 1));
	const slotW = $derived(plotW / n);
	const barW = $derived(Math.min(Math.max(slotW - 2, 1), 24)); // 2px between bars, ≤24px thick
	const maxY = $derived(
		niceMax(Math.max(...points.map((p) => visible.reduce((s, v) => s + p.counts[v], 0)), 1))
	);
	const scale = $derived(plotH / maxY);

	const barX = (i: number) => padL + i * slotW + (slotW - barW) / 2;
	const segsFor = (p: UsagePoint) =>
		stackSegments(
			visible.map((v) => p.counts[v]),
			scale,
			padT + plotH,
			2
		);

	function xLabel(p: UsagePoint): string {
		const spanMs = Date.parse(points[points.length - 1].ts) - Date.parse(points[0].ts);
		return spanMs > 48 * 3600_000 ? shortDate(p.ts) : shortTime(p.ts);
	}

	/** rounded data-end: top corners only, square at the baseline */
	function topPath(x: number, y: number, w: number, h: number): string {
		const r = Math.min(4, h / 2, w / 2);
		return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
	}

	/* --- hover / focus tooltip -------------------------------------------- */
	let hoverI: number | null = $state(null);
	let hoverSeg: Verdict | null = $state(null);
	let pointer = $state({ x: 0, y: 0 });
	let tipEl: HTMLDivElement | undefined = $state();

	const tipPos = $derived.by(() => {
		if (hoverI === null) return { left: 0, top: 0 };
		const w = tipEl?.offsetWidth ?? 200;
		const h = tipEl?.offsetHeight ?? 120;
		return clampTooltip(pointer.x, pointer.y, w, h, cw, height, 12);
	});

	function onmove(e: PointerEvent) {
		const rect = (e.currentTarget as SVGElement).getBoundingClientRect();
		const x = e.clientX - rect.left;
		const y = e.clientY - rect.top;
		if (x < padL || x > padL + plotW || points.length === 0) {
			hoverI = null;
			return;
		}
		const i = Math.min(Math.max(Math.floor((x - padL) / slotW), 0), points.length - 1);
		hoverI = i;
		pointer = { x, y };
		hoverSeg = null;
		for (const s of segsFor(points[i])) {
			if (s.h > 0 && y >= s.y && y <= s.y + s.h) hoverSeg = visible[s.index];
		}
	}
	function onleave() {
		hoverI = null;
		hoverSeg = null;
	}
	/** the visible segment of column `i` under client-y `clientY`, if any */
	function segmentAt(i: number, target: SVGElement, clientY: number): Verdict | null {
		const svg = target.ownerSVGElement ?? target;
		const y = clientY - svg.getBoundingClientRect().top;
		for (const s of segsFor(points[i])) {
			if (s.h > 0 && y >= s.y && y <= s.y + s.h) return visible[s.index];
		}
		return null;
	}
	function onBarClick(e: MouseEvent, i: number) {
		if (!ondrill) {
			onBarFocus(i);
			return;
		}
		const verdict = segmentAt(i, e.currentTarget as SVGElement, e.clientY);
		ondrill({ index: i, ts: points[i].ts, verdict });
	}
	function onBarFocus(i: number) {
		hoverI = i;
		hoverSeg = null;
		pointer = { x: barX(i) + barW / 2, y: padT + plotH / 2 };
	}

	const totalOf = (p: UsagePoint) => visible.reduce((s, v) => s + p.counts[v], 0);
	const pctOf = (p: UsagePoint, v: Verdict) => {
		const sum = totalOf(p);
		return sum === 0 ? 0 : Math.round((p.counts[v] / sum) * 1000) / 10;
	};
	function barLabel(p: UsagePoint): string {
		const parts = visible.map((v) => `${VERDICT_LABELS[v]} ${fmtInt(p.counts[v])}`);
		return t('chart.barLabel', {
			x: xLabel(p),
			parts: parts.join(', '),
			total: fmtInt(totalOf(p))
		});
	}

	function opacityFor(v: Verdict): number {
		if (emphasis === null) return 1;
		return emphasis === v ? 1 : 0.3;
	}

	/* --- table view -------------------------------------------------------- */
	let showTable = $state(false);
	const tickStep = $derived(Math.max(Math.ceil(points.length / 6), 1));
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
						{#each VERDICTS as v (v)}
							<th class="num">{VERDICT_LABELS[v]}</th>
						{/each}
						<th class="num">{t('chart.total')}</th>
					</tr>
				</thead>
				<tbody>
					{#each points as p (p.ts)}
						<tr>
							<td class="mono">{xLabel(p)}</td>
							{#each VERDICTS as v (v)}
								<td class="num">{fmtInt(p.counts[v])}</td>
							{/each}
							<td class="num">
								{fmtInt(VERDICTS.reduce((s, v) => s + p.counts[v], 0))}
							</td>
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
				<!-- grid + y ticks -->
				{#each [0, 0.25, 0.5, 0.75, 1] as f (f)}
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

				<!-- bars -->
				{#each points as p, i (p.ts)}
					{@const segs = segsFor(p)}
					{@const topIdx = segs.reduce((best, s) => (s.h > 0 ? s.index : best), -1)}
					{#each segs as s (s.index)}
						{#if s.h > 0}
							{@const v = visible[s.index]}
							{#if s.index === topIdx}
								<path
									d={topPath(barX(i), s.y, barW, s.h)}
									fill={VERDICT_COLORS[v]}
									opacity={opacityFor(v)}
									stroke={hoverI === i && hoverSeg === v ? 'var(--ink)' : 'none'}
									stroke-width="1"
								/>
							{:else}
								<rect
									x={barX(i)}
									y={s.y}
									width={barW}
									height={s.h}
									fill={VERDICT_COLORS[v]}
									opacity={opacityFor(v)}
									stroke={hoverI === i && hoverSeg === v ? 'var(--ink)' : 'none'}
									stroke-width="1"
								/>
							{/if}
						{/if}
					{/each}
					<!-- full-column hit target, keyboard reachable -->
					<rect
						x={padL + i * slotW}
						y={padT}
						width={slotW}
						height={plotH}
						fill="transparent"
						tabindex="0"
						role="button"
						aria-label={ondrill ? t('chart.openRequests', { label: barLabel(p) }) : barLabel(p)}
						style:cursor={ondrill ? 'pointer' : undefined}
						onfocus={() => onBarFocus(i)}
						onblur={onleave}
						onclick={(e) => onBarClick(e, i)}
						onkeydown={(e) => {
							if (e.key === 'Enter' && ondrill) {
								e.preventDefault();
								ondrill({ index: i, ts: p.ts, verdict: null });
							} else if (e.key === 'Enter' || e.key === ' ') {
								e.preventDefault();
								onBarFocus(i);
							}
						}}
					/>
					{#if i % tickStep === 0}
						<text
							x={barX(i) + barW / 2}
							y={height - 6}
							text-anchor="middle"
							font-size="10"
							fill="var(--ink-2)"
							font-family="var(--font-mono)">{xLabel(p)}</text
						>
					{/if}
				{/each}
			</svg>

			{#if hoverI !== null && points[hoverI]}
				{@const p = points[hoverI]}
				<div
					class="tooltip mono"
					bind:this={tipEl}
					style:left="{tipPos.left}px"
					style:top="{tipPos.top}px"
				>
					<div class="tip-title">{xLabel(p)}</div>
					{#each visible as v (v)}
						<div class="tip-row" class:tip-hot={hoverSeg === v}>
							<span class="key" style:background={VERDICT_COLORS[v]}></span>
							<span class="tip-label">{VERDICT_LABELS[v]}</span>
							<span class="tip-val">{fmtInt(p.counts[v])}</span>
							<span class="tip-pct">{fmtPct(pctOf(p, v))}</span>
						</div>
					{/each}
					<div class="tip-row tip-total">
						<span class="key" style:background="transparent"></span>
						<span class="tip-label">{t('chart.total')}</span>
						<span class="tip-val">{fmtInt(totalOf(p))}</span>
						<span class="tip-pct"></span>
					</div>
				</div>
			{/if}
		</div>
	{/if}

	<figcaption class="legend" aria-label={t('chart.legend')}>
		{#each VERDICTS as v (v)}
			<button
				type="button"
				class="legend-item"
				class:off={hidden[v]}
				aria-pressed={!hidden[v]}
				onclick={() => toggle(v)}
			>
				<span
					class="swatch"
					style:background={hidden[v] ? 'transparent' : VERDICT_COLORS[v]}
					style:border-color={hidden[v] ? 'var(--ink-2)' : VERDICT_COLORS[v]}
				></span>
				{VERDICT_LABELS[v]}
			</button>
		{/each}
	</figcaption>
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
		min-width: 200px;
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
		grid-template-columns: 10px 1fr auto 44px;
		gap: 6px;
		align-items: center;
		line-height: 1.7;
	}
	.tip-hot .tip-label {
		color: var(--ink);
		font-weight: 600;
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
	.tip-pct {
		color: var(--ink-2);
		text-align: right;
		font-variant-numeric: tabular-nums;
	}
	.tip-total {
		border-top: 1px solid var(--border);
		margin-top: 2px;
		padding-top: 2px;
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
		background: none;
		border: none;
		padding: 2px 0;
		cursor: pointer;
	}
	.legend-item.off {
		text-decoration: line-through;
	}
	.swatch {
		width: 10px;
		height: 10px;
		border-radius: 3px;
		border: 1px solid transparent;
		display: inline-block;
	}
</style>
