<script lang="ts">
	import type { Snippet } from 'svelte';
	import Icon from '$lib/components/Icon.svelte';
	import { t } from '$lib/i18n';
	import { TIME_RANGES } from '$lib/types';
	import { refreshData, ui } from '$lib/ui.svelte';

	let {
		title,
		showRange = true,
		action
	}: { title: string; showRange?: boolean; action?: Snippet } = $props();
</script>

<header class="page-header">
	<h1>{title}</h1>
	<div class="right">
		{#if showRange}
			<div class="seg" role="group" aria-label={t('header.timeRange')}>
				{#each TIME_RANGES as r (r)}
					<button
						type="button"
						class="seg-btn"
						class:active={ui.range === r}
						aria-pressed={ui.range === r}
						onclick={() => (ui.range = r)}>{r}</button
					>
				{/each}
			</div>
		{/if}
		<button
			type="button"
			class="btn btn-ghost refresh-btn"
			onclick={refreshData}
			title={t('header.refreshHint')}
			aria-keyshortcuts="r"
		>
			<Icon name="refresh" size={15} />
			{t('header.refresh')}
		</button>
		{@render action?.()}
	</div>
</header>

<style>
	.page-header {
		flex: none;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--gutter);
		padding: 28px 32px 4px;
	}
	.right {
		display: flex;
		align-items: center;
		gap: 10px;
	}
	.refresh-btn :global(.icon) {
		transition: transform var(--dur) var(--ease);
	}
	.refresh-btn:active :global(.icon) {
		transform: rotate(180deg);
	}
</style>
