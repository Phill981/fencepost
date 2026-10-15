<script lang="ts">
	import { fmtRate, fmtRevenue, monetizeApi, type MonetizeView } from '$lib/api/monetize';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import StatTile from '$lib/components/StatTile.svelte';
	import BetaBanner from '$lib/components/monetize/BetaBanner.svelte';
	import HowItWorks from '$lib/components/monetize/HowItWorks.svelte';
	import LedgerTable from '$lib/components/monetize/LedgerTable.svelte';
	import PricingSummary from '$lib/components/monetize/PricingSummary.svelte';
	import { ui } from '$lib/ui.svelte';
	import { fmtNum } from '$lib/utils/format';

	let view = $state<MonetizeView | null>(null);

	$effect(() => {
		monetizeApi.view(ui.range).then((v) => (view = v));
	});
</script>

<PageHeader title="Pay-per-crawl · beta">
	{#snippet action()}
		<a href="/policies" class="btn" style="text-decoration: none;">Set prices</a>
	{/snippet}
</PageHeader>

<div class="content grid grid-cols-12 gap-4 p-6">
	{#if !view}
		<p class="col-span-12 muted mono">loading…</p>
	{:else}
		<div class="col-span-12">
			<BetaBanner note={view.betaNote} demo={view.demo} />
		</div>
		{#if view.note}
			<p class="col-span-12 note mono" role="status">{view.note}</p>
		{/if}

		<p class="col-span-12 lede">
			Make AI pay for your content: verified AI crawlers get an HTTP 402 with your price until they
			agree to pay it. Earnings shown are what would be billed.
		</p>

		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label="Would be billed" value={fmtRevenue(view.totals.revenueUsd)} />
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label="Charged requests" value={fmtNum(view.totals.charged)} />
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label="Declined (HTTP 402)" value={fmtNum(view.totals.declined402)} />
		</div>
		<div class="col-span-12 sm:col-span-6 md:col-span-3">
			<StatTile label="Accept rate" value={fmtRate(view.totals.acceptRate)} />
		</div>
		{#if view.totals.wouldCharge > 0}
			<p class="col-span-12 lede would">
				Monitor mode: {fmtNum(view.totals.wouldCharge)} more requests would have been priced (≈
				{fmtRevenue(view.totals.wouldRevenueUsd)}). Switch those rules to enforce to start sending
				402s.
			</p>
		{/if}

		<div class="col-span-12">
			<HowItWorks protocol={view.protocol} />
		</div>

		<div class="col-span-12 lg:col-span-5">
			<PricingSummary pricing={view.pricing} />
		</div>

		<section class="col-span-12 lg:col-span-7 panel section">
			<h2>Ledger by crawler family</h2>
			{#if view.perFamily.length === 0}
				<p class="muted">
					No priced request in the selected range. Once a charge rule matches a verified AI crawler,
					its 402s and charged requests show up here.
				</p>
			{:else}
				<LedgerTable rows={view.perFamily} />
			{/if}
		</section>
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
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
	}
</style>
