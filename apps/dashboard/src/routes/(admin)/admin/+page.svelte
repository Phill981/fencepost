<script lang="ts">
	import LineChart from '$lib/components/LineChart.svelte';
	import StatTile from '$lib/components/StatTile.svelte';
	import BarList from '$lib/admin/BarList.svelte';
	import DataTable from '$lib/admin/DataTable.svelte';
	import Unavailable from '$lib/admin/Unavailable.svelte';
	import { admin, type Breakdown, type Overview, type Unavailable as NA } from '$lib/admin/api';
	import { count, type Column } from '$lib/admin/format';
	import { load } from '$lib/admin/state.svelte';
	import { t, type MessageKey } from '$lib/i18n';
	import { countryName, fmtInt, shortDate } from '$lib/utils/format';

	const data = load(admin.overview());

	type Week = Overview['weekly'][number];
	const weekColumns: Column<Week>[] = [
		{ key: 'week', label: t('admin.weekOf'), value: (r) => r.week },
		{ key: 'users', label: t('admin.newUsers'), value: (r) => r.users, numeric: true },
		{ key: 'orgs', label: t('admin.newOrgs'), value: (r) => r.orgs, numeric: true }
	];

	const GROUPS: { key: keyof Overview; label: MessageKey; fmt?: (k: string) => string }[] = [
		{ key: 'by_plan', label: 'admin.byPlan' },
		{ key: 'by_country', label: 'admin.byCountry', fmt: (k) => countryName(k, k) },
		{ key: 'by_company_size', label: 'admin.byCompanySize' },
		{ key: 'by_role', label: 'admin.byRole' },
		{ key: 'by_goal', label: 'admin.byGoal' },
		{ key: 'by_heard_about', label: 'admin.byHeardAbout' }
	];
	const breakdown = (o: Overview, k: keyof Overview) => o[k] as Breakdown | NA;
</script>

<svelte:head><title>{t('admin.navOverview')} — {t('admin.title')}</title></svelte:head>

<h1 class="page-title">{t('admin.navOverview')}</h1>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then o}
	<div class="tiles">
		<StatTile label={t('admin.users')} value={count(o.users)} />
		<StatTile label={t('admin.orgs')} value={count(o.orgs)} />
		<StatTile label={t('admin.new7d')} value={count(o.new_users_7d)} />
		<StatTile label={t('admin.new30d')} value={count(o.new_users_30d)} />
		<StatTile label={t('admin.active7d')} value={count(o.active_7d)} />
		<StatTile label={t('admin.active30d')} value={count(o.active_30d)} />
	</div>
	{#if o.users_suspended || o.orgs_suspended}
		<p class="muted">
			{t('admin.suspendedCounts', {
				users: fmtInt(o.users_suspended),
				orgs: fmtInt(o.orgs_suspended)
			})}
		</p>
	{/if}

	<section class="panel section">
		<LineChart
			title={t('admin.signupsDaily')}
			labels={o.daily.map((d) => shortDate(d.date))}
			series={[
				{
					key: 'users',
					label: t('admin.newUsers'),
					color: 'var(--cat-2)',
					values: o.daily.map((d) => d.users)
				},
				{
					key: 'orgs',
					label: t('admin.newOrgs'),
					color: 'var(--cat-3)',
					values: o.daily.map((d) => d.orgs)
				}
			]}
			format={(n) => fmtInt(n)}
		/>
	</section>

	<section class="panel section">
		<h2>{t('admin.signupsWeekly')}</h2>
		<DataTable
			columns={weekColumns}
			rows={o.weekly}
			name="signups-weekly"
			label={t('admin.signupsWeekly')}
			key={(r) => r.week}
			sort={{ key: 'week', dir: 'desc' }}
			pageSize={12}
		/>
	</section>

	<div class="grid-3">
		{#each GROUPS as g (g.key)}
			{@const b = breakdown(o, g.key)}
			<section class="panel section">
				<h2>{t(g.label)}</h2>
				{#if b.available}
					<BarList title={t(g.label)} rows={b.rows} unknown={b.unknown} label={g.fmt} />
				{:else}
					<Unavailable reason={b.reason} />
				{/if}
			</section>
		{/each}
	</div>
{:catch e}
	<p role="alert">{e.message}</p>
{/await}
