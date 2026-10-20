<script lang="ts">
	import { fmtRate, fmtRevenue, monetizeApi, type MonetizeView } from '$lib/api/monetize';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import StatTile from '$lib/components/StatTile.svelte';
	import BetaBanner from '$lib/components/monetize/BetaBanner.svelte';
	import HowItWorks from '$lib/components/monetize/HowItWorks.svelte';
	import LedgerTable from '$lib/components/monetize/LedgerTable.svelte';
	import PricingSummary from '$lib/components/monetize/PricingSummary.svelte';
	import StatementsPanel from '$lib/components/monetize/StatementsPanel.svelte';
	import { ui } from '$lib/ui.svelte';
	import { fmtNum } from '$lib/utils/format';
	import { t } from '$lib/i18n';
	import UpgradeHint from '$lib/components/UpgradeHint.svelte';
	import { commissionNote } from '$lib/marketing/pricing';
	import { lockedFor } from '$lib/plans/store.svelte';

	let view = $state<MonetizeView | null>(null);
	const locked = $derived(lockedFor('pay_per_crawl'));

	$effect(() => {
		if (locked) return;
		monetizeApi.view(ui.range).then((v) => (view = v));
	});
</script>

<PageHeader title={t('ppc.title')}>
	{#snippet action()}
		<a href="/policies" class="btn" style="text-decoration: none;">{t('ppc.setPrices')}</a>
	{/snippet}
</PageHeader>

<div class="content grid grid-cols-12 gap-4 p-6">
	{#if locked}
		<div class="col-span-12"><UpgradeHint feature="pay_per_crawl" /></div>
		<p class="col-span-12 lede">{t('ppc.lede')}</p>
		<p class="col-span-12 lede" data-testid="commission">{commissionNote()}</p>
	{:else if !view}
		<p class="col-span-12 muted mono" role="status">{t('ppc.loading')}</p>
	{:else}
		<div class="col-span-12">
			<BetaBanner note={view.betaNote} demo={view.demo} />
		</div>
		{#if view.note}
			<p class="col-span-12 note mono" role="status">{view.note}</p>
		{/if}

		<p class="col-span-12 lede">
			{t('ppc.lede')}
		</p>
		<p class="col-span-12 lede commission" data-testid="commission">{commissionNote()}</p>

		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label={t('ppc.wouldBeBilled')} value={fmtRevenue(view.totals.revenueUsd)} />
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label={t('ppc.charged')} value={fmtNum(view.totals.charged)} />
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label={t('ppc.declined')} value={fmtNum(view.totals.declined402)} />
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label={t('ppc.acceptRate')} value={fmtRate(view.totals.acceptRate)} />
		</div>
		{#if view.totals.wouldCharge > 0}
			<p class="col-span-12 lede would">
				{t('ppc.monitorMore', {
					n: fmtNum(view.totals.wouldCharge),
					revenue: fmtRevenue(view.totals.wouldRevenueUsd)
				})}
			</p>
		{/if}

		<div class="col-span-12">
			<HowItWorks protocol={view.protocol} />
		</div>

		<div class="col-span-12 lg:col-span-5">
			<PricingSummary pricing={view.pricing} />
		</div>

		<section class="col-span-12 lg:col-span-7 panel section">
			<h2>{t('ppc.ledgerTitle')}</h2>
			{#if view.perFamily.length === 0}
				<p class="muted">
					{t('ppc.noLedger')}
				</p>
			{:else}
				<LedgerTable rows={view.perFamily} />
			{/if}
		</section>

		<div class="col-span-12">
			<StatementsPanel />
		</div>
	{/if}
</div>

<style>
	.content {
		align-content: start;
	}
	.lede {
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.would {
		color: var(--ink-2);
		font-style: italic;
	}
	.note {
		font-size: var(--text-xs);
		color: var(--warn);
	}
	.section h2 {
		margin-bottom: 12px;
	}
</style>
