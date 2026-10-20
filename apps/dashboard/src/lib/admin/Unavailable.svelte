<script lang="ts">
	import { t, type MessageKey } from '$lib/i18n';

	let { reason }: { reason: string } = $props();

	/* The control plane's fixed reasons (admin/kpis.py), in the reader's language;
	   anything else (a store's own error text) is shown as sent. */
	const KNOWN: Record<string, MessageKey> = {
		'not collected yet (needs the registration columns)': 'admin.why.notCollected',
		'no ClickHouse configured': 'admin.why.noClickhouse',
		'FENCEPOST_DECIDE_URL is not set': 'admin.why.noDecideUrl',
		'live Stripe: invoices are not mirrored into the database; see the Stripe dashboard':
			'admin.why.liveStripe'
	};
	const text = $derived(KNOWN[reason] ? t(KNOWN[reason]) : reason);
</script>

<p class="unavailable panel-inset">
	<strong>{t('admin.notMeasurable')}</strong>
	<span class="muted">{text}</span>
</p>

<style>
	.unavailable {
		display: flex;
		flex-direction: column;
		gap: 2px;
		margin: 0;
		padding: 12px 14px;
		font-size: var(--text-sm);
	}
</style>
