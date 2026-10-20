<script lang="ts">
	import { goto } from '$app/navigation';
	import { portfolioApi, type Portfolio, type PortfolioSite } from '$lib/api/portfolio';
	import { switchSite } from '$lib/api/site';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import PortfolioTable from '$lib/components/portfolio/PortfolioTable.svelte';
	import TotalsStrip from '$lib/components/portfolio/TotalsStrip.svelte';
	import ClientReportAction from '$lib/components/whitelabel/ClientReportAction.svelte';
	import { ui } from '$lib/ui.svelte';
	import { t } from '$lib/i18n';
	import UpgradeHint from '$lib/components/UpgradeHint.svelte';
	import { lockedFor } from '$lib/plans/store.svelte';

	let data: Portfolio | null = $state(null);
	const locked = $derived(lockedFor('portfolio'));
	$effect(() => {
		const range = ui.range;
		if (locked) return;
		portfolioApi.portfolio(range).then((p) => (data = p));
	});

	function open(site: PortfolioSite) {
		switchSite(site.id);
		goto('/overview');
	}
</script>

<PageHeader title={t('portfolio.title')}>
	{#snippet action()}
		{#if !locked}<ClientReportAction
				sites={data?.sites ?? []}
				range={ui.range === '30d' ? '30d' : '7d'}
			/>{/if}
	{/snippet}
</PageHeader>

<div class="content p-6">
	{#if locked}
		<UpgradeHint feature="portfolio" />
	{:else if data === null}
		<p class="muted" role="status">{t('portfolio.loading')}</p>
	{:else if data.sites.length === 0}
		<EmptyState title={t('portfolio.empty')} body={t('portfolio.emptyBody')} />
	{:else}
		{#if data.demo}
			<p class="demo notice-row" role="status">{t('portfolio.demo')}</p>
		{/if}
		<TotalsStrip totals={data.totals} sites={data.sites} />
		<p class="hint">
			{t('portfolio.hintBefore')}
			<span class="badge monitor">{t('portfolio.hintMonitor')}</span>
			{t('portfolio.hintMiddle')}
			<em class="would-have">{t('portfolio.hintWould')}</em>{t('portfolio.hintAfter')}
		</p>
		<PortfolioTable sites={data.sites} currentId={ui.siteId} onselect={open} />
	{/if}
</div>

<style>
	.content {
		display: flex;
		flex-direction: column;
		gap: var(--gutter);
	}
	.muted,
	.hint {
		color: var(--ink-2);
		font-size: var(--text-sm);
		margin: 0;
	}
	.demo {
		margin: 0;
		border-left-color: var(--warn);
		color: var(--ink-2);
	}
</style>
