<script lang="ts">
	import { api } from '$lib/api';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import type { AlertDestination, AlertEvent, AlertRule } from '$lib/types';
	import { timeAgo } from '$lib/utils/format';

	let rules: AlertRule[] = $state([]);
	let destinations: AlertDestination[] = $state([]);
	let events: AlertEvent[] = $state([]);

	$effect(() => {
		api.alertRules().then((r) => (rules = r));
		api.alertDestinations().then((d) => (destinations = d));
		api.alertEvents().then((e) => (events = e));
	});
</script>

<PageHeader title="Alerts" showRange={false}>
	{#snippet action()}
		<button class="btn btn-primary">Add destination</button>
	{/snippet}
</PageHeader>

<div class="content p-6 grid grid-cols-12 gap-4" style="align-content: start;">
	<section class="col-span-7 panel section">
		<h2>Rules</h2>
		<div class="panel-inset">
			<table class="data">
				<thead><tr><th>Rule</th><th>Fires when</th><th>Enabled</th></tr></thead>
				<tbody>
					{#each rules as r (r.id)}
						<tr>
							<td>{r.label}</td>
							<td class="mono" style="white-space: normal;">{r.threshold}</td>
							<td>
								<input type="checkbox" bind:checked={r.enabled} aria-label={`Enable ${r.label}`} />
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>

	<section class="col-span-5 panel section">
		<h2>Destinations</h2>
		<div class="panel-inset">
			<table class="data">
				<thead><tr><th>Kind</th><th>Target</th><th>Enabled</th></tr></thead>
				<tbody>
					{#each destinations as d (d.id)}
						<tr>
							<td>{d.kind}</td>
							<td class="mono">{d.target}</td>
							<td>
								<input type="checkbox" bind:checked={d.enabled} aria-label={`Enable ${d.target}`} />
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>

	<section class="col-span-12 panel section">
		<h2>Event log</h2>
		{#if events.length === 0}
			<p class="muted">No alerts have fired yet — that's a quiet fence.</p>
		{:else}
			<div class="panel-inset">
				<table class="data">
					<thead><tr><th>When</th><th>Kind</th><th>Message</th><th>Delivered to</th></tr></thead>
					<tbody>
						{#each events as e (e.id)}
							<tr>
								<td class="mono">{timeAgo(e.ts)}</td>
								<td class="mono">{e.kind.replaceAll('_', ' ')}</td>
								<td style="white-space: normal;">{e.message}</td>
								<td class="mono">{e.delivered.join(', ')}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</section>
</div>

<style>
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
	}
</style>
