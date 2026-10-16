<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import { hasUaRotation, metadataApi, type Ja4Row } from '$lib/api/metadata';
	import type { TimeRange } from '$lib/types';
	import { fmtNum, fmtPct } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let { range }: { range: TimeRange } = $props();

	const rowsP = $derived(metadataApi.ja4(range));

	/** t13d1516h2_8daaf6152771_02713d6af862 → t13d1516h2_8d…6af862 */
	function truncMiddle(ja4: string): string {
		if (ja4.length <= 20) return ja4;
		return `${ja4.slice(0, 13)}…${ja4.slice(-6)}`;
	}

	const BAR_W = 96;
	const GAP = 2;

	/** widths of the allow/limit/block segments inside the fixed track */
	function segWidths(v: Ja4Row['verdicts']): number[] {
		const parts = [v.allow, v.limit, v.block];
		const total = parts.reduce((s, n) => s + n, 0);
		const gaps = (parts.filter((n) => n > 0).length - 1) * GAP;
		const usable = Math.max(BAR_W - Math.max(gaps, 0), 0);
		return parts.map((n) => (total === 0 ? 0 : (n / total) * usable));
	}

	const pct = (n: number, r: Ja4Row) => Math.round((n / r.requests) * 100);
	const splitLabel = (r: Ja4Row) =>
		t('meta.split', {
			allow: fmtPct(pct(r.verdicts.allow, r)),
			limit: fmtPct(pct(r.verdicts.limit, r)),
			block: fmtPct(pct(r.verdicts.block, r))
		});
</script>

<section class="panel section">
	<h2>{t('meta.ja4Title')}</h2>
	{#await rowsP}
		<p class="muted" role="status">{t('common.loading')}</p>
	{:then rows}
		<div class="table-wrap panel-inset" use:scrollRegion>
			<table class="data">
				<thead>
					<tr>
						<th>JA4</th>
						<th class="num">{t('meta.requests')}</th>
						<th class="num">{t('meta.uas')}</th>
						<th class="num">{t('meta.families')}</th>
						<th>{t('meta.verdicts')}</th>
						<th><span class="sr-only">{t('meta.uaRotation')}</span></th>
					</tr>
				</thead>
				<tbody>
					{#each rows as r (r.ja4)}
						{@const w = segWidths(r.verdicts)}
						<tr>
							<td class="mono" title={r.ja4}>{truncMiddle(r.ja4)}</td>
							<td class="num">{fmtNum(r.requests)}</td>
							<td class="num">{r.distinctUserAgents}</td>
							<td class="num">{r.distinctFamilies}</td>
							<td>
								<span class="split">
									<span
										class="split-bar"
										role="img"
										aria-label={t('meta.splitLabel', { split: splitLabel(r) })}
										title={splitLabel(r)}
									>
										{#if r.verdicts.allow > 0}
											<span class="seg seg-allow" style:width="{w[0]}px"></span>
										{/if}
										{#if r.verdicts.limit > 0}
											<span class="seg seg-limit" style:width="{w[1]}px"></span>
										{/if}
										{#if r.verdicts.block > 0}
											<span class="seg seg-block" style:width="{w[2]}px"></span>
										{/if}
									</span>
									<span class="mono split-num">
										{pct(r.verdicts.allow, r)}/{pct(r.verdicts.limit, r)}/{pct(r.verdicts.block, r)}
									</span>
								</span>
							</td>
							<td>
								{#if hasUaRotation(r)}
									<span class="badge badge-block">{t('meta.uaRotation')}</span>
								{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
		<p class="muted footnote">
			{t('meta.ja4Note')}
		</p>
	{/await}
</section>

<style>
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
	}
	.table-wrap {
		overflow-x: auto;
	}
	.split {
		display: inline-flex;
		align-items: center;
		gap: 8px;
	}
	.split-bar {
		display: inline-flex;
		gap: 2px;
		width: 96px;
	}
	.seg {
		display: inline-block;
		height: 6px;
		border-radius: 1px;
	}
	.seg-allow {
		background: var(--accent);
	}
	.seg-limit {
		background: var(--warn);
	}
	.seg-block {
		background: var(--block);
	}
	.split-num {
		font-size: var(--text-xs);
		color: var(--ink-2);
		font-variant-numeric: tabular-nums;
	}
	.footnote {
		margin-top: 8px;
		max-width: 64ch;
	}
</style>
