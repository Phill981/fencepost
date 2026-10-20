<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	/**
	 * Read-only allowlist tab: who always passes, regardless of overrides,
	 * route rules and defaults. Editing stays on the Policies screen.
	 */
	import type { BlockedAllowlistEntry } from '$lib/api/blocked';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import { t } from '$lib/i18n';

	let { allowlist }: { allowlist: BlockedAllowlistEntry[] } = $props();
</script>

{#if allowlist.length === 0}
	<EmptyState title={t('blocked.allowEmpty')} body={t('blocked.allowEmptyBody')} />
{:else}
	<div class="panel-inset" style="overflow-x: auto;" use:scrollRegion>
		<table class="data">
			<thead>
				<tr>
					<th>{t('blocked.kind')}</th>
					<th>{t('blocked.value')}</th>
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
			{t('blocked.allowHint')} <a href="/policies">{t('blocked.editAllowlist')}</a>.
		</p>
	</div>
{/if}

<style>
	.hint {
		padding: 8px 12px;
		margin: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-top: 1px solid var(--border);
	}
</style>
