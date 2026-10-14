<script lang="ts">
	/**
	 * Read-only allowlist tab: who always passes, regardless of overrides,
	 * route rules and defaults. Editing stays on the Policies screen.
	 */
	import type { BlockedAllowlistEntry } from '$lib/api/blocked';
	import EmptyState from '$lib/components/EmptyState.svelte';

	let { allowlist }: { allowlist: BlockedAllowlistEntry[] } = $props();
</script>

{#if allowlist.length === 0}
	<EmptyState
		title="Nothing allowlisted"
		body="Allowlist entries always pass, before any override, route rule or site default. Add them on the Policies screen."
	/>
{:else}
	<div class="panel-inset" style="overflow-x: auto;">
		<table class="data">
			<thead>
				<tr>
					<th>Kind</th>
					<th>Value</th>
				</tr>
			</thead>
			<tbody>
				{#each allowlist as entry (entry.kind + entry.value)}
					<tr>
						<td><span class="badge badge-allow">{entry.kind}</span></td>
						<td class="mono">{entry.value}</td>
					</tr>
				{/each}
			</tbody>
		</table>
		<p class="hint">
			Allowlist entries outrank everything on this screen — allowlist &gt; override &gt; route rule
			&gt; site default. <a href="/policies">Edit the allowlist in Policies</a>.
		</p>
	</div>
{/if}

<style>
	.hint {
		padding: 8px 12px;
		margin: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-top: 1px solid var(--rule);
	}
</style>
