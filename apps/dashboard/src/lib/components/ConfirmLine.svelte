<script lang="ts">
	/**
	 * One-line plain-language summary shown before any destructive or
	 * enforcing change is committed.
	 */
	let {
		summary,
		confirmLabel = 'Confirm',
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
		<button class="btn" onclick={oncancel}>Cancel</button>
		<button class="btn {danger ? 'btn-danger' : 'btn-primary'}" onclick={onconfirm}
			>{confirmLabel}</button
		>
	</div>
</div>

<style>
	.confirm {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--gutter);
		padding: 8px 12px;
		font-size: var(--text-sm);
	}
	.confirm.danger {
		border-color: var(--block);
	}
	.actions {
		display: flex;
		gap: 8px;
		flex: none;
	}
</style>
