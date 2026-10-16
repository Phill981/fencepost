<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import { metadataApi } from '$lib/api/metadata';
	import type { TimeRange } from '$lib/types';
	import { countryName, fmtNum, fmtPct } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let { range }: { range: TimeRange } = $props();

	const rowsP = $derived(metadataApi.geo(range));
</script>

<section class="panel section">
	<h2>{t('meta.geoTitle')}</h2>
	{#await rowsP}
		<p class="muted" role="status">{t('common.loading')}</p>
	{:then rows}
		{@const maxShare = Math.max(...rows.map((r) => r.sharePct), 1)}
		<div class="table-wrap panel-inset" use:scrollRegion>
			<table class="data">
				<thead>
					<tr>
						<th>{t('meta.country')}</th>
						<th class="num">{t('meta.requests')}</th>
						<th>{t('meta.share')}</th>
						<th class="num">{t('meta.automated')}</th>
						<th>{t('meta.topFamily')}</th>
					</tr>
				</thead>
				<tbody>
					{#each rows as r (r.code)}
						<tr>
							<td
								><span class="mono code">{r.code}</span>
								<span class="name">{countryName(r.code, r.name)}</span></td
							>
							<td class="num">{fmtNum(r.requests)}</td>
							<td>
								<span class="share">
									<span class="bar-track" aria-hidden="true">
										<span class="bar-fill" style:width="{(r.sharePct / maxShare) * 100}%"></span>
									</span>
									<span class="mono share-num">{fmtPct(r.sharePct)}</span>
								</span>
							</td>
							<td class="num">{fmtPct(r.automatedPct)}</td>
							<td class="mono">{r.topFamily}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
		<p class="muted footnote">
			{t('meta.geoNote')}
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
	.code {
		color: var(--ink);
	}
	.name {
		color: var(--ink-2);
		font-size: var(--text-sm);
	}
	.share {
		display: inline-flex;
		align-items: center;
		gap: 8px;
	}
	.bar-track {
		display: inline-block;
		width: 96px;
		height: 4px;
		background: var(--bg-panel);
		border-radius: 1px;
	}
	.bar-fill {
		display: block;
		height: 4px;
		background: var(--cat-1);
		border-radius: 1px;
	}
	.share-num {
		font-size: var(--text-xs);
		color: var(--ink-2);
		font-variant-numeric: tabular-nums;
		min-width: 44px;
		text-align: right;
	}
	.footnote {
		margin-top: 8px;
	}
</style>
