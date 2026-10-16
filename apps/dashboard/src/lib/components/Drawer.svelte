<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import type { Snippet } from 'svelte';
	import { focusTrap } from '$lib/a11y/focusTrap';
	import { t } from '$lib/i18n';

	let {
		open = $bindable(false),
		title,
		children
	}: { open?: boolean; title: string; children?: Snippet } = $props();

	function onkeydown(e: KeyboardEvent) {
		if (e.key === 'Escape' && open) {
			e.stopPropagation();
			open = false;
		}
	}
</script>

<svelte:window {onkeydown} />

{#if open}
	<button
		class="overlay"
		tabindex="-1"
		aria-label={t('drawer.close')}
		onclick={() => (open = false)}
	></button>
	<div class="drawer" role="dialog" aria-modal="true" aria-label={title} use:focusTrap>
		<header>
			<h2>{title}</h2>
			<button class="btn" onclick={() => (open = false)}>{t('drawer.escClose')}</button>
		</header>
		<div class="body" use:scrollRegion>
			{@render children?.()}
		</div>
	</div>
{/if}

<style>
	.overlay {
		position: fixed;
		inset: 0;
		background: var(--scrim);
		border: none;
		cursor: default;
		z-index: 40;
	}
	.drawer {
		position: fixed;
		top: 0;
		right: 0;
		bottom: 0;
		width: min(440px, 92vw);
		background: var(--bg);
		border-left: 1px solid var(--rule);
		z-index: 50;
		display: flex;
		flex-direction: column;
	}
	header {
		height: var(--header-h);
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 0 var(--gutter);
		border-bottom: 1px solid var(--rule);
		flex: none;
	}
	.body {
		padding: var(--gutter);
		overflow-y: auto;
		/* Wide children (nowrap tables, long mono ids) must scroll inside their
		   own insets, never widen the drawer and clip its left edge. */
		overflow-x: hidden;
	}
</style>
