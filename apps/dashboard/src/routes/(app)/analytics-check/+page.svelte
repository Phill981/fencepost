<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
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
	import { t } from '$lib/i18n';
	import UpgradeHint from '$lib/components/UpgradeHint.svelte';
	import { lockedFor } from '$lib/plans/store.svelte';

	let view = $state<HumanTrafficExport | null>(null);
	const locked = $derived(lockedFor('analytics_export'));

	$effect(() => {
		if (locked) return;
		fetchHumanTraffic(ui.range).then((v) => (view = v));
	});

	const routes = $derived(view ? rankRoutes(view.routes) : []);
	const download = $derived(locked ? null : csvUrl(ui.range));
</script>

<PageHeader title={t('ac.title')}>
	{#snippet action()}
		{#if download}
			<a href={download} class="btn" style="text-decoration: none;" download>{t('ac.exportCsv')}</a>
		{/if}
	{/snippet}
</PageHeader>

<div class="content p-6">
	{#if locked}
		<UpgradeHint feature="analytics_export" />
	{:else if !view}
		<p class="loading mono" role="status">{t('ac.loading')}</p>
	{:else}
		{#if view.demo}
			<p class="notice panel" role="status">
				{t('ac.demo')}
			</p>
		{/if}

		<p class="lede">{headline(view.totals)}</p>

		<div class="tiles">
			<StatTile label={t('ac.requests')} value={fmtNum(view.totals.requests)} />
			<StatTile label={t('ac.human')} value={fmtNum(view.totals.human)} />
			<StatTile label={t('ac.automatedShare')} value={sharePct(view.totals)} />
			<StatTile label={t('ac.overstates')} value={overstatement(view.totals)} />
		</div>

		<section class="panel explain">
			<h2>{t('ac.meansTitle')}</h2>
			<ul>
				<li>
					<strong>{t('ac.logsStrong')}</strong>
					{t('ac.logs')}
				</li>
				<li>
					<strong>{t('ac.jsStrong')}</strong>
					{t('ac.js1')} <em>{t('ac.upperBound')}</em>{t('ac.js2')}
				</li>
				<li>
					{t('ac.compare1')} <span class="mono">human_requests</span>
					{t('ac.compare2')} <span class="mono">pagePath</span> x
					<span class="mono">date</span>{t('ac.compare3')}
					<span class="mono">event:page</span> x <span class="mono">time:day</span>{t(
						'ac.compare4'
					)}
				</li>
			</ul>
			<p class="hint">
				{t('ac.hint')}
			</p>
		</section>

		<div class="panel-inset table-wrap" use:scrollRegion>
			<table class="data">
				<thead>
					<tr>
						<th>{t('ac.route')}</th>
						<th class="num">{t('ac.colRequests')}</th>
						<th class="num">{t('ac.colHuman')}</th>
						<th class="num">{t('ac.colAutomated')}</th>
						<th>{t('ac.colShare')}</th>
						<th class="num" title={t('ac.colOverstatedTitle')}>{t('ac.colOverstated')}</th>
						<th class="num" title={t('ac.colBlockedTitle')}>{t('ac.colBlocked')}</th>
						<th>{t('ac.colTop')}</th>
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
						<tr><td colspan="8" class="hint">{t('ac.noTraffic')}</td></tr>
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
		border: 1px solid var(--border);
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
