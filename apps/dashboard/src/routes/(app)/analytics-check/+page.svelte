<script lang="ts">
	import {
		csvUrl,
		fetchHumanTraffic,
		headline,
		overstatement,
		rankRoutes,
		sharePct,
		type HumanTrafficExport
	} from '$lib/api/export';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import StatTile from '$lib/components/StatTile.svelte';
	import { ui } from '$lib/ui.svelte';
	import { fmtNum } from '$lib/utils/format';

	let view = $state<HumanTrafficExport | null>(null);

	$effect(() => {
		fetchHumanTraffic(ui.range).then((v) => (view = v));
	});

	const routes = $derived(view ? rankRoutes(view.routes) : []);
	const download = $derived(csvUrl(ui.range));
</script>

<PageHeader title="Analytics check">
	{#snippet action()}
		{#if download}
			<a href={download} class="btn" style="text-decoration: none;" download>Export CSV</a>
		{/if}
	{/snippet}
</PageHeader>

<div class="content p-6">
	{#if !view}
		<p class="loading mono">loading…</p>
	{:else}
		{#if view.demo}
			<p class="notice panel" role="status">
				Demo data: connect the control plane to see this site's real traffic.
			</p>
		{/if}

		<p class="lede">{headline(view.totals)}</p>

		<div class="tiles">
			<StatTile label="Requests (GET)" value={fmtNum(view.totals.requests)} />
			<StatTile label="Human" value={fmtNum(view.totals.human)} />
			<StatTile label="Automated share" value={sharePct(view.totals)} />
			<StatTile label="Naive count overstates people by" value={overstatement(view.totals)} />
		</div>

		<section class="panel explain">
			<h2>What this means for your analytics</h2>
			<ul>
				<li>
					<strong>Server logs and request counters</strong> count every request, so the full automated
					share above inflates them.
				</li>
				<li>
					<strong>JavaScript analytics (GA4, Plausible)</strong> only see visitors that run their
					tag, and they already drop bots on known lists. Most crawlers never run JavaScript, so for
					these tools the share above is an <em>upper bound</em>. What still gets through is
					automation that runs a real browser (headless Chrome and similar), which is exactly what
					those filters miss and what Fencepost scores.
				</li>
				<li>
					To compare, export the CSV and put its <span class="mono">human_requests</span> next to
					your pageviews per page and day (GA4 Data API: <span class="mono">pagePath</span> x
					<span class="mono">date</span>; Plausible Stats API:
					<span class="mono">event:page</span> x <span class="mono">time:day</span>). Fencepost
					groups by route pattern, so sum your pages into the same patterns first.
				</li>
			</ul>
			<p class="hint">
				Counts are real requests (sampled allows are weighted back up). Only GET requests are
				counted, the closest server-side match to a pageview. Nothing is ever sent to your analytics
				tools.
			</p>
		</section>

		<div class="panel-inset table-wrap">
			<table class="data">
				<thead>
					<tr>
						<th>Route</th>
						<th class="num">Requests</th>
						<th class="num">Human</th>
						<th class="num">Automated</th>
						<th>Automated share</th>
						<th class="num" title="How much a bot-blind count overstates human visits">
							Overstated by
						</th>
						<th class="num" title="Automated requests Fencepost blocked">Blocked</th>
						<th>Top automated</th>
					</tr>
				</thead>
				<tbody>
					{#each routes as r (r.route)}
						<tr>
							<td class="mono">{r.route}</td>
							<td class="num">{fmtNum(r.requests)}</td>
							<td class="num">{fmtNum(r.human)}</td>
							<td class="num">{fmtNum(r.automated)}</td>
							<td>
								<span class="track" aria-hidden="true">
									<span class="fill" style:width="{r.automatedShare * 100}%"></span>
								</span>
								<span class="mono pct">{sharePct(r)}</span>
							</td>
							<td class="num">{overstatement(r)}</td>
							<td class="num">{fmtNum(r.automatedBlocked)}</td>
							<td>
								<span class="chips">
									{#each r.topAutomatedFamilies as f (f.family)}
										<span class="chip mono"
											>{f.family}<span class="chip-n">{fmtNum(f.requests)}</span></span
										>
									{/each}
								</span>
							</td>
						</tr>
					{:else}
						<tr><td colspan="8" class="hint">No traffic in this range.</td></tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</div>

<style>
	.notice {
		padding: 8px 12px;
		margin-bottom: var(--gutter);
		font-size: var(--text-sm);
	}
	.lede {
		margin: 0 0 var(--gutter);
		color: var(--ink);
	}
	.tiles {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
		gap: var(--gutter);
		margin-bottom: var(--gutter);
	}
	.explain {
		padding: 12px 16px;
		margin-bottom: var(--gutter);
		font-size: var(--text-sm);
	}
	.explain h2 {
		margin: 0 0 8px;
		font-size: var(--text-sm);
	}
	.explain ul {
		margin: 0 0 8px;
		padding-left: 18px;
		display: grid;
		gap: 6px;
	}
	.table-wrap {
		overflow-x: auto;
	}
	.track {
		display: inline-block;
		width: 80px;
		height: 6px;
		background: var(--bg-panel);
		border-radius: 2px;
		overflow: hidden;
		vertical-align: middle;
	}
	.fill {
		display: block;
		height: 100%;
		background: var(--warn);
	}
	.pct {
		margin-left: 6px;
		font-size: var(--text-xs);
	}
	.chips {
		display: inline-flex;
		gap: 4px;
		flex-wrap: wrap;
	}
	.chip {
		padding: 1px 6px;
		font-size: var(--text-xs);
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		background: var(--bg-inset);
		color: var(--ink);
	}
	.chip-n {
		margin-left: 4px;
		color: var(--ink-2);
	}
	.hint {
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.loading {
		color: var(--ink-2);
		font-size: var(--text-sm);
	}
</style>
