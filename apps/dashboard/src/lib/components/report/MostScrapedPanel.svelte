<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import { fetchMostScraped } from '$lib/api/report';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import type { TimeRange } from '$lib/types';
	import { fmtNum, fmtPct } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let { range }: { range: TimeRange } = $props();

	const viewP = $derived(fetchMostScraped(range));
</script>

<section class="panel section">
	<h2>
		{t('scraped.title')}
		{#await viewP then view}
			{#if view.demo}<span class="demo mono">{t('bench.demoData')}</span>{/if}
		{/await}
	</h2>
	{#await viewP}
		<p class="muted" role="status">{t('common.loading')}</p>
	{:then view}
		{#if view.rows.length === 0}
			<EmptyState title={t('scraped.empty')} body={t('scraped.emptyBody')} />
		{:else}
			<div class="table-wrap panel-inset" use:scrollRegion>
				<table class="data">
					<thead>
						<tr>
							<th>{t('scraped.route')}</th>
							<th class="num">{t('scraped.automatedRequests')}</th>
							<th class="num">{t('scraped.families')}</th>
							<th>{t('scraped.topFamily')}</th>
							<th>{t('scraped.automatedShare')}</th>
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
										<span class="mono pct">{fmtPct(pct)}</span>
									</span>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			<p class="muted footnote">
				{t('scraped.footnote')}
			</p>
		{/if}
	{/await}
</section>

<style>
	.section h2 {
		margin-bottom: 12px;
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.demo {
		display: inline-flex;
		align-items: center;
		height: 18px;
		padding: 0 7px;
		font-size: 11px;
		font-weight: 600;
		font-family: var(--font-ui);
		color: var(--ink-2);
		background: var(--ink-soft);
		border-radius: var(--radius-pill);
		vertical-align: middle;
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
