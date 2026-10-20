<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import { api } from '$lib/api';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import RecommendationsPanel from '$lib/components/benchmarks/RecommendationsPanel.svelte';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import type { Action, Family } from '$lib/types';
	import { ACTIONS, ACTION_LABELS, PURPOSE_LABELS } from '$lib/types';
	import { t } from '$lib/i18n';
	import { fmtNum } from '$lib/utils/format';

	let families: Family[] = $state([]);
	$effect(() => {
		api.families().then((f) => (families = f.slice().sort((a, b) => b.requests - a.requests)));
	});

	let notice = $state('');

	function setAction(f: Family, action: Action) {
		const prev = f.action;
		f.action = action;
		notice = t('bots.notice', {
			verb: t(`bots.verb.${action}`),
			name: f.name,
			operator: f.operator,
			prev: ACTION_LABELS[prev]
		});
	}
</script>

<PageHeader title={t('bots.title')} showRange={false}>
	{#snippet action()}
		<a href="/policies" class="btn" style="text-decoration: none;">{t('bots.editPolicies')}</a>
	{/snippet}
</PageHeader>

<div class="content p-6">
	{#if notice}
		<p class="notice notice-row" role="status">{notice}</p>
	{/if}

	<div data-tour="bots">
		<RecommendationsPanel />

		{#if families.length === 0}
			<EmptyState title={t('bots.empty')} body={t('bots.emptyBody')} />
		{:else}
			<div class="panel-inset" style="overflow-x: auto;" use:scrollRegion>
				<table class="data">
					<thead>
						<tr>
							<th>{t('bots.colFamily')}</th>
							<th>{t('bots.colOperator')}</th>
							<th>{t('bots.colPurpose')}</th>
							<th>{t('bots.colVerified')}</th>
							<th class="num">{t('bots.colRequests')}</th>
							<th>{t('bots.colTrend')}</th>
							<th>{t('bots.colAction')}</th>
							<th>{t('bots.colDocs')}</th>
						</tr>
					</thead>
					<tbody>
						{#each families as f (f.id)}
							<tr>
								<td class="mono">{f.name}</td>
								<td>{f.operator}</td>
								<td>{PURPOSE_LABELS[f.purpose]}</td>
								<td>
									{#if f.verified}
										<span class="badge badge-allow">{t('bots.verified')}</span>
									{:else}
										<span class="badge badge-warn">{t('bots.unverified')}</span>
									{/if}
								</td>
								<td class="num">{fmtNum(f.requests)}</td>
								<td><Sparkline data={f.trend} /></td>
								<td>
									<select
										class="input mono action-{f.action}"
										aria-label={t('bots.actionFor', { name: f.name })}
										value={f.action}
										onchange={(e) => setAction(f, e.currentTarget.value as Action)}
									>
										{#each ACTIONS as a (a)}
											<option value={a}>{ACTION_LABELS[a]}</option>
										{/each}
									</select>
								</td>
								<td>
									<a
										href={f.docsUrl}
										target="_blank"
										rel="noreferrer"
										aria-label={t('bots.operatorDocsFor', { name: f.name })}
										>{t('bots.operatorDocs')}</a
									>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</div>
</div>

<style>
	.notice {
		margin-bottom: var(--gutter);
		animation: fade-up var(--dur) var(--ease) both;
	}
	select.action-allow {
		color: var(--accent);
	}
	select.action-limit,
	select.action-cache,
	select.action-tarpit {
		color: var(--warn);
	}
	select.action-block {
		color: var(--block);
	}
</style>
