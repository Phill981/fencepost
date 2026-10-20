<script lang="ts">
	import StatTile from '$lib/components/StatTile.svelte';
	import DataTable from '$lib/admin/DataTable.svelte';
	import Unavailable from '$lib/admin/Unavailable.svelte';
	import { admin, type Revenue } from '$lib/admin/api';
	import { count, eur, type Column } from '$lib/admin/format';
	import { load } from '$lib/admin/state.svelte';
	import { t } from '$lib/i18n';

	const data = load(admin.revenue());

	type PlanRow = Revenue['by_plan'][number];
	const planColumns: Column<PlanRow>[] = [
		{ key: 'plan', label: t('admin.plan'), value: (r) => r.plan },
		{ key: 'subs', label: t('admin.subscriptions'), value: (r) => r.subscriptions, numeric: true },
		{ key: 'mrr', label: t('admin.mrrCents'), value: (r) => r.mrr_cents / 100, numeric: true }
	];
	type InvRow = { status: string; count: number; amount_cents: number };
	const invoiceColumns: Column<InvRow>[] = [
		{ key: 'status', label: t('admin.status'), value: (r) => r.status },
		{ key: 'count', label: t('admin.count'), value: (r) => r.count, numeric: true },
		{
			key: 'amount',
			label: t('admin.amountEur'),
			value: (r) => r.amount_cents / 100,
			numeric: true
		}
	];
</script>

<svelte:head><title>{t('admin.navRevenue')} — {t('admin.title')}</title></svelte:head>

{#await data}
	<h1 class="page-title">{t('admin.navRevenue')}</h1>
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then r}
	<div class="head-row">
		<h1 class="page-title">{t('admin.navRevenue')}</h1>
		{#if r.test_mode}<span class="badge badge-warn">{t('admin.testModeLong')}</span>{/if}
	</div>
	<div class="tiles">
		<StatTile label={t('admin.mrr')} value={eur(r.mrr_cents)} />
		<StatTile label={t('admin.arr')} value={eur(r.arr_cents)} />
		<StatTile label={t('admin.activeSubs')} value={count(r.subscriptions.active)} />
		<StatTile label={t('admin.pastDue')} value={count(r.subscriptions.past_due)} />
		<StatTile label={t('admin.churnScheduled')} value={count(r.cancel_at_period_end)} />
		<StatTile label={t('admin.canceled')} value={count(r.subscriptions.canceled)} />
		<StatTile label={t('admin.trialsRunning')} value={count(r.trials.running)} />
		<StatTile label={t('admin.trialsConverted')} value={count(r.trials.converted)} />
		<StatTile label={t('admin.trialsExpired')} value={count(r.trials.expired)} />
		<StatTile label={t('admin.inGrace')} value={count(r.in_grace)} />
		<StatTile label={t('admin.overageProjected')} value={eur(r.overage.projected_month_cents)} />
	</div>
	<p class="note-line">{t('admin.revenueNote', { started: String(r.trials.started) })}</p>

	<div class="grid-2">
		<section class="panel section">
			<h2>{t('admin.mrrByPlan')}</h2>
			<DataTable
				columns={planColumns}
				rows={r.by_plan}
				name="mrr-by-plan"
				label={t('admin.mrrByPlan')}
				key={(p) => p.plan}
			>
				{#snippet cell(row, c)}
					{#if c.key === 'mrr'}{eur(row.mrr_cents)}{#if row.price_from}<span class="muted">
								{t('admin.fromPrice')}</span
							>{/if}{:else}{c.value(row)}{/if}
				{/snippet}
			</DataTable>
		</section>
		<section class="panel section">
			<h2>{t('admin.invoices')}</h2>
			{#if r.invoices.available}
				<DataTable
					columns={invoiceColumns}
					rows={Object.entries(r.invoices.by_status).map(([status, v]) => ({ status, ...v }))}
					name="invoices"
					label={t('admin.invoices')}
					key={(i) => i.status}
				/>
				<p class="note-line">
					{t('admin.invoicedOverage', { amount: eur(r.invoices.overage_cents) })}
				</p>
			{:else}
				<Unavailable reason={r.invoices.reason} />
			{/if}
		</section>
	</div>
{:catch e}
	<h1 class="page-title">{t('admin.navRevenue')}</h1>
	<p role="alert">{e.message}</p>
{/await}
