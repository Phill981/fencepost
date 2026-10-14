<script lang="ts">
	import { api } from '$lib/api';
	import Badge from '$lib/components/Badge.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import StackedBar from '$lib/components/StackedBar.svelte';
	import StatTile from '$lib/components/StatTile.svelte';
	import { ui } from '$lib/ui.svelte';
	import { fmtNum, fmtPct, fmtUsd, timeAgo } from '$lib/utils/format';

	const statsP = $derived(api.overviewStats(ui.range));
	const seriesP = $derived(api.verdictSeries(ui.range));
	const familiesP = api.families();
	const recentP = api.recentFamilies();
</script>

<PageHeader title="Overview">
	{#snippet action()}
		<a href="/traffic" class="btn" style="text-decoration: none;">Open traffic</a>
	{/snippet}
</PageHeader>

<div class="content grid grid-cols-12 gap-4 p-6">
	{#await statsP then s}
		<div class="col-span-3">
			<StatTile label="Requests" value={fmtNum(s.requests)} delta={s.deltas.requests} />
		</div>
		<div class="col-span-3">
			<StatTile
				label="Automated"
				value={fmtPct(s.automatedPct)}
				delta={s.deltas.automatedPct}
				deltaGood={false}
			/>
		</div>
		<div class="col-span-3">
			<StatTile label="Blocked" value={fmtNum(s.blocked)} delta={s.deltas.blocked} />
		</div>
		<div class="col-span-3">
			<StatTile
				label="Est. cost saved"
				value={fmtUsd(s.costSavedUsd)}
				delta={s.deltas.costSavedUsd}
			/>
		</div>
	{/await}

	<section class="col-span-12 panel section">
		<h2>Verdicts over time</h2>
		{#await seriesP}
			<p class="muted">Loading…</p>
		{:then series}
			{#if series.length === 0}
				<EmptyState
					title="No traffic yet"
					body="Install the SDK on your site and verdicts will start appearing here within a minute."
				/>
			{:else}
				<StackedBar points={series} />
			{/if}
		{/await}
	</section>

	<section class="col-span-8 panel section">
		<h2>Top families</h2>
		{#await familiesP}
			<p class="muted">Loading…</p>
		{:then families}
			{#if families.length === 0}
				<EmptyState
					title="No bot families seen yet"
					body="Once the SDK reports traffic, the most active operator families appear here."
				/>
			{:else}
				<div class="table-wrap panel-inset">
					<table class="data">
						<thead>
							<tr>
								<th>Family</th>
								<th>Operator</th>
								<th class="num">Requests</th>
								<th>Trend</th>
								<th>Action</th>
							</tr>
						</thead>
						<tbody>
							{#each families
								.slice()
								.sort((a, b) => b.requests - a.requests)
								.slice(0, 10) as f (f.id)}
								<tr>
									<td class="mono">{f.name}</td>
									<td>{f.operator}</td>
									<td class="num">{fmtNum(f.requests)}</td>
									<td><Sparkline data={f.trend} /></td>
									<td><Badge action={f.action} /></td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{/if}
		{/await}
	</section>

	<section class="col-span-4 panel section">
		<h2>Recently seen families</h2>
		{#await recentP then recent}
			{#if recent.length === 0}
				<p class="muted">Nothing new in the last 45 days.</p>
			{:else}
				<ul class="recent">
					{#each recent as f (f.id)}
						<li>
							<div>
								<span class="mono">{f.name}</span>
								<small>first seen {timeAgo(f.firstSeen)}</small>
							</div>
							<Badge action={f.action} />
						</li>
					{/each}
				</ul>
				<p class="muted" style="margin-top: 8px;">
					Review new families under <a href="/bots">Bots</a>.
				</p>
			{/if}
		{/await}
	</section>
</div>

<style>
	.content {
		align-content: start;
	}
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
	}
	.table-wrap {
		overflow: hidden;
	}
	.recent {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	.recent li {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		min-height: var(--row-h);
		border-bottom: 1px solid var(--rule);
		font-size: var(--text-sm);
	}
	.recent li:last-child {
		border-bottom: none;
	}
	.recent small {
		display: block;
	}
</style>
