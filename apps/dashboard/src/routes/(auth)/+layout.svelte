<script lang="ts">
	import LanguageSwitch from '$lib/components/LanguageSwitch.svelte';
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';
	import { t } from '$lib/i18n';

	let { children } = $props();
</script>

<a class="skip-link" href="#main">{t('a11y.skipToContent')}</a>

<header class="topnav">
	<div class="wrap nav-inner">
		<a class="wordmark mono" href="/" aria-label={t('site.home')}>fencepost</a>
		<div class="nav-end">
			<a class="docs" href="/docs">{t('auth.docs')}</a>
			<LanguageSwitch compact />
			<ThemeToggle />
		</div>
	</div>
</header>

<main class="wrap auth-main" id="main" tabindex="-1">
	{@render children()}
</main>

<style>
	.wrap {
		max-width: 1040px;
		margin: 0 auto;
		padding-left: var(--gutter);
		padding-right: var(--gutter);
	}
	.topnav {
		border-bottom: 1px solid var(--border);
		background: var(--bg);
	}
	.nav-inner {
		display: flex;
		align-items: center;
		height: 52px;
	}
	.wordmark {
		font-weight: 600;
		font-size: var(--text-md);
		text-decoration: none;
	}
	.nav-end {
		display: flex;
		align-items: center;
		gap: 16px;
		margin-left: auto;
	}
	.docs {
		font-size: var(--text-sm);
		color: var(--ink-2);
		text-decoration: none;
	}
	.docs:hover {
		color: var(--ink);
	}
	.auth-main {
		padding-top: 56px;
		padding-bottom: 56px;
	}
	/* Shared by the auth pages: one centred card. */
	.auth-main :global(.auth-card) {
		max-width: 400px;
		margin: 0 auto;
		padding: 24px;
	}
	.auth-main :global(.auth-card h1) {
		margin-bottom: 4px;
	}
	.auth-main :global(.lede) {
		color: var(--ink-2);
		font-size: var(--text-sm);
		margin-bottom: 20px;
	}
	.auth-main :global(.field) {
		display: flex;
		flex-direction: column;
		gap: 4px;
		margin-bottom: 12px;
		font-size: var(--text-sm);
	}
	.auth-main :global(.field .input) {
		width: 100%;
		height: 32px;
	}
	.auth-main :global(.btn-block) {
		width: 100%;
		justify-content: center;
		height: 32px;
	}
	.auth-main :global(.error) {
		color: var(--block);
		font-size: var(--text-sm);
		margin: 8px 0;
	}
	.auth-main :global(.divider) {
		display: flex;
		align-items: center;
		gap: 8px;
		margin: 16px 0;
		color: var(--ink-2);
		font-size: var(--text-xs);
	}
	.auth-main :global(.divider::before),
	.auth-main :global(.divider::after) {
		content: '';
		flex: 1;
		border-top: 1px solid var(--border);
	}
	.auth-main :global(.switch) {
		margin-top: 16px;
		font-size: var(--text-sm);
		color: var(--ink-2);
		text-align: center;
	}
</style>
