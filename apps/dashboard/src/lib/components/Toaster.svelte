<script lang="ts">
	import { dismiss, toasts } from '$lib/toast.svelte';
	import { t } from '$lib/i18n';
</script>

<!-- One polite live region for every toast; it exists before the first one speaks. -->
<div class="toaster" role="status" aria-live="polite">
	{#each toasts.items as item (item.id)}
		<div class="toast" class:error={item.tone === 'error'}>
			<span class="dot" aria-hidden="true"></span>
			<span class="text">{item.text}</span>
			<button
				type="button"
				class="close"
				aria-label={t('toast.dismiss')}
				onclick={() => dismiss(item.id)}>×</button
			>
		</div>
	{/each}
</div>

<style>
	.toaster {
		position: fixed;
		right: 24px;
		bottom: 24px;
		z-index: 60;
		display: flex;
		flex-direction: column;
		gap: 8px;
		pointer-events: none;
	}
	.toast {
		pointer-events: auto;
		display: flex;
		align-items: center;
		gap: 10px;
		min-width: 240px;
		max-width: 420px;
		padding: 10px 10px 10px 14px;
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink);
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		box-shadow: var(--shadow-md);
		animation: fade-up var(--dur) var(--ease) both;
	}
	.dot {
		width: 8px;
		height: 8px;
		flex: none;
		border-radius: 50%;
		background: var(--accent);
	}
	.toast.error .dot {
		background: var(--block);
	}
	.text {
		flex: 1;
	}
	.close {
		flex: none;
		width: 24px;
		height: 24px;
		border: none;
		border-radius: var(--radius-sm);
		background: transparent;
		color: var(--ink-2);
		font-size: 16px;
		line-height: 1;
		cursor: pointer;
	}
	.close:hover {
		background: var(--ink-soft);
		color: var(--ink);
	}
	.close:focus-visible {
		outline: 2px solid var(--accent);
		outline-offset: 1px;
	}
</style>
