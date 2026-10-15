<script lang="ts">
	/**
	 * AI crawler families (search engines listed after them, for context):
	 * who reads the site, how much, how verified, and what the policy does.
	 */
	import { PURPOSE_LABELS, isAi, sourceShort, type VisibilityFamily } from '$lib/api/visibility';
	import Badge from '$lib/components/Badge.svelte';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import { fmtNum, timeAgo } from '$lib/utils/format';

	let { families, now }: { families: VisibilityFamily[]; now?: number } = $props();
</script>

<div class="panel-inset table-wrap">
	<table class="data">
		<thead>
			<tr>
				<th>Family</th>
				<th>Operator</th>
				<th>Purpose</th>
				<th class="num">Requests</th>
				<th class="num">Routes</th>
				<th class="num">Verified</th>
				<th>Trend</th>
				<th>Last fetch</th>
				<th>Current action</th>
			</tr>
		</thead>
		<tbody>
			{#each families as f (f.id)}
				<tr class:context={!isAi(f.purpose)}>
					<td>
						<span class="mono">{f.name}</span>
						<span class="fam-id mono">{f.id}</span>
					</td>
					<td>{f.operator}</td>
					<td><span class="badge">{PURPOSE_LABELS[f.purpose]}</span></td>
					<td class="num">{fmtNum(f.requests)}</td>
					<td class="num">{fmtNum(f.routes)}</td>
					<td class="num" class:low={f.verifiedPct < 50}>{f.verifiedPct}%</td>
					<td><Sparkline data={f.trend} width={80} height={18} /></td>
					<td class="mono">{timeAgo(f.lastSeen, now)}</td>
					<td>
						<Badge action={f.action} />
						<span class="src">{sourceShort(f.source)}</span>
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
	<p class="hint">
		Verified = fetches whose IP or signature matched the operator's published ranges. Search engines
		are listed for context; they are not counted in the AI totals.
	</p>
</div>

<style>
	.table-wrap {
		overflow-x: auto;
	}
	.fam-id {
		display: block;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	tr.context td {
		color: var(--ink-2);
	}
	.low {
		color: var(--warn);
	}
	.src {
		margin-left: 6px;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.hint {
		padding: 8px 12px;
		margin: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-top: 1px solid var(--rule);
	}
</style>
