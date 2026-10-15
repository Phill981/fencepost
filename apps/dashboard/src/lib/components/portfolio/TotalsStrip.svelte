<script lang="ts">
	import StatTile from '$lib/components/StatTile.svelte';
	import type { PortfolioSite, PortfolioTotals } from '$lib/api/portfolio';
	import { fmtNum } from '$lib/utils/format';

	let { totals, sites }: { totals: PortfolioTotals; sites: PortfolioSite[] } = $props();

	const monitorCount = $derived(sites.filter((s) => s.mode === 'monitor').length);
	const alerting = $derived(sites.filter((s) => s.alerts24h > 0).length);
</script>

<div class="strip">
	<StatTile label="Sites" value={String(totals.sites)} />
	<StatTile label="Requests" value={fmtNum(totals.requests)} />
	<StatTile label="Automated" value="{totals.automatedPct}%" />
	<StatTile label="Blocked" value={fmtNum(totals.blocked)} />
	<StatTile label="Sites alerting (24h)" value={String(alerting)} />
	<StatTile label="In monitor mode" value="{monitorCount} of {totals.sites}" />
</div>

<style>
	.strip {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
		gap: var(--gutter);
	}
</style>
