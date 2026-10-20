<script lang="ts">
	import { page } from '$app/state';
	import LanguageSwitch from '$lib/components/LanguageSwitch.svelte';
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';
	import { t, type MessageKey } from '$lib/i18n';

	let { children } = $props();

	const links: { href: string; label: MessageKey; path: string | null }[] = [
		{ href: '/#how', label: 'site.howItWorks', path: null },
		{ href: '/crawlers', label: 'site.bots', path: '/crawlers' },
		{ href: '/pricing', label: 'site.pricing', path: '/pricing' },
		{ href: '/docs', label: 'site.docs', path: '/docs' }
	];

	// A section is current on its index and every page below it (/docs/nextjs).
	const isCurrent = (path: string | null) =>
		path !== null && (page.url.pathname === path || page.url.pathname.startsWith(path + '/'));
</script>

<a class="skip-link" href="#main">{t('a11y.skipToContent')}</a>

<header class="topnav">
	<div class="wrap nav-inner">
		<a class="wordmark mono" href="/" aria-label={t('site.home')}>fencepost</a>
		<nav class="nav-links" aria-label={t('site.nav')}>
			{#each links as link (link.href)}
				<a
					href={link.href}
					class:home-anchor={!link.path}
					aria-current={isCurrent(link.path) ? 'page' : undefined}>{t(link.label)}</a
				>
			{/each}
		</nav>
		<div class="nav-end">
			<LanguageSwitch compact />
			<ThemeToggle />
			<a class="btn btn-primary nav-cta" href="/overview">{t('site.openDashboard')} &rarr;</a>
		</div>
	</div>
</header>

{@render children()}

<footer class="footer">
	<div class="wrap footer-inner">
		<span class="wordmark mono">fencepost</span>
		<span class="muted">{t('site.builtIn')}</span>
		<nav class="footer-links" aria-label={t('site.footer')}>
			<a href="/#how">{t('site.howItWorks')}</a>
			<a href="/crawlers">{t('site.bots')}</a>
			<a href="/pricing">{t('site.pricing')}</a>
			<a href="/docs">{t('site.docs')}</a>
			<a href="/status">{t('site.status')}</a>
			<a href="/overview">{t('site.openDashboard')}</a>
		</nav>
		<div class="footer-legal">
			<LanguageSwitch />
			<nav class="footer-links" aria-label={t('site.legal')}>
				<a href="/legal/imprint">{t('site.imprint')}</a>
				<a href="/legal/terms">{t('site.terms')}</a>
				<a href="/legal/privacy">{t('site.privacy')}</a>
			</nav>
		</div>
	</div>
</footer>

<style>
	/* Smooth anchor scrolling for the marketing pages, motion-pref aware. */
	@media (prefers-reduced-motion: no-preference) {
		:global(html) {
			scroll-behavior: smooth;
		}
	}

	.wrap {
		max-width: 1040px;
		margin: 0 auto;
		padding-left: var(--gutter);
		padding-right: var(--gutter);
	}

	.topnav {
		position: sticky;
		top: 0;
		z-index: 10;
		background: var(--bg);
		border-bottom: 1px solid var(--border);
	}
	.nav-inner {
		display: flex;
		align-items: center;
		gap: 20px;
		height: 52px;
	}
	.wordmark {
		font-weight: 600;
		font-size: var(--text-md);
		text-decoration: none;
	}
	.nav-links {
		display: flex;
		gap: 18px;
		flex: 1;
	}
	.nav-links a {
		font-size: var(--text-sm);
		color: var(--ink-2);
		text-decoration: none;
	}
	.nav-links a:hover,
	.nav-links a[aria-current='page'] {
		color: var(--ink);
	}
	.nav-end {
		display: flex;
		align-items: center;
		gap: 8px;
		margin-left: auto;
	}
	.nav-cta {
		text-decoration: none;
	}
	@media (max-width: 620px) {
		.nav-links {
			gap: 12px;
		}
		.nav-links a {
			font-size: var(--text-xs);
		}
	}
	@media (max-width: 480px) {
		.nav-inner {
			gap: 12px;
		}
		/* The section anchor stays reachable from the footer on small screens. */
		.nav-links a.home-anchor {
			display: none;
		}
	}

	.footer {
		border-top: 1px solid var(--border);
		margin-top: 56px;
	}
	.footer-inner {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 12px 24px;
		padding-top: 28px;
		padding-bottom: 28px;
	}
	.footer-links {
		display: flex;
		flex-wrap: wrap;
		gap: 16px;
		margin-left: auto;
	}
	.footer-links a {
		font-size: var(--text-sm);
		color: var(--ink-2);
		text-decoration: none;
	}
	.footer-links a:hover {
		color: var(--ink);
	}
	/* Impressum, terms and privacy: their own row, always one click away. */
	.footer-legal {
		width: 100%;
		display: flex;
		align-items: center;
		justify-content: flex-end;
		gap: 16px;
	}
	.footer-legal .footer-links {
		margin-left: 0;
	}
	.footer-legal a {
		font-size: var(--text-xs);
	}
	@media (max-width: 620px) {
		.footer-links {
			margin-left: 0;
			width: 100%;
		}
	}
</style>
