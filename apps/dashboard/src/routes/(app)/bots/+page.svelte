<script lang="ts">
	import { api } from '$lib/api';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import RecommendationsPanel from '$lib/components/benchmarks/RecommendationsPanel.svelte';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import type { Action, Family } from '$lib/types';
	import { ACTIONS } from '$lib/types';
	import { fmtNum } from '$lib/utils/format';

	let families: Family[] = $state([]);
	$effect(() => {
		api.families().then((f) => (families = f.slice().sort((a, b) => b.requests - a.requests)));
	});

	let notice = $state('');

	function setAction(f: Family, action: Action) {
		const prev = f.action;
		f.action = action;
		notice = `${action === 'allow' ? 'Allowing' : action.charAt(0).toUpperCase() + action.slice(1) + 'ing'} ${f.name} (${f.operator}) site-wide — was ${prev}. Policy v+1 ships to SDKs within 60 s.`;
	}

	const PURPOSE_LABEL = { training: 'training', search: 'search', agent: 'agent' } as const;
</script>

<PageHeader title="Bots" showRange={false}>
	{#snippet action()}
		<a href="/policies" class="btn" style="text-decoration: none;">Edit policies</a>
	{/snippet}
</PageHeader>

<div class="content p-6">
	{#if notice}
		<p class="notice panel" role="status">{notice}</p>
	{/if}

	<RecommendationsPanel />

	{#if families.length === 0}
		<EmptyState
			title="No operator families yet"
			body="Each crawler operator (GPTBot, Googlebot, …) gets a row here with its traffic and the action applied to it."
		/>
	{:else}
		<div class="panel-inset" style="overflow-x: auto;">
			<table class="data">
				<thead>
					<tr>
						<th>Family</th>
						<th>Operator</th>
						<th>Purpose</th>
						<th>Verified</th>
						<th class="num">Requests</th>
						<th>Trend</th>
						<th>Action</th>
						<th>Docs</th>
					</tr>
				</thead>
				<tbody>
					{#each families as f (f.id)}
						<tr>
							<td class="mono">{f.name}</td>
							<td>{f.operator}</td>
							<td>{PURPOSE_LABEL[f.purpose]}</td>
							<td>
								{#if f.verified}
									<span class="badge badge-allow">verified</span>
								{:else}
									<span class="badge badge-warn">unverified</span>
								{/if}
							</td>
							<td class="num">{fmtNum(f.requests)}</td>
							<td><Sparkline data={f.trend} /></td>
							<td>
								<select
									class="input mono action-{f.action}"
									aria-label={`Action for ${f.name}`}
									value={f.action}
									onchange={(e) => setAction(f, e.currentTarget.value as Action)}
								>
									{#each ACTIONS as a (a)}
										<option value={a}>{a}</option>
									{/each}
								</select>
							</td>
							<td><a href={f.docsUrl} target="_blank" rel="noreferrer">operator docs</a></td>
						</tr>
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
