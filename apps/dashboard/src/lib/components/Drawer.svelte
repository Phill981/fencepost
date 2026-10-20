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
			<button class="btn btn-sm" onclick={() => (open = false)}>{t('drawer.escClose')}</button>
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
		backdrop-filter: blur(4px);
		-webkit-backdrop-filter: blur(4px);
		border: none;
		cursor: default;
		z-index: 40;
		animation: fade-in var(--dur) var(--ease) both;
	}
	.drawer {
		position: fixed;
		top: 12px;
		right: 12px;
		bottom: 12px;
		width: min(460px, 92vw);
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius-lg);
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-lg);
		z-index: 50;
		display: flex;
		flex-direction: column;
		animation: slide-in-right var(--dur) var(--ease) both;
	}
	header {
		flex: none;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		padding: 18px 20px 14px;
		border-bottom: 1px solid var(--border);
	}
	header h2 {
		font-size: var(--text-md);
		font-weight: 600;
		letter-spacing: -0.01em;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.body {
		padding: 20px;
		overflow-y: auto;
		/* Wide children (nowrap tables, long mono ids) must scroll inside their
		   own insets, never widen the drawer and clip its left edge. */
		overflow-x: hidden;
	}
</style>
