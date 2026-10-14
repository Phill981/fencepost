<script lang="ts">
	import type { Snippet } from 'svelte';
	import { TIME_RANGES } from '$lib/types';
	import { ui } from '$lib/ui.svelte';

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
			<div class="range" role="group" aria-label="Time range">
				{#each TIME_RANGES as r (r)}
					<button
						type="button"
						class="range-btn mono"
						class:active={ui.range === r}
						onclick={() => (ui.range = r)}>{r}</button
					>
				{/each}
			</div>
		{/if}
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
		color: #fff;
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
