<script lang="ts">
	import { blockedApi, type BlockedView, type OverrideAction } from '$lib/api/blocked';
	import type { BlockedFamily } from '$lib/api/blocked';
	import AllowlistPanel from '$lib/components/blocked/AllowlistPanel.svelte';
	import BlockedFamiliesTable from '$lib/components/blocked/BlockedFamiliesTable.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import { ui } from '$lib/ui.svelte';
	import { t } from '$lib/i18n';
	import { tabKeydown } from '$lib/a11y/tabs';
	import { ACTION_LABELS } from '$lib/types';

	const optLabel = (a: OverrideAction) =>
		a === 'clear' ? t('blocked.opt.clear') : ACTION_LABELS[a];

	let view: BlockedView | null = $state(null);
	let tab: 'blocked' | 'allowlist' = $state('blocked');
	let notice = $state('');

	$effect(() => {
		blockedApi.view(ui.range).then((v) => (view = v));
	});

	async function applyAction(f: BlockedFamily, action: OverrideAction) {
		const result = await blockedApi.setAction(f.id, action);
		if (!result.ok) {
			notice = t('blocked.rejected', { action: optLabel(action), id: f.id });
			return;
		}
		notice =
			action === 'clear'
				? t('blocked.cleared', { family: result.family })
				: t('blocked.setTo', {
						family: result.family,
						action: optLabel(action),
						version: result.version
							? t('blocked.versionParen', { version: String(result.version) })
							: ''
					});
		view = await blockedApi.view(ui.range);
	}
</script>

<PageHeader title={t('blocked.title')}>
	{#snippet action()}
		<a href="/policies" class="btn" style="text-decoration: none;">{t('bots.editPolicies')}</a>
	{/snippet}
</PageHeader>

<div class="content p-6">
	{#if notice}
		<p class="notice panel" role="status">{notice}</p>
	{/if}

	<div class="tabs" role="tablist" aria-label={t('blocked.tabs')}>
		<button
			type="button"
			role="tab"
			id="tab-blocked"
			aria-controls="blocked-panel"
			tabindex={tab === 'blocked' ? 0 : -1}
			class="chip"
			class:active={tab === 'blocked'}
			aria-selected={tab === 'blocked'}
			onclick={() => (tab = 'blocked')}
			onkeydown={(e) => tabKeydown(e, ['blocked', 'allowlist'] as const, tab, (id) => (tab = id))}
		>
			{t('blocked.tabFamilies')}{#if view}&nbsp;({view.families.length}){/if}
		</button>
		<button
			type="button"
			role="tab"
			id="tab-allowlist"
			aria-controls="blocked-panel"
			tabindex={tab === 'allowlist' ? 0 : -1}
			class="chip"
			class:active={tab === 'allowlist'}
			aria-selected={tab === 'allowlist'}
			onclick={() => (tab = 'allowlist')}
			onkeydown={(e) => tabKeydown(e, ['blocked', 'allowlist'] as const, tab, (id) => (tab = id))}
		>
			{t('blocked.tabAllowlist')}{#if view}&nbsp;({view.allowlist.length}){/if}
		</button>
	</div>

	<div role="tabpanel" id="blocked-panel" aria-labelledby="tab-{tab}">
		{#if !view}
			<p class="loading mono" role="status">{t('blocked.loading')}</p>
		{:else if tab === 'blocked'}
			{#if view.families.length === 0}
				<EmptyState title={t('blocked.empty')} body={t('blocked.emptyBody')} />
			{:else}
				<BlockedFamiliesTable families={view.families} range={view.range} onaction={applyAction} />
			{/if}
		{:else}
			<AllowlistPanel allowlist={view.allowlist} />
		{/if}
	</div>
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
		border: 1px solid var(--border);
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
