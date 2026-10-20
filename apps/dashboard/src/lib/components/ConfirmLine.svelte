<script lang="ts">
	/**
	 * One-line plain-language summary shown before any destructive or
	 * enforcing change is committed.
	 */
	import { t } from '$lib/i18n';

	let {
		summary,
		confirmLabel,
		danger = false,
		onconfirm,
		oncancel
	}: {
		summary: string;
		confirmLabel?: string;
		danger?: boolean;
		onconfirm: () => void;
		oncancel: () => void;
	} = $props();
</script>

<div class="confirm panel-inset" class:danger>
	<p>{summary}</p>
	<div class="actions">
		<button class="btn" onclick={oncancel}>{t('common.cancel')}</button>
		<button class="btn {danger ? 'btn-danger' : 'btn-primary'}" onclick={onconfirm}
			>{confirmLabel ?? t('common.confirm')}</button
		>
	</div>
</div>

<style>
	.confirm {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--gutter);
		padding: 10px 12px 10px 14px;
		font-size: var(--text-sm);
		border-left: 3px solid var(--accent);
		animation: fade-up var(--dur) var(--ease) both;
	}
	.confirm.danger {
		border-left-color: var(--block);
	}
	.actions {
		display: flex;
		gap: 8px;
		flex: none;
	}
</style>
