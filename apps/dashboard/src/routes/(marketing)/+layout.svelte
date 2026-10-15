<script lang="ts">
	import { page } from '$app/state';
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';

	let { children } = $props();

	const links = [
		{ href: '/#how', label: 'How it works', path: null },
		{ href: '/crawlers', label: 'Bots', path: '/crawlers' },
		{ href: '/pricing', label: 'Pricing', path: '/pricing' },
		{ href: '/docs', label: 'Docs', path: '/docs' }
	];

	// A section is current on its index and every page below it (/docs/nextjs).
	const isCurrent = (path: string | null) =>
		path !== null && (page.url.pathname === path || page.url.pathname.startsWith(path + '/'));
</script>

<header class="topnav">
	<div class="wrap nav-inner">
		<a class="wordmark mono" href="/">fencepost</a>
		<nav class="nav-links" aria-label="Site">
			{#each links as link (link.href)}
				<a
					href={link.href}
					class:home-anchor={!link.path}
					aria-current={isCurrent(link.path) ? 'page' : undefined}>{link.label}</a
				>
			{/each}
		</nav>
		<div class="nav-end">
			<ThemeToggle />
			<a class="btn btn-primary nav-cta" href="/overview">Open dashboard &rarr;</a>
		</div>
	</div>
</header>

{@render children()}

<footer class="footer">
	<div class="wrap footer-inner">
		<span class="wordmark mono">fencepost</span>
		<span class="muted">Built in Vienna</span>
		<nav class="footer-links" aria-label="Footer">
			<a href="/#how">How it works</a>
			<a href="/crawlers">Bots</a>
			<a href="/pricing">Pricing</a>
			<a href="/docs">Docs</a>
			<a href="/status">Status</a>
			<a href="/overview">Open dashboard</a>
		</nav>
		<nav class="footer-links footer-legal" aria-label="Legal">
			<a href="/legal/imprint">Impressum</a>
			<a href="/legal/terms">Terms</a>
			<a href="/legal/privacy">Privacy</a>
		</nav>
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
		border-bottom: 1px solid var(--rule);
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
		border-top: 1px solid var(--rule);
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
		justify-content: flex-end;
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
