<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import { metadataApi } from '$lib/api/metadata';
	import type { TimeRange } from '$lib/types';
	import { fmtNum, fmtPct } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let { range }: { range: TimeRange } = $props();
	const TYPE_LABEL = $derived({
		datacenter: t('meta.datacenter'),
		residential: t('meta.residential'),
		mobile: t('meta.mobile')
	});

	const rowsP = $derived(metadataApi.asns(range));

	const SPARK_W = 96;
	const SPARK_H = 20;

	/** polyline points for a ~16-point trend, normalized into the spark box */
	function sparkPoints(data: number[]): string {
		if (data.length === 0) return '';
		const max = Math.max(...data, 1);
		const min = Math.min(...data, 0);
		const span = max - min || 1;
		const stepX = SPARK_W / Math.max(data.length - 1, 1);
		return data
			.map(
				(v, i) =>
					`${(i * stepX).toFixed(1)},${(SPARK_H - 2 - ((v - min) / span) * (SPARK_H - 4)).toFixed(1)}`
			)
			.join(' ');
	}
</script>

<section class="panel section">
	<h2>{t('meta.asnTitle')}</h2>
	{#await rowsP}
		<p class="muted" role="status">{t('common.loading')}</p>
	{:then rows}
		<div class="table-wrap panel-inset" use:scrollRegion>
			<table class="data">
				<thead>
					<tr>
						<th>{t('meta.network')}</th>
						<th>{t('meta.type')}</th>
						<th class="num">{t('meta.requests')}</th>
						<th class="num">{t('meta.automated')}</th>
						<th>{t('meta.topFamily')}</th>
						<th>{t('meta.trend')}</th>
					</tr>
				</thead>
				<tbody>
					{#each rows as r (r.asn)}
						<tr>
							<td class="mono">{r.asn} {r.org}</td>
							<td>
								<!-- datacenter origin is an automation signal, so it carries the warn border -->
								<span class="badge" class:badge-warn={r.type === 'datacenter'}
									>{TYPE_LABEL[r.type] ?? r.type}</span
								>
							</td>
							<td class="num">{fmtNum(r.requests)}</td>
							<td class="num">{fmtPct(r.automatedPct)}</td>
							<td class="mono">{r.topFamily}</td>
							<td>
								<svg
									width={SPARK_W}
									height={SPARK_H}
									viewBox="0 0 {SPARK_W} {SPARK_H}"
									role="img"
									aria-label={t('meta.asnTrend', { asn: r.asn })}
								>
									<polyline
										points={sparkPoints(r.trend)}
										fill="none"
										stroke="var(--ink-2)"
										stroke-width="1.5"
										stroke-linejoin="round"
									/>
								</svg>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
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
	td svg {
		display: block;
	}
</style>
