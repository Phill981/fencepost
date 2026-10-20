<script lang="ts">
	import { t } from '$lib/i18n';

	let { reason }: { reason: string } = $props();
</script>

<p class="unavailable panel-inset">
	<strong>{t('admin.notMeasurable')}</strong>
	<span class="muted">{reason}</span>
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
