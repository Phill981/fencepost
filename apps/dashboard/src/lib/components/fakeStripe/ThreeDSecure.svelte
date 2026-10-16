<script lang="ts">
	/** Stand-in for the bank's 3-D Secure challenge Stripe shows for 4000 0025 0000 3155. */
	import { focusTrap } from '$lib/a11y/focusTrap';
	import { t } from '$lib/i18n';
	let {
		amount,
		busy = false,
		ondecide
	}: { amount: string; busy?: boolean; ondecide: (approve: boolean) => void } = $props();
</script>

<div class="scrim">
	<div
		class="dialog panel"
		role="dialog"
		aria-modal="true"
		aria-labelledby="tds-title"
		aria-describedby="tds-body"
		use:focusTrap
	>
		<p class="tag mono">{t('fs.tdsTag')}</p>
		<h2 id="tds-title">{t('fs.tdsTitle')}</h2>
		<p class="muted" id="tds-body">{t('fs.tdsBody', { amount })}</p>
		<div class="actions">
			<button class="btn" disabled={busy} onclick={() => ondecide(false)}>{t('fs.tdsFail')}</button>
			<button class="btn btn-primary" disabled={busy} onclick={() => ondecide(true)}
				>{t('fs.tdsComplete')}</button
			>
		</div>
	</div>
</div>

<style>
	.scrim {
		position: fixed;
		inset: 0;
		background: var(--scrim);
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 50;
	}
	.dialog {
		width: 400px;
		padding: 20px;
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	.tag {
		color: var(--warn);
		font-size: var(--text-xs);
	}
	.actions {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
		margin-top: 8px;
	}
</style>
