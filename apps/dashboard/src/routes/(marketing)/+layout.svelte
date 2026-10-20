<script lang="ts">
	import { SHOW_AGENCIES } from '$lib/marketing/site';
	import { page } from '$app/state';
	import LanguageSwitch from '$lib/components/LanguageSwitch.svelte';
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';
	import { t, type MessageKey } from '$lib/i18n';

	let { children } = $props();

	const links: { href: string; label: MessageKey; path: string | null }[] = [
		{ href: '/#how', label: 'site.product', path: null },
		{ href: '/crawlers', label: 'site.bots', path: '/crawlers' },
		{ href: '/radar', label: 'site.radar', path: '/radar' },
		{ href: '/pricing', label: 'site.pricing', path: '/pricing' },
		{ href: '/docs', label: 'site.docs', path: '/docs' },
		...(SHOW_AGENCIES
			? [{ href: '/agencies', label: 'site.agencies' as MessageKey, path: '/agencies' }]
			: [])
	];

	// The directory pages (/bots/<slug>) belong to the Bots section.
	const isCurrent = (path: string | null) =>
		path !== null &&
		(page.url.pathname === path ||
			page.url.pathname.startsWith(path + '/') ||
			(path === '/crawlers' && page.url.pathname.startsWith('/bots/')));
</script>

<a class="skip-link" href="#main">{t('a11y.skipToContent')}</a>

<header class="topnav">
	<div class="wrap nav-inner">
		<a class="wordmark" href="/" aria-label={t('site.home')}
			><span class="mark" aria-hidden="true"></span>Fencepost</a
		>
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
		<span class="wordmark"><span class="mark" aria-hidden="true"></span>Fencepost</span>
		<span class="muted">{t('site.builtIn')}</span>
		<nav class="footer-links" aria-label={t('site.footer')}>
			<a href="/#how">{t('site.howItWorks')}</a>
			<a href="/crawlers">{t('site.botDirectory')}</a>
			<a href="/radar">{t('site.radar')}</a>
			{#if SHOW_AGENCIES}<a href="/agencies">{t('site.agencies')}</a>{/if}
			<a href="/gdpr">{t('site.gdpr')}</a>
			<a href="/resources">{t('site.resources')}</a>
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
		max-width: 1120px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
	}

	.topnav {
		position: sticky;
		top: 0;
		z-index: 10;
		background: color-mix(in srgb, var(--bg) 72%, transparent);
		backdrop-filter: blur(14px) saturate(1.3);
		-webkit-backdrop-filter: blur(14px) saturate(1.3);
		border-bottom: 1px solid var(--border);
	}
	.nav-inner {
		display: flex;
		align-items: center;
		gap: 32px;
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
	.mark {
		width: 20px;
		height: 20px;
		flex: none;
		border-radius: 6px;
		background: linear-gradient(
			135deg,
			var(--accent),
			color-mix(in srgb, var(--accent) 70%, var(--cat-4))
		);
		position: relative;
	}
	.mark::after {
		content: '';
		position: absolute;
		left: 5px;
		right: 5px;
		top: 8px;
		height: 4px;
		border-radius: 2px;
		background: var(--on-accent);
		opacity: 0.9;
	}
	.nav-links {
		display: flex;
		gap: 4px;
		flex: 1;
	}
	.nav-links a {
		display: inline-flex;
		align-items: center;
		height: 32px;
		padding: 0 12px;
		border-radius: 8px;
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink-2);
		text-decoration: none;
		transition:
			color var(--dur-fast) var(--ease),
			background var(--dur-fast) var(--ease);
	}
	.nav-links a:hover {
		color: var(--ink);
		background: var(--ink-soft);
	}
	.nav-links a[aria-current='page'] {
		color: var(--ink);
		background: var(--ink-soft);
	}
	.nav-end {
		display: flex;
		align-items: center;
		gap: 10px;
		margin-left: auto;
	}
	.nav-cta {
		margin-left: 6px;
	}

	.footer {
		border-top: 1px solid var(--border);
		margin-top: 0;
		background: var(--surface-2);
	}
	.footer-inner {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 16px 28px;
		padding-top: 48px;
		padding-bottom: 48px;
	}
	.footer-inner > .muted {
		font-size: var(--text-sm);
	}
	.footer-links {
		display: flex;
		flex-wrap: wrap;
		gap: 22px;
		margin-left: auto;
	}
	.footer-links a {
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink-2);
		text-decoration: none;
		transition: color var(--dur-fast) var(--ease);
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
		gap: 20px;
		padding-top: 20px;
		border-top: 1px solid var(--border);
	}
	.footer-legal .footer-links {
		margin-left: 0;
	}
	.footer-legal a {
		font-size: var(--text-xs);
		font-weight: 400;
	}
</style>
