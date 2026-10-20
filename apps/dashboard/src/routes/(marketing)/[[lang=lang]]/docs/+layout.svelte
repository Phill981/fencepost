<script lang="ts">
	import { localHref, splitLang } from '$lib/marketing/lang';
	import { page } from '$app/state';
	import { NAV } from '$lib/docs/content';
	import DocsSearch from '$lib/docs/DocsSearch.svelte';
	import { localizeNav } from '$lib/docs/de';
	import { i18n, t } from '$lib/i18n';

	const nav = $derived(localizeNav(NAV, i18n.locale));

	let { children } = $props();

	const current = $derived(splitLang(page.url.pathname).path.replace(/\/$/, ''));
</script>

<div class="docs wrap" id="main" tabindex="-1">
	<aside class="sidebar" aria-label={t('docs.nav')}>
		<div class="sidebar-inner">
			<a
				class="docs-home"
				href={localHref('/docs')}
				aria-current={current === '/docs' ? 'page' : undefined}>{t('docs.home')}</a
			>
			<DocsSearch />
			<nav>
				{#each nav as group (group.label)}
					<p class="group">{group.label}</p>
					<ul>
						{#each group.items as item (item.slug)}
							<li>
								<a
									href={localHref(`/docs/${item.slug}`)}
									aria-current={current === `/docs/${item.slug}` ? 'page' : undefined}
									>{item.title}</a
								>
							</li>
						{/each}
					</ul>
				{/each}
				<p class="group">{t('docs.service')}</p>
				<ul>
					<li><a href={localHref('/status')}>{t('docs.status')}</a></li>
				</ul>
			</nav>
		</div>
	</aside>
	<div class="main">
		{@render children()}
	</div>
</div>

<style>
	.wrap {
		max-width: 1280px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
	}
	.docs {
		display: grid;
		grid-template-columns: 240px minmax(0, 1fr);
		gap: 56px;
		min-height: calc(100vh - 64px);
	}
	.sidebar {
		border-right: 1px solid var(--border);
	}
	.sidebar-inner {
		position: sticky;
		top: 64px;
		max-height: calc(100vh - 64px);
		overflow-y: auto;
		padding: 32px 20px 32px 0;
		display: flex;
		flex-direction: column;
		gap: 14px;
	}
	.docs-home {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		font-weight: 600;
		font-size: var(--text-md);
		letter-spacing: -0.01em;
		text-decoration: none;
		color: var(--ink);
	}
	.docs-home::before {
		content: '';
		width: 8px;
		height: 8px;
		border-radius: 50%;
		background: var(--accent);
	}
	nav {
		display: flex;
		flex-direction: column;
	}
	.group {
		margin: 18px 0 6px;
		padding: 0 10px;
		font-size: 11px;
		font-weight: 600;
		color: var(--ink-2);
	}
	nav ul {
		margin: 0;
		padding: 0;
		list-style: none;
		display: flex;
		flex-direction: column;
		gap: 1px;
	}
	nav a {
		display: block;
		padding: 6px 10px;
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink-2);
		text-decoration: none;
		border-radius: 8px;
		transition:
			background var(--dur-fast) var(--ease),
			color var(--dur-fast) var(--ease);
	}
	nav a:hover {
		color: var(--ink);
		background: var(--ink-soft);
	}
	nav a[aria-current='page'] {
		color: var(--accent-text);
		font-weight: 600;
		background: var(--accent-tint);
	}
	.main {
		min-width: 0;
		padding: 40px 0 96px;
	}
</style>
