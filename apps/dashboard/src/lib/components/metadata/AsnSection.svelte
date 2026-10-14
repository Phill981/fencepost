<script lang="ts">
	import { metadataApi } from '$lib/api/metadata';
	import type { TimeRange } from '$lib/types';
	import { fmtNum } from '$lib/utils/format';

	let { range }: { range: TimeRange } = $props();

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
	<h2>Which networks</h2>
	{#await rowsP}
		<p class="muted">Loading…</p>
	{:then rows}
		<div class="table-wrap panel-inset">
			<table class="data">
				<thead>
					<tr>
						<th>Network</th>
						<th>Type</th>
						<th class="num">Requests</th>
						<th class="num">Automated</th>
						<th>Top family</th>
						<th>Trend</th>
					</tr>
				</thead>
				<tbody>
					{#each rows as r (r.asn)}
						<tr>
							<td class="mono">{r.asn} {r.org}</td>
							<td>
								<!-- datacenter origin is an automation signal, so it carries the warn border -->
								<span class="badge" class:badge-warn={r.type === 'datacenter'}>{r.type}</span>
							</td>
							<td class="num">{fmtNum(r.requests)}</td>
							<td class="num">{r.automatedPct}%</td>
							<td class="mono">{r.topFamily}</td>
							<td>
								<svg
									width={SPARK_W}
									height={SPARK_H}
									viewBox="0 0 {SPARK_W} {SPARK_H}"
									role="img"
									aria-label="request trend for {r.asn}"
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
