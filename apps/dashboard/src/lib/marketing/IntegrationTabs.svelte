<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import { t } from '$lib/i18n';
	import { tabKeydown } from '$lib/a11y/tabs';
	import { highlight, type Lang } from '$lib/utils/highlight';
	import { NEXT_MIDDLEWARE } from '$lib/docs/pages/nextjs';
	import { PY_QUICKSTART } from '$lib/docs/pages/fastapi';
	import { GO_USAGE } from '$lib/docs/pages/go';
	import { RB_RAILS } from '$lib/docs/pages/ruby';
	import { PHP_SLIM } from '$lib/docs/pages/php';
	import {
		WRANGLER_DEPLOY,
		WRANGLER_SECRET,
		WRANGLER_TOML
	} from '$lib/docs/pages/cloudflare-worker';
	import { CLI_INSTALL } from '$lib/docs/pages/cli';
	import { MCP_CLAUDE_CODE } from '$lib/docs/pages/mcp';

	// The snippets are the docs pages' own constants, so the landing page can
	// never show an install line the docs do not.
	type Id = 'next' | 'worker' | 'python' | 'go' | 'ruby' | 'php' | 'cli' | 'mcp';

	const TABS: { id: Id; label: string; lang: Lang; code: string; href: string }[] = [
		{
			id: 'next',
			label: 'Next.js / Node',
			lang: 'ts',
			code: NEXT_MIDDLEWARE,
			href: '/docs/nextjs'
		},
		{
			id: 'worker',
			label: 'Cloudflare Worker',
			lang: 'sh',
			code: `${WRANGLER_TOML}\n\n${WRANGLER_SECRET}\n${WRANGLER_DEPLOY}`,
			href: '/docs/cloudflare-worker'
		},
		{
			id: 'python',
			label: 'Python ASGI',
			lang: 'python',
			code: PY_QUICKSTART,
			href: '/docs/fastapi'
		},
		{ id: 'go', label: 'Go', lang: 'go', code: GO_USAGE, href: '/docs/go' },
		{ id: 'ruby', label: 'Ruby (Rack)', lang: 'ruby', code: RB_RAILS, href: '/docs/ruby' },
		{ id: 'php', label: 'PHP (PSR-15)', lang: 'php', code: PHP_SLIM, href: '/docs/php' },
		{ id: 'cli', label: 'CLI', lang: 'sh', code: CLI_INSTALL, href: '/docs/cli' },
		{ id: 'mcp', label: 'MCP', lang: 'sh', code: MCP_CLAUDE_CODE, href: '/docs/mcp' }
	];
	const IDS = TABS.map((x) => x.id);

	let current = $state<Id>('next');
	let copied = $state('');
	const tab = $derived(TABS.find((x) => x.id === current) ?? TABS[0]);

	async function copy(text: string, what: string) {
		try {
			await navigator.clipboard.writeText(text);
			copied = what;
			setTimeout(() => (copied = ''), 2000);
		} catch {
			copied = '';
		}
	}
</script>

<div class="integrations">
	<div class="tabs" role="tablist" aria-label={t('home.int.tabs')}>
		{#each TABS as x, i (x.id)}
			{#if i === 6}<span class="divider" aria-hidden="true"></span>{/if}
			<button
				class="tab"
				role="tab"
				id="int-{x.id}"
				aria-controls="int-panel"
				aria-selected={current === x.id}
				tabindex={current === x.id ? 0 : -1}
				class:active={current === x.id}
				onclick={() => (current = x.id)}
				onkeydown={(e) => tabKeydown(e, IDS, current, (v) => (current = v), 'int')}
				>{x.label}</button
			>
		{/each}
	</div>
	<div class="body" role="tabpanel" id="int-panel" aria-labelledby="int-{current}">
		<div class="code panel">
			<!-- eslint-disable-next-line svelte/no-at-html-tags -- static snippets, highlighter escapes all input -->
			<pre tabindex="0">{@html highlight(tab.code, tab.lang)}</pre>
			<button
				class="btn copy"
				aria-label={t('install.copySnippet')}
				onclick={() => copy(tab.code, tab.id)}
			>
				{copied === tab.id ? t('common.copied') : t('common.copy')}
			</button>
			<span class="sr-only" role="status"
				>{copied === tab.id ? t('install.copiedAnnounce') : ''}</span
			>
		</div>
		<div class="aside">
			<p>{t(`home.int.${tab.id}.note`)}</p>
			<a href={localHref(tab.href)}>{t('home.int.docs')} &rarr;</a>
		</div>
	</div>
</div>

<style>
	.tabs {
		flex-wrap: wrap;
		margin-bottom: 24px;
	}
	.divider {
		width: 1px;
		height: 18px;
		margin: 0 6px;
		background: var(--border-strong);
	}
	.body {
		display: grid;
		grid-template-columns: minmax(0, 1fr) 300px;
		gap: 32px;
		align-items: start;
	}
	.code {
		position: relative;
		padding: 22px 24px;
		overflow-x: auto;
		min-height: 200px;
		background: var(--bg-panel);
		border-color: transparent;
		box-shadow: none;
	}
	.code pre {
		font-size: var(--text-sm);
		line-height: 1.7;
		white-space: pre;
		margin: 0;
	}
	/* Highlighter tokens arrive via {@html}, so they need :global. */
	.code pre :global(.tok-comment) {
		color: var(--ink-2);
		font-style: italic;
	}
	.code pre :global(.tok-string) {
		color: var(--accent);
	}
	.code pre :global(.tok-keyword) {
		font-weight: 600;
	}
	.copy {
		position: absolute;
		top: 12px;
		right: 12px;
		height: 28px;
		padding: 0 10px;
		font-size: var(--text-xs);
	}
	.aside {
		padding-top: 4px;
	}
	.aside p {
		font-size: var(--text-md);
		line-height: 1.6;
		color: var(--ink-2);
		margin: 0 0 14px;
	}
	.aside a {
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--accent);
		text-decoration: none;
	}
	.aside a:hover {
		text-decoration: underline;
	}
</style>
