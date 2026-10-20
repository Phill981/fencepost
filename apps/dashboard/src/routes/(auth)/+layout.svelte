<script lang="ts">
	import { siteLink } from '$lib/marketing/lang';
	import Logo from '$lib/components/Logo.svelte';
	import LanguageSwitch from '$lib/components/LanguageSwitch.svelte';
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';
	import { t } from '$lib/i18n';

	let { children } = $props();
</script>

<a class="skip-link" href="#main">{t('a11y.skipToContent')}</a>

<header class="topnav">
	<div class="wrap nav-inner">
		<a class="wordmark" href={siteLink('/')} aria-label={t('site.home')}
			><Logo height={24} label="Fencepost" /></a
		>
		<div class="nav-end">
			<a class="docs" href={siteLink('/docs')}>{t('auth.docs')}</a>
			<LanguageSwitch compact />
			<ThemeToggle />
		</div>
	</div>
</header>

<main class="wrap auth-main glow-bg" id="main" tabindex="-1">
	{@render children()}
</main>

<style>
	.wrap {
		max-width: 1120px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
	}
	.topnav {
		background: transparent;
	}
	.nav-inner {
		display: flex;
		align-items: center;
		height: 64px;
	}
	.wordmark {
		display: inline-flex;
		align-items: center;
		gap: 9px;
		font-weight: 600;
		font-size: var(--text-md);
		letter-spacing: -0.02em;
		color: var(--ink);
		text-decoration: none;
	}
	.nav-end {
		display: flex;
		align-items: center;
		gap: 12px;
		margin-left: auto;
	}
	.docs {
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink-2);
		text-decoration: none;
	}
	.docs:hover {
		color: var(--ink);
	}
	.auth-main {
		padding-top: 40px;
		padding-bottom: 96px;
		min-height: calc(100vh - 64px);
	}
	.auth-main::before {
		inset: -64px -200px 0;
		background:
			radial-gradient(45% 45% at 50% 0%, var(--glow-accent), transparent 70%),
			radial-gradient(30% 30% at 85% 30%, var(--glow-warm), transparent 70%);
	}
	/* The form column of AuthShell. */
	.auth-main :global(.form-card) {
		padding: 36px;
	}
	.auth-main :global(.form-card h1) {
		font-size: var(--text-2xl);
		letter-spacing: -0.02em;
		margin-bottom: 8px;
	}
	.auth-main :global(.row-2) {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 14px;
	}
	.auth-main :global(.check) {
		display: flex;
		gap: 10px;
		align-items: flex-start;
		font-size: var(--text-sm);
		line-height: 1.5;
		color: var(--ink-2);
	}
	.auth-main :global(.check input) {
		margin-top: 3px;
		flex: none;
	}
	.auth-main :global(.btn-busy) {
		position: relative;
	}
	.auth-main :global(.spinner) {
		width: 14px;
		height: 14px;
		border-radius: 50%;
		border: 2px solid currentColor;
		border-right-color: transparent;
		animation: spin 0.8s linear infinite;
	}
	@keyframes spin {
		to {
			transform: rotate(360deg);
		}
	}
	/* Shared by the auth pages: one centred card. */
	.auth-main :global(.auth-card) {
		max-width: 440px;
		margin: 0 auto;
		padding: 32px;
		animation: fade-up 0.4s var(--ease) both;
	}
	.auth-main :global(.auth-card h1) {
		font-size: var(--text-xl);
		letter-spacing: -0.02em;
		margin-bottom: 6px;
	}
	.auth-main :global(.lede) {
		color: var(--ink-2);
		font-size: var(--text-sm);
		line-height: 1.55;
		margin-bottom: 24px;
	}
	.auth-main :global(.field) {
		display: flex;
		flex-direction: column;
		gap: 6px;
		margin-bottom: 16px;
		font-size: var(--text-sm);
		font-weight: 500;
	}
	.auth-main :global(.field .input) {
		width: 100%;
		height: 40px;
		font-weight: 400;
	}
	.auth-main :global(.btn-block) {
		width: 100%;
		justify-content: center;
		height: 40px;
		font-size: var(--text-md);
	}
	.auth-main :global(.error) {
		color: var(--block);
		font-size: var(--text-sm);
		margin: 8px 0;
	}
	.auth-main :global(.divider) {
		display: flex;
		align-items: center;
		gap: 10px;
		margin: 20px 0;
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
		margin-top: 22px;
		font-size: var(--text-sm);
		color: var(--ink-2);
		text-align: center;
	}
	.auth-main :global(.note) {
		font-size: var(--text-sm);
		line-height: 1.55;
		color: var(--ink-2);
		padding: 12px 14px;
		border-radius: var(--radius);
		background: var(--bg-panel);
	}
</style>
