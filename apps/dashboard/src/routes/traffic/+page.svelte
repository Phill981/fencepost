<script lang="ts">
	import { api } from '$lib/api';
	import Badge from '$lib/components/Badge.svelte';
	import Drawer from '$lib/components/Drawer.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import type { TrafficEntry, Verdict } from '$lib/types';
	import { VERDICTS } from '$lib/types';
	import { ui } from '$lib/ui.svelte';
	import { downloadCsv, toCsv } from '$lib/utils/csv';
	import { timeAgo } from '$lib/utils/format';

	let rows: TrafficEntry[] = $state([]);
	let query = $state('');
	let verdictFilter: Verdict | 'all' = $state('all');

	$effect(() => {
		api.traffic(ui.range).then((r) => (rows = r));
	});

	const filtered = $derived(
		rows.filter((r) => {
			if (verdictFilter !== 'all' && r.verdict !== verdictFilter) return false;
			if (!query) return true;
			const q = query.toLowerCase();
			return (
				r.family.toLowerCase().includes(q) ||
				r.route.toLowerCase().includes(q) ||
				r.asn.toLowerCase().includes(q) ||
				r.country.toLowerCase().includes(q)
			);
		})
	);

	let selected: TrafficEntry | null = $state(null);
	let drawerOpen = $state(false);

	function openRow(r: TrafficEntry) {
		selected = r;
		drawerOpen = true;
	}

	function exportCsv() {
		downloadCsv(
			`fencepost-traffic-${ui.range}.csv`,
			toCsv(filtered, [
				{ header: 'timestamp', value: (r) => r.ts },
				{ header: 'family', value: (r) => r.family },
				{ header: 'verdict', value: (r) => r.verdict },
				{ header: 'route', value: (r) => r.route },
				{ header: 'asn', value: (r) => r.asn },
				{ header: 'country', value: (r) => r.country },
				{ header: 'score', value: (r) => r.score },
				{ header: 'action', value: (r) => r.action }
			])
		);
	}
</script>

<PageHeader title="Traffic">
	{#snippet action()}
		<button class="btn" onclick={exportCsv} disabled={filtered.length === 0}>Export CSV</button>
	{/snippet}
</PageHeader>

<div class="content p-6">
	<div class="filters">
		<input
			class="input mono"
			style="width: 280px;"
			type="search"
			placeholder="/ filter by family, route, ASN, country"
			data-search
			bind:value={query}
		/>
		<select class="input" bind:value={verdictFilter} aria-label="Verdict filter">
			<option value="all">all verdicts</option>
			{#each VERDICTS as v (v)}
				<option value={v}>{v.replaceAll('_', ' ')}</option>
			{/each}
		</select>
		<small>{filtered.length} of {rows.length} sampled requests</small>
	</div>

	{#if rows.length === 0}
		<EmptyState
			title="No traffic recorded"
			body="Fencepost samples classified requests from your SDK. Install it to start seeing who is crawling you."
		/>
	{:else}
		<div class="panel-inset" style="overflow-x: auto;">
			<table class="data">
				<thead>
					<tr>
						<th>Seen</th>
						<th>Family</th>
						<th>Verdict</th>
						<th>Route</th>
						<th>ASN</th>
						<th>Cty</th>
						<th class="num">Score</th>
						<th>Rate</th>
						<th>Action</th>
					</tr>
				</thead>
				<tbody>
					{#each filtered as r (r.id)}
						<tr
							class="clickable"
							class:active={selected?.id === r.id && drawerOpen}
							onclick={() => openRow(r)}
						>
							<td class="mono">{timeAgo(r.ts)}</td>
							<td class="mono">{r.family}</td>
							<td><Badge verdict={r.verdict} /></td>
							<td class="mono">{r.route}</td>
							<td class="mono">{r.asn}</td>
							<td class="mono">{r.country}</td>
							<td class="num">{r.score.toFixed(2)}</td>
							<td><Sparkline data={r.sparkline} width={72} height={16} /></td>
							<td><Badge action={r.action} wouldHave={r.monitor} /></td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</div>

<Drawer bind:open={drawerOpen} title={selected ? `${selected.family} · ${selected.route}` : ''}>
	{#if selected}
		<h2 style="margin-bottom: 8px;">Policy fired</h2>
		<p class="panel policy mono" class:monitor={selected.monitor}>
			{selected.policyFired}
			{#if selected.monitor}<span class="would-have">
					— monitor mode, request was allowed</span
				>{/if}
		</p>

		<h2 style="margin: 16px 0 8px;">Signals</h2>
		<div class="panel-inset">
			<table class="data">
				<thead>
					<tr><th>Signal</th><th>Value</th><th class="num">Weight</th></tr>
				</thead>
				<tbody>
					{#each selected.signals as s (s.name)}
						<tr>
							<td class="mono">{s.name}</td>
							<td class="mono" style="white-space: normal;">{s.value}</td>
							<td class="num" style:color={s.weight > 0 ? 'var(--warn)' : 'var(--accent)'}>
								{s.weight > 0 ? '+' : ''}{s.weight.toFixed(2)}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>

		<dl class="meta mono">
			<dt>request id</dt>
			<dd>{selected.id}</dd>
			<dt>timestamp</dt>
			<dd>{selected.ts}</dd>
			<dt>verdict</dt>
			<dd>{selected.verdict}</dd>
			<dt>asn</dt>
			<dd>{selected.asn}</dd>
		</dl>
	{/if}
</Drawer>

<style>
	.filters {
		display: flex;
		align-items: center;
		gap: 8px;
		margin-bottom: var(--gutter);
	}
	.policy {
		padding: 8px 12px;
	}
	.meta {
		margin-top: 16px;
		font-size: var(--text-xs);
		display: grid;
		grid-template-columns: auto 1fr;
		gap: 4px 16px;
	}
	.meta dt {
		color: var(--ink-2);
	}
</style>
