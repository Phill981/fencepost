<script lang="ts">
	import { fetchMostScraped } from '$lib/api/report';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import type { TimeRange } from '$lib/types';
	import { fmtNum } from '$lib/utils/format';

	let { range }: { range: TimeRange } = $props();

	const viewP = $derived(fetchMostScraped(range));
</script>

<section class="panel section">
	<h2>
		Most scraped pages
		{#await viewP then view}
			{#if view.demo}<span class="demo mono">demo data</span>{/if}
		{/await}
	</h2>
	{#await viewP}
		<p class="muted">Loading…</p>
	{:then view}
		{#if view.rows.length === 0}
			<EmptyState
				title="Nothing scraped yet"
				body="Routes appear here once automated clients (anything but humans and verified search engines) request them."
			/>
		{:else}
			<div class="table-wrap panel-inset">
				<table class="data">
					<thead>
						<tr>
							<th>Route</th>
							<th class="num">Automated requests</th>
							<th class="num">Families</th>
							<th>Top family</th>
							<th>Automated share</th>
						</tr>
					</thead>
					<tbody>
						{#each view.rows as r (r.route)}
							{@const pct = Math.round(r.automatedShare * 1000) / 10}
							<tr>
								<td class="mono">
									<a href="/traffic?route={encodeURIComponent(r.route)}">{r.route}</a>
								</td>
								<td class="num">{fmtNum(r.automatedRequests)}</td>
								<td class="num">{r.families}</td>
								<td class="mono">{r.topFamily}</td>
								<td>
									<span class="share">
										<span class="track" aria-hidden="true">
											<span class="fill" style:width="{pct}%"></span>
										</span>
										<span class="mono pct">{pct}%</span>
									</span>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			<p class="muted footnote">
				Automated = everything except humans and verified search engines. Share is of each route's
				total requests.
			</p>
		{/if}
	{/await}
</section>

<style>
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.demo {
		font-size: var(--text-xs);
		font-weight: 400;
		padding: 1px 6px;
		border: 1px dashed var(--rule);
		border-radius: var(--radius);
		color: var(--ink-2);
	}
	.table-wrap {
		overflow-x: auto;
	}
	.footnote {
		margin-top: 8px;
	}
	.share {
		display: inline-flex;
		align-items: center;
		gap: 8px;
	}
	.track {
		display: inline-block;
		width: 96px;
		height: 4px;
		border-radius: 2px;
		background: var(--bg-panel);
	}
	.fill {
		display: block;
		height: 100%;
		min-width: 1px;
		border-radius: 2px;
		background: var(--cat-4);
	}
	.pct {
		font-size: var(--text-xs);
		color: var(--ink-2);
		min-width: 40px;
	}
</style>
