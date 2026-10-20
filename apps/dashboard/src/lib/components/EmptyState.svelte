<script lang="ts">
	import Icon from '$lib/components/Icon.svelte';
	import { t } from '$lib/i18n';

	let { title, body }: { title: string; body: string } = $props();
</script>

<div class="empty">
	<div class="glyph" aria-hidden="true">
		<Icon name="traffic" size={22} />
	</div>
	<p class="title">{title}</p>
	<p class="body">{body}</p>
	<a href="/install" class="btn btn-primary">{t('common.goToInstall')}</a>
</div>

<style>
	.empty {
		padding: 40px 32px;
		display: flex;
		flex-direction: column;
		align-items: center;
		text-align: center;
		gap: 6px;
		border: 1px dashed var(--border-strong);
		border-radius: var(--radius-lg);
		background: var(--surface-2);
	}
	.glyph {
		width: 44px;
		height: 44px;
		display: grid;
		place-items: center;
		margin-bottom: 8px;
		border-radius: 12px;
		color: var(--accent-text);
		background: var(--accent-tint);
	}
	.title {
		font-weight: 600;
		font-size: var(--text-md);
	}
	.body {
		color: var(--ink-2);
		font-size: var(--text-sm);
		max-width: 44ch;
		margin-bottom: 10px;
	}
</style>
