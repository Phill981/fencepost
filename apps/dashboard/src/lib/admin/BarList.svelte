<script lang="ts">
	/* One-series magnitude list: a horizontal bar per category, the value and
	   share as text beside it (the table is the accessible view). */
	import { t } from '$lib/i18n';
	import { fmtInt, fmtPct } from '$lib/utils/format';

	let {
		title,
		rows,
		unknown = 0,
		label = (k: string) => k
	}: {
		title: string;
		rows: { key: string; count: number }[];
		unknown?: number;
		label?: (key: string) => string;
	} = $props();

	const total = $derived(rows.reduce((s, r) => s + r.count, 0) + unknown);
	const max = $derived(Math.max(1, ...rows.map((r) => r.count)));
</script>

<table class="bars">
	<caption class="sr-only">{title}</caption>
	<thead class="sr-only">
		<tr>
			<th scope="col">{t('admin.category')}</th>
			<th scope="col">{t('admin.count')}</th>
			<th scope="col">{t('admin.share')}</th>
		</tr>
	</thead>
	<tbody>
		{#each rows as row (row.key)}
			<tr title={`${label(row.key)}: ${fmtInt(row.count)}`}>
				<th scope="row">
					<span class="name">{label(row.key)}</span>
					<span class="track" aria-hidden="true"
						><span class="bar" style:width={`${(row.count / max) * 100}%`}></span></span
					>
				</th>
				<td class="num mono">{fmtInt(row.count)}</td>
				<td class="num mono muted">{total ? fmtPct((100 * row.count) / total, 0) : '—'}</td>
			</tr>
		{:else}
			<tr><td colspan="3" class="muted">{t('admin.noData')}</td></tr>
		{/each}
		{#if unknown}
			<tr>
				<th scope="row"><span class="name muted">{t('admin.notGiven')}</span></th>
				<td class="num mono">{fmtInt(unknown)}</td>
				<td class="num mono muted">{fmtPct((100 * unknown) / total, 0)}</td>
			</tr>
		{/if}
	</tbody>
</table>

<style>
	.bars {
		width: 100%;
		border-collapse: collapse;
		font-size: var(--text-sm);
	}
	th {
		text-align: left;
		font-weight: 500;
		padding: 5px 0;
	}
	.name {
		display: block;
		margin-bottom: 3px;
	}
	.track {
		display: block;
		height: 8px;
		background: var(--bg-panel);
		border-radius: 4px;
	}
	.bar {
		display: block;
		height: 8px;
		min-width: 2px;
		background: var(--cat-2);
		border-radius: 0 4px 4px 0;
	}
	td.num {
		text-align: right;
		padding-left: 12px;
		white-space: nowrap;
		vertical-align: bottom;
	}
</style>
