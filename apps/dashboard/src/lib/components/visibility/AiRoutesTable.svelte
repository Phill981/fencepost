<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	/** "What AI reads": routes by AI fetches, which crawlers read them, index freshness. */
	import { freshnessLabel, type VisibilityRoute } from '$lib/api/visibility';
	import { fmtNum } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let { routes }: { routes: VisibilityRoute[] } = $props();

	const maxReq = $derived(Math.max(1, ...routes.map((r) => r.requests)));
	const MAX_CHIPS = 4;
</script>

<div class="panel-inset table-wrap" use:scrollRegion>
	<table class="data">
		<thead>
			<tr>
				<th>{t('vis.route')}</th>
				<th class="num">{t('vis.aiFetches')}</th>
				<th>{t('vis.share')}</th>
				<th>{t('vis.readBy')}</th>
				<th class="num" title={t('vis.freshestTitle')}>{t('vis.freshest')}</th>
			</tr>
		</thead>
		<tbody>
			{#each routes as r (r.route)}
				<tr>
					<td class="mono">{r.route}</td>
					<td class="num">{fmtNum(r.requests)}</td>
					<td>
						<span class="track" aria-hidden="true">
							<span class="fill" style:width="{(r.requests / maxReq) * 100}%"></span>
						</span>
					</td>
					<td>
						<span class="chips">
							{#each r.crawlers.slice(0, MAX_CHIPS) as c (c.id)}
								<span class="chip mono" title={c.id}>
									{c.name ?? c.id}<span class="chip-n">{fmtNum(c.requests)}</span>
								</span>
							{/each}
							{#if r.crawlers.length > MAX_CHIPS}
								<span class="more mono">+{r.crawlers.length - MAX_CHIPS}</span>
							{/if}
						</span>
					</td>
					<td class="num" class:stale={r.freshestHours !== null && r.freshestHours >= 24}>
						{freshnessLabel(r.freshestHours)}
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
	<p class="hint">
		{t('vis.routesHint')}
	</p>
</div>

<style>
	.table-wrap {
		overflow-x: auto;
	}
	.track {
		display: inline-block;
		width: 100px;
		height: 6px;
		background: var(--bg-panel);
		border-radius: 2px;
		overflow: hidden;
		vertical-align: middle;
	}
	.fill {
		display: block;
		height: 100%;
		background: var(--cat-3);
	}
	.chips {
		display: inline-flex;
		gap: 4px;
		flex-wrap: nowrap;
	}
	.chip {
		display: inline-flex;
		align-items: center;
		gap: 5px;
		height: 18px;
		padding: 0 6px;
		font-size: var(--text-xs);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--bg-inset);
		color: var(--ink);
	}
	.chip-n {
		color: var(--ink-2);
	}
	.more {
		font-size: var(--text-xs);
		color: var(--ink-2);
		align-self: center;
	}
	.stale {
		color: var(--warn);
	}
	.hint {
		padding: 8px 12px;
		margin: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-top: 1px solid var(--border);
	}
</style>
