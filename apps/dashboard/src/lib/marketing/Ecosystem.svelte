<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import { NEXT_INSTALL } from '$lib/docs/pages/nextjs';
	import { GO_INSTALL } from '$lib/docs/pages/go';
	import { RB_INSTALL } from '$lib/docs/pages/ruby';
	import { PHP_INSTALL } from '$lib/docs/pages/php';
	import { WRANGLER_DEPLOY } from '$lib/docs/pages/cloudflare-worker';
	import { slugify } from '$lib/docs/inline';
	import { t } from '$lib/i18n';

	// Install lines are the docs pages' own constants. Python has none in the
	// docs: the package name is packages/sdk-python/pyproject.toml's `fencepost`.
	const PY_INSTALL = 'pip install fencepost';
	const first = (s: string) =>
		s
			.split('\n')
			.filter((l) => !l.startsWith('#'))[0]
			.replace(/\s+#.*$/, '');

	const RUNTIMES: {
		id: string;
		name: string;
		registry: string;
		install: string;
		docs: string;
		template?: string;
	}[] = [
		{
			id: 'next',
			name: 'Next.js',
			registry: 'npm',
			install: first(NEXT_INSTALL),
			docs: '/docs/nextjs',
			template: `/docs/nextjs#${slugify('Add the middleware')}`
		},
		{
			id: 'node',
			name: 'Node / Express',
			registry: 'npm',
			install: first(NEXT_INSTALL),
			docs: '/docs/nextjs',
			template: `/docs/nextjs#${slugify('Core API (any Node server)')}`
		},
		{
			id: 'worker',
			name: 'Cloudflare Worker',
			registry: 'template',
			install: WRANGLER_DEPLOY,
			docs: '/docs/cloudflare-worker',
			template: '/docs/cloudflare-worker'
		},
		{
			id: 'python',
			name: 'Python ASGI',
			registry: 'PyPI',
			install: PY_INSTALL,
			docs: '/docs/fastapi'
		},
		{ id: 'go', name: 'Go', registry: 'Go modules', install: first(GO_INSTALL), docs: '/docs/go' },
		{
			id: 'ruby',
			name: 'Ruby (Rack)',
			registry: 'RubyGems',
			install: first(RB_INSTALL),
			docs: '/docs/ruby'
		},
		{
			id: 'php',
			name: 'PHP (PSR-15)',
			registry: 'Packagist',
			install: first(PHP_INSTALL),
			docs: '/docs/php'
		}
	];

	let copied = $state('');

	async function copy(id: string, text: string) {
		try {
			await navigator.clipboard.writeText(text);
			copied = id;
			setTimeout(() => (copied = ''), 1500);
		} catch {
			copied = '';
		}
	}
</script>

<ul class="eco">
	{#each RUNTIMES as r (r.id)}
		<li class="panel rt">
			<div class="rt-head">
				<h3>{r.name}</h3>
				<span class="tag">{r.registry}</span>
			</div>
			<div class="cmd">
				<code>{r.install}</code>
				<button
					type="button"
					class="btn btn-ghost btn-sm"
					aria-label={t('pos.eco.copy', { name: r.name })}
					onclick={() => copy(r.id, r.install)}
					>{copied === r.id ? t('pos.eco.copied') : t('dir.copy')}</button
				>
			</div>
			<p class="links">
				<a href={localHref(r.docs)}>{t('pos.eco.docs')}<span class="sr-only">: {r.name}</span></a>
				{#if r.template}
					<a href={localHref(r.template)}
						>{t('pos.eco.template')}<span class="sr-only">: {r.name}</span></a
					>
				{/if}
			</p>
		</li>
	{/each}
	<li class="note">
		<h3>{t('pos.eco.templatesTitle')}</h3>
		<p>{t('pos.eco.templatesBody')}</p>
		<p class="muted">{t('pos.eco.worker')}</p>
	</li>
</ul>

<style>
	.eco {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 16px;
	}
	.rt {
		padding: 18px 18px 14px;
		display: flex;
		flex-direction: column;
		gap: 12px;
		min-width: 0;
	}
	.rt-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
	}
	h3 {
		font-size: var(--text-md);
		font-weight: 600;
		margin: 0;
	}
	.cmd {
		display: flex;
		align-items: center;
		gap: 6px;
		background: var(--bg-panel);
		border-radius: var(--radius);
		padding: 6px 6px 6px 12px;
		min-width: 0;
	}
	code {
		flex: 1;
		min-width: 0;
		font-family: var(--font-mono);
		font-size: var(--text-xs);
		overflow-wrap: anywhere;
	}
	.links {
		display: flex;
		gap: 16px;
		margin: 0;
		font-size: var(--text-sm);
		font-weight: 500;
	}
	.note {
		padding: 4px 4px 0;
	}
	.note p {
		margin: 8px 0 0;
		font-size: var(--text-sm);
		line-height: 1.55;
		color: var(--ink-2);
	}
	.note .muted {
		font-size: var(--text-xs);
	}
</style>
