<script lang="ts">
	import StatTile from '$lib/components/StatTile.svelte';
	import DataTable from '$lib/admin/DataTable.svelte';
	import Unavailable from '$lib/admin/Unavailable.svelte';
	import { admin, type Revenue } from '$lib/admin/api';
	import { count, eur, usdMicros, type Column } from '$lib/admin/format';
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
	type PpcRow = Extract<Revenue['pay_per_crawl'], { available: true }>['months'][number];
	const ppcColumns = (pct: number): Column<PpcRow>[] => [
		{ key: 'month', label: t('admin.ppcMonth'), value: (r) => r.month },
		{
			key: 'requests',
			label: t('admin.ppcBillableRequests'),
			value: (r) => r.requests,
			numeric: true
		},
		{ key: 'gross', label: t('admin.ppcGross'), value: (r) => r.gross_micros / 1e6, numeric: true },
		{
			key: 'commission',
			label: t('admin.ppcCommissionCol', { pct: String(pct) }),
			value: (r) => r.commission_micros / 1e6,
			numeric: true
		},
		{ key: 'sites', label: t('admin.ppcSites'), value: (r) => r.sites, numeric: true }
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

	<section class="panel section ppc" data-testid="ppc-months">
		<div class="head-row">
			<h2>{t('admin.ppcMonthsTitle')}</h2>
			{#if r.test_mode}<span class="badge badge-warn">{t('admin.testModeLong')}</span>{/if}
		</div>
		{#if r.pay_per_crawl.available}
			<DataTable
				columns={ppcColumns(r.pay_per_crawl.commission_pct)}
				rows={r.pay_per_crawl.months}
				name="pay-per-crawl-months"
				label={t('admin.ppcMonthsTitle')}
				key={(m) => m.month}
			>
				{#snippet cell(row, c)}
					{#if c.key === 'gross'}{usdMicros(
							row.gross_micros
						)}{:else if c.key === 'commission'}{usdMicros(
							row.commission_micros
						)}{:else if c.key === 'requests'}{count(row.requests)}{:else}{c.value(row)}{/if}
				{/snippet}
			</DataTable>
		{:else}
			<Unavailable reason={r.pay_per_crawl.reason} />
		{/if}
		<p class="note-line">{t('admin.ppcMonthsNote')}</p>
	</section>
{:catch e}
	<h1 class="page-title">{t('admin.navRevenue')}</h1>
	<p role="alert">{e.message}</p>
{/await}
