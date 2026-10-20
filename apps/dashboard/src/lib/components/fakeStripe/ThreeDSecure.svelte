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
		<p class="tag tag-warn">{t('fs.tdsTag')}</p>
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
		backdrop-filter: blur(4px);
		-webkit-backdrop-filter: blur(4px);
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 50;
		animation: fade-in var(--dur) var(--ease) both;
	}
	.dialog {
		width: 420px;
		padding: 24px;
		display: flex;
		flex-direction: column;
		gap: 12px;
		border-radius: var(--radius-xl);
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-lg);
		animation: pop-in var(--dur) var(--ease) both;
	}
	.tag {
		align-self: flex-start;
	}
	.actions {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
		margin-top: 8px;
	}
</style>
