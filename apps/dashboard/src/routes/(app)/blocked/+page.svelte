<script lang="ts">
	import { blockedApi, type BlockedView, type OverrideAction } from '$lib/api/blocked';
	import type { BlockedFamily } from '$lib/api/blocked';
	import AllowlistPanel from '$lib/components/blocked/AllowlistPanel.svelte';
	import BlockedFamiliesTable from '$lib/components/blocked/BlockedFamiliesTable.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import { ui } from '$lib/ui.svelte';

	let view: BlockedView | null = $state(null);
	let tab: 'blocked' | 'allowlist' = $state('blocked');
	let notice = $state('');

	$effect(() => {
		blockedApi.view(ui.range).then((v) => (view = v));
	});

	async function applyAction(f: BlockedFamily, action: OverrideAction) {
		const result = await blockedApi.setAction(f.id, action);
		if (!result.ok) {
			notice = `Could not apply ${action} to ${f.id} — the control plane rejected it.`;
			return;
		}
		notice =
			action === 'clear'
				? `Override on ${result.family} cleared — route rules and site defaults apply again. SDKs pick this up within ~60 s.`
				: `${result.family} is now set to ${action} site-wide` +
					(result.version ? ` (policy v${result.version})` : '') +
					'. SDKs pick this up within ~60 s.';
		view = await blockedApi.view(ui.range);
	}
</script>

<PageHeader title="Blocked">
	{#snippet action()}
		<a href="/policies" class="btn" style="text-decoration: none;">Edit policies</a>
	{/snippet}
</PageHeader>

<div class="content p-6">
	{#if notice}
		<p class="notice panel" role="status">{notice}</p>
	{/if}

	<div class="tabs" role="tablist" aria-label="Blocked view">
		<button
			type="button"
			role="tab"
			class="chip"
			class:active={tab === 'blocked'}
			aria-selected={tab === 'blocked'}
			onclick={() => (tab = 'blocked')}
		>
			Blocked families{#if view}&nbsp;({view.families.length}){/if}
		</button>
		<button
			type="button"
			role="tab"
			class="chip"
			class:active={tab === 'allowlist'}
			aria-selected={tab === 'allowlist'}
			onclick={() => (tab = 'allowlist')}
		>
			Allowlist{#if view}&nbsp;({view.allowlist.length}){/if}
		</button>
	</div>

	{#if !view}
		<p class="loading mono">loading…</p>
	{:else if tab === 'blocked'}
		{#if view.families.length === 0}
			<EmptyState
				title="Nothing blocked or limited"
				body="When the policy blocks or rate-limits a bot family, it shows up here with the rule that fired — and a one-click way to override it."
			/>
		{:else}
			<BlockedFamiliesTable families={view.families} range={view.range} onaction={applyAction} />
		{/if}
	{:else}
		<AllowlistPanel allowlist={view.allowlist} />
	{/if}
</div>

<style>
	.notice {
		padding: 8px 12px;
		margin-bottom: var(--gutter);
		font-size: var(--text-sm);
	}
	.tabs {
		display: flex;
		gap: 8px;
		margin-bottom: var(--gutter);
	}
	.chip {
		padding: 5px 10px;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		background: var(--bg-inset);
		color: var(--ink-2);
		font-size: var(--text-xs);
		cursor: pointer;
	}
	.chip.active {
		border-color: var(--accent);
		color: var(--ink);
	}
	.loading {
		color: var(--ink-2);
		font-size: var(--text-sm);
	}
</style>
