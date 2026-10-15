<script lang="ts">
	import { t } from '$lib/i18n';

	let { title, body }: { title: string; body: string } = $props();
</script>

<div class="empty panel">
	<p class="title">{title}</p>
	<p class="body">{body}</p>
	<a href="/install" class="btn btn-primary" style="text-decoration: none;"
		>{t('common.goToInstall')}</a
	>
</div>

<style>
	.empty {
		padding: 32px;
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: 8px;
	}
	.title {
		font-weight: 600;
	}
	.body {
		color: var(--ink-2);
		font-size: var(--text-sm);
		max-width: 48ch;
	}
</style>
