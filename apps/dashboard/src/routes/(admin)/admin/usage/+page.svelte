<script lang="ts">
	import LineChart from '$lib/components/LineChart.svelte';
	import StatTile from '$lib/components/StatTile.svelte';
	import BarList from '$lib/admin/BarList.svelte';
	import DataTable from '$lib/admin/DataTable.svelte';
	import Unavailable from '$lib/admin/Unavailable.svelte';
	import { admin, type Usage } from '$lib/admin/api';
	import { count, pct, usdMicros, type Column } from '$lib/admin/format';
	import { load } from '$lib/admin/state.svelte';
	import { t } from '$lib/i18n';
	import { fmtInt, fmtNum, shortDate } from '$lib/utils/format';

	const data = load(admin.usage());

	type Top = Usage['top_sites'][number];
	const topColumns: Column<Top>[] = [
		{ key: 'site', label: t('admin.site'), value: (r) => r.site },
		{ key: 'org', label: t('admin.org'), value: (r) => r.org },
		{ key: 'plan', label: t('admin.plan'), value: (r) => r.plan },
		{ key: 'decisions', label: t('admin.requests30d'), value: (r) => r.decisions, numeric: true }
	];
	type Near = Usage['near_limit'][number];
	const nearColumns: Column<Near>[] = [
		{ key: 'org', label: t('admin.org'), value: (r) => r.org },
		{ key: 'plan', label: t('admin.plan'), value: (r) => r.plan },
		{ key: 'decisions', label: t('admin.requestsMonth'), value: (r) => r.decisions, numeric: true },
		{ key: 'included', label: t('admin.included'), value: (r) => r.included, numeric: true },
		{ key: 'pct', label: t('admin.ofLimit'), value: (r) => r.pct, numeric: true }
	];
</script>

<svelte:head><title>{t('admin.navUsage')} — {t('admin.title')}</title></svelte:head>

<h1 class="page-title">{t('admin.navUsage')}</h1>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then u}
	<div class="tiles">
		<StatTile label={t('admin.requests30d')} value={count(u.decisions_30d)} />
		{#if u.crawl_ledger.available}
			<StatTile label={t('admin.ppcBillable')} value={usdMicros(u.crawl_ledger.billable_micros)} />
			<StatTile
				label={t('admin.ppcCommission', { pct: String(u.crawl_ledger.commission_pct) })}
				value={usdMicros(u.crawl_ledger.commission_micros)}
			/>
		{/if}
	</div>

	<section class="panel section">
		<LineChart
			title={t('admin.requestsDaily')}
			labels={u.daily.map((d) => shortDate(d.date))}
			series={[
				{
					key: 'decisions',
					label: t('admin.requests'),
					color: 'var(--cat-2)',
					values: u.daily.map((d) => d.decisions)
				}
			]}
			format={(n) => fmtNum(n)}
		/>
	</section>

	<div class="grid-2">
		<section class="panel section">
			<h2>{t('admin.requestsByPlan')}</h2>
			<BarList
				title={t('admin.requestsByPlan')}
				rows={u.by_plan.map((p) => ({ key: p.plan, count: p.decisions }))}
			/>
		</section>
		<section class="panel section">
			<h2>{t('admin.ppcTitle')}</h2>
			{#if u.crawl_ledger.available}
				<dl class="kv">
					{#each Object.entries(u.crawl_ledger.requests) as [outcome, n] (outcome)}
						<dt class="mono">{outcome}</dt>
						<dd class="mono">
							{fmtInt(n)} · {usdMicros(u.crawl_ledger.amount_micros[outcome] ?? 0)}
						</dd>
					{/each}
				</dl>
				<p class="note-line">{t('admin.ppcNote')}</p>
			{:else}
				<Unavailable reason={u.crawl_ledger.reason} />
			{/if}
		</section>
	</div>

	<section class="panel section">
		<h2>{t('admin.topSites')}</h2>
		<DataTable
			columns={topColumns}
			rows={u.top_sites}
			name="top-sites"
			label={t('admin.topSites')}
			key={(r) => r.site_id}
			sort={{ key: 'decisions', dir: 'desc' }}
		>
			{#snippet cell(row, c)}
				{#if c.key === 'org'}<a href={`/admin/orgs/${row.org_id}`}>{row.org}</a
					>{:else if c.key === 'decisions'}{count(row.decisions)}{:else}{c.value(row)}{/if}
			{/snippet}
		</DataTable>
	</section>

	<section class="panel section">
		<h2>{t('admin.nearLimit', { pct: String(u.near_limit_pct) })}</h2>
		<DataTable
			columns={nearColumns}
			rows={u.near_limit}
			name="near-limit"
			label={t('admin.nearLimit', { pct: String(u.near_limit_pct) })}
			key={(r) => r.org_id}
			sort={{ key: 'pct', dir: 'desc' }}
		>
			{#snippet cell(row, c)}
				{#if c.key === 'org'}<a href={`/admin/orgs/${row.org_id}`}>{row.org}</a
					>{:else if c.key === 'pct'}{pct(row.pct)}{:else if c.numeric}{count(
						c.value(row) as number
					)}{:else}{c.value(row)}{/if}
			{/snippet}
		</DataTable>
	</section>
{:catch e}
	<p role="alert">{e.message}</p>
{/await}
