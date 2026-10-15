<script lang="ts">
	import StatTile from '$lib/components/StatTile.svelte';
	import type { PortfolioSite, PortfolioTotals } from '$lib/api/portfolio';
	import { fmtNum, fmtPct } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let { totals, sites }: { totals: PortfolioTotals; sites: PortfolioSite[] } = $props();

	const monitorCount = $derived(sites.filter((s) => s.mode === 'monitor').length);
	const alerting = $derived(sites.filter((s) => s.alerts24h > 0).length);
</script>

<div class="strip">
	<StatTile label={t('portfolio.sites')} value={String(totals.sites)} />
	<StatTile label={t('portfolio.requests')} value={fmtNum(totals.requests)} />
	<StatTile label={t('portfolio.automated')} value={fmtPct(totals.automatedPct)} />
	<StatTile label={t('portfolio.blocked')} value={fmtNum(totals.blocked)} />
	<StatTile label={t('portfolio.alerting')} value={String(alerting)} />
	<StatTile
		label={t('portfolio.inMonitor')}
		value={t('portfolio.nOf', { n: monitorCount, total: totals.sites })}
	/>
</div>

<style>
	.strip {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
		gap: var(--gutter);
	}
</style>
