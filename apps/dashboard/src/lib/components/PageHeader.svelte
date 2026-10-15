<script lang="ts">
	import type { Snippet } from 'svelte';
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
			<div class="range" role="group" aria-label={t('header.timeRange')}>
				{#each TIME_RANGES as r (r)}
					<button
						type="button"
						class="range-btn mono"
						class:active={ui.range === r}
						aria-pressed={ui.range === r}
						onclick={() => (ui.range = r)}>{r}</button
					>
				{/each}
			</div>
		{/if}
		<button
			type="button"
			class="refresh-btn"
			onclick={refreshData}
			title={t('header.refreshHint')}
			aria-keyshortcuts="r"
		>
			<svg
				viewBox="0 0 24 24"
				width="13"
				height="13"
				fill="none"
				stroke="currentColor"
				stroke-width="2"
				stroke-linecap="round"
				stroke-linejoin="round"
				aria-hidden="true"
			>
				<polyline points="23 4 23 10 17 10" />
				<path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10" />
			</svg>
			{t('header.refresh')}
		</button>
		{@render action?.()}
	</div>
</header>

<style>
	.page-header {
		height: var(--header-h);
		flex: none;
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 0 calc(var(--gutter) * 1.5);
		border-bottom: 1px solid var(--rule);
		background: var(--bg);
	}
	.right {
		display: flex;
		align-items: center;
		gap: var(--gutter);
	}
	.range {
		display: inline-flex;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		overflow: hidden;
		background: var(--bg-inset);
	}
	.range-btn {
		font-size: var(--text-xs);
		padding: 5px 10px;
		background: none;
		border: none;
		border-right: 1px solid var(--rule);
		color: var(--ink-2);
		cursor: pointer;
	}
	.range-btn:last-child {
		border-right: none;
	}
	.range-btn.active {
		background: var(--accent);
		color: var(--on-accent);
	}
	.refresh-btn {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-size: var(--text-xs);
		padding: 5px 10px;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		background: var(--bg-inset);
		color: var(--ink-2);
		cursor: pointer;
	}
	.refresh-btn:hover {
		color: var(--ink);
		border-color: var(--ink-2);
	}
	.refresh-btn:active svg {
		transform: rotate(180deg);
	}
	.refresh-btn svg {
		transition: transform 0.25s ease;
	}
	/* Phone width: let the header wrap instead of forcing horizontal scroll. */
	@media (max-width: 760px) {
		.page-header {
			height: auto;
			min-height: var(--header-h);
			flex-wrap: wrap;
			gap: 8px;
			padding: 10px var(--gutter);
		}
		.right {
			flex-wrap: wrap;
			gap: 8px;
		}
	}
</style>
