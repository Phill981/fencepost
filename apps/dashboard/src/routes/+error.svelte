<script lang="ts">
	/* SvelteKit's own error page is English only; this one follows the UI language. */
	import { page } from '$app/state';
	import { t } from '$lib/i18n';
</script>

<svelte:head><title>{page.status} — Fencepost</title></svelte:head>

<main id="main" class="error-page">
	<p class="status mono">{page.status}</p>
	<h1>{page.status === 404 ? t('common.notFoundTitle') : t('common.errorTitle')}</h1>
	<p class="muted">{page.status === 404 ? t('common.notFoundLede') : t('common.errorLede')}</p>
	<a class="btn" href="/">{t('common.toHome')}</a>
</main>

<style>
	.error-page {
		max-width: 560px;
		margin: 96px auto;
		padding: 0 24px;
	}
	.status {
		color: var(--ink-2);
		margin: 0 0 8px;
	}
</style>
