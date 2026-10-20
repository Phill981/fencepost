<script lang="ts">
	import { page } from '$app/state';
	import { NAV } from '$lib/docs/content';
	import DocsSearch from '$lib/docs/DocsSearch.svelte';
	import { localizeNav } from '$lib/docs/de';
	import { i18n, t } from '$lib/i18n';

	const nav = $derived(localizeNav(NAV, i18n.locale));

	let { children } = $props();

	const current = $derived(page.url.pathname.replace(/\/$/, ''));
</script>

<div class="docs wrap" id="main" tabindex="-1">
	<aside class="sidebar" aria-label={t('docs.nav')}>
		<div class="sidebar-inner">
			<a class="docs-home mono" href="/docs" aria-current={current === '/docs' ? 'page' : undefined}
				>{t('docs.home')}</a
			>
			<DocsSearch />
			<nav>
				{#each nav as group (group.label)}
					<p class="group">{group.label}</p>
					<ul>
						{#each group.items as item (item.slug)}
							<li>
								<a
									href="/docs/{item.slug}"
									aria-current={current === `/docs/${item.slug}` ? 'page' : undefined}
									>{item.title}</a
								>
							</li>
						{/each}
					</ul>
				{/each}
				<p class="group">{t('docs.service')}</p>
				<ul>
					<li><a href="/status">{t('docs.status')}</a></li>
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
		max-width: 1240px;
		margin: 0 auto;
		padding-left: var(--gutter);
		padding-right: var(--gutter);
	}
	.docs {
		display: grid;
		grid-template-columns: 220px minmax(0, 1fr);
		gap: 40px;
	}
	.sidebar {
		border-right: 1px solid var(--border);
	}
	.sidebar-inner {
		position: sticky;
		top: 52px;
		max-height: calc(100vh - 52px);
		overflow-y: auto;
		padding: 28px 20px 28px 0;
		display: flex;
		flex-direction: column;
		gap: 16px;
	}
	.docs-home {
		font-weight: 600;
		text-decoration: none;
		color: var(--ink);
	}
	nav {
		display: flex;
		flex-direction: column;
	}
	.group {
		margin: 14px 0 6px;
		font-size: var(--text-xs);
		font-weight: 500;
		text-transform: uppercase;
		letter-spacing: 0.06em;
		color: var(--ink-2);
	}
	nav ul {
		margin: 0;
		padding: 0;
		list-style: none;
	}
	nav a {
		display: block;
		padding: 4px 8px;
		margin-left: -8px;
		font-size: var(--text-sm);
		color: var(--ink-2);
		text-decoration: none;
		border-radius: var(--radius);
	}
	nav a:hover {
		color: var(--ink);
	}
	nav a[aria-current='page'] {
		color: var(--ink);
		background: var(--bg-panel);
		box-shadow: inset 2px 0 0 var(--accent);
	}
	.main {
		min-width: 0;
		padding: 32px 0 0;
	}
</style>
