<script lang="ts">
	import type { Verdict } from '$lib/types';
	import { VERDICTS, VERDICT_COLORS, VERDICT_LABELS } from '$lib/types';
	import { t } from '$lib/i18n';
	import { fmtInt, fmtPct } from '$lib/utils/format';

	let {
		counts,
		label,
		ondrill
	}: {
		counts: Record<Verdict, number>;
		/** what this bar describes, e.g. the route pattern (for the tooltip title) */
		label: string;
		/** optional drill-down: a segment click passes its class; Enter on the
		 *  focused bar passes null. Without it, clicks only show the tooltip. */
		ondrill?: (verdict: Verdict | null) => void;
	} = $props();

	const total = $derived(VERDICTS.reduce((s, v) => s + counts[v], 0));
	const pct = (v: Verdict) => (total === 0 ? 0 : (counts[v] / total) * 100);
	const pctLabel = (v: Verdict) =>
		fmtPct(total === 0 ? 0 : Math.round((counts[v] / total) * 1000) / 10);

	/* Fixed-position tooltip so the table's overflow container never clips it. */
	let hover = $state(false);
	let tip = $state({ left: 0, top: 0 });
	let tipEl: HTMLDivElement | undefined = $state();

	function place(clientX: number, clientY: number) {
		const w = tipEl?.offsetWidth ?? 190;
		const h = tipEl?.offsetHeight ?? 120;
		let left = clientX + 12;
		if (left + w > window.innerWidth - 4) left = clientX - 12 - w;
		let top = clientY - h - 12;
		if (top < 4) top = clientY + 12;
		tip = { left: Math.max(left, 4), top: Math.max(top, 4) };
	}
	function onmove(e: PointerEvent) {
		hover = true;
		place(e.clientX, e.clientY);
	}
	function onfocus(e: FocusEvent) {
		hover = true;
		const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
		place(r.left + r.width / 2, r.top);
	}
	function hide() {
		hover = false;
	}

	const aria = $derived.by(() => {
		const text =
			`${label}: ` + VERDICTS.map((v) => `${VERDICT_LABELS[v]} ${pctLabel(v)}`).join(', ');
		return ondrill ? t('chart.openRequests', { label: text }) : text;
	});

	function segmentOf(target: EventTarget | null): Verdict | null {
		const v = (target as HTMLElement | null)?.dataset?.verdict;
		return v && (VERDICTS as string[]).includes(v) ? (v as Verdict) : null;
	}
</script>

<span
	class="mini"
	role="button"
	aria-label={aria}
	tabindex="0"
	onpointermove={onmove}
	onpointerleave={hide}
	{onfocus}
	onblur={hide}
	class:drill={!!ondrill}
	onclick={(e) => {
		e.stopPropagation();
		if (ondrill) ondrill(segmentOf(e.target));
		else hover = true;
	}}
	onkeydown={(e) => {
		if (e.key === 'Enter' && ondrill) {
			e.preventDefault();
			ondrill(null);
		} else if (e.key === 'Enter' || e.key === ' ') {
			e.preventDefault();
			hover = true;
		}
	}}
>
	{#each VERDICTS as v (v)}
		{#if counts[v] > 0}
			<span
				class="seg"
				data-verdict={v}
				style:width="{pct(v)}%"
				style:background={VERDICT_COLORS[v]}
			></span>
		{/if}
	{/each}
</span>

{#if hover}
	<div class="tooltip mono" bind:this={tipEl} style:left="{tip.left}px" style:top="{tip.top}px">
		<div class="tip-title">{label}</div>
		{#each VERDICTS as v (v)}
			<div class="tip-row">
				<span class="key" style:background={VERDICT_COLORS[v]}></span>
				<span class="tip-label">{VERDICT_LABELS[v]}</span>
				<span class="tip-val">{fmtInt(counts[v])}</span>
				<span class="tip-pct">{pctLabel(v)}</span>
			</div>
		{/each}
	</div>
{/if}

<style>
	.mini {
		display: inline-flex;
		gap: 2px; /* the surface gap between segments */
		width: 140px;
		height: 8px;
		border-radius: 2px;
		overflow: hidden;
		vertical-align: middle;
	}
	.mini.drill {
		cursor: pointer;
	}
	.seg {
		display: inline-block;
		height: 100%;
		min-width: 1px;
		border-radius: 1px;
	}
	.tooltip {
		position: fixed;
		z-index: 50;
		min-width: 190px;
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
</style>
