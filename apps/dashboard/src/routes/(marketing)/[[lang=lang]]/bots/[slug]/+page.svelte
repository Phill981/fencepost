<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import CodeBlock from '$lib/docs/CodeBlock.svelte';
	import { NEXT_MIDDLEWARE } from '$lib/docs/pages/nextjs';
	import SeoHead from '$lib/marketing/SeoHead.svelte';
	import { BOTS_VERSION, PURPOSE_INFO, verifySummary } from '$lib/marketing/bots-data';
	import {
		DEFAULT_ACTION,
		ROBOTS_ONLY_TOKENS,
		engineBySlug,
		familyBySlug,
		robotsSnippet,
		siblings,
		slugOf
	} from '$lib/marketing/directory';
	import { t } from '$lib/i18n';

	let { data } = $props();

	const family = $derived(familyBySlug(data.slug)!);
	const engine = $derived(engineBySlug(data.slug));
	const purpose = $derived(PURPOSE_INFO[family.purpose]);
	const action = $derived(DEFAULT_ACTION[family.purpose]);
	const robotsOnly = $derived(ROBOTS_ONLY_TOKENS.has(family.id));
	const others = $derived(siblings(family));
	const verify = $derived(family.verify.filter((v) => v !== 'none'));
	const rdnsSuffixes = $derived((engine?.rdns_suffixes ?? []).join(', '));

	const BADGE = { allow: 'badge-allow', limit: 'badge-warn', block: 'badge-block' } as const;
</script>

<SeoHead
	title={t('dir.title', { name: family.name, operator: family.operator })}
	ogTitle={t('dir.ogTitle', { name: family.name, operator: family.operator })}
	description={t('dir.description', {
		name: family.name,
		operator: family.operator,
		purpose: purpose.label
	})}
	path="/bots/{data.slug}"
	type="article"
/>

<main class="wrap" id="main" tabindex="-1">
	<nav class="crumbs" aria-label={t('dir.allFamilies')}>
		<a href={localHref('/crawlers')}>&larr; {t('dir.allFamilies')}</a>
	</nav>

	<header class="head">
		<p class="eyebrow">{t('dir.eyebrow', { operator: family.operator })}</p>
		<h1><span class="mono">{family.name}</span></h1>
		<p class="sub">{purpose.explain}</p>
		<p class="tags">
			<span class="badge">{purpose.label}</span>
			<span class="tag">{t('dir.version', { v: BOTS_VERSION })}</span>
		</p>
	</header>

	<div class="grid">
		<section class="panel facts" aria-labelledby="facts-h">
			<h2 id="facts-h">{t('dir.factsTitle')}</h2>
			<dl>
				<dt>{t('dir.operator')}</dt>
				<dd>{family.operator}</dd>
				<dt>{t('dir.purpose')}</dt>
				<dd>{purpose.label}</dd>
				<dt>{t('dir.uaTokens')}</dt>
				<dd class="mono">{family.ua_tokens.join(', ')}</dd>
				<dt>{t('dir.robotsToken')}</dt>
				<dd class="mono">{family.ua_tokens[0]}</dd>
				<dt>{t('dir.verify')}</dt>
				<dd>{verifySummary(family.verify)}</dd>
				<dt>{t('dir.ranges')}</dt>
				<dd>
					{#if family.ip_ranges.length}
						{t('dir.rangesCountLabel', { count: family.ip_ranges.length })}
					{:else}
						{t('dir.rangesNone')}
					{/if}
				</dd>
				<dt>{t('dir.docs')}</dt>
				<dd>
					{#if family.doc_url}
						<a href={family.doc_url} rel="noopener noreferrer" target="_blank"
							>{new URL(family.doc_url).host}<span class="sr-only">
								{t('auth.opensNewTab')}</span
							></a
						>
					{:else}
						{t('dir.docsNone')}
					{/if}
				</dd>
				<dt>{t('dir.firstSeen')}</dt>
				<dd>{t('dir.firstSeenBody')}</dd>
			</dl>
			{#if robotsOnly}
				<p class="callout">{t('dir.robotsOnly')}</p>
			{/if}
		</section>

		<section class="panel default" aria-labelledby="default-h">
			<h2 id="default-h">{t('dir.defaultTitle', { name: family.name })}</h2>
			<p class="action">
				<span class="badge {engine ? 'badge-allow' : BADGE[action]}"
					>{engine ? t('dir.default.allow') : t(`dir.default.${action}`)}</span
				>
			</p>
			<p>
				{engine
					? t('dir.defaultEngine', { name: family.name })
					: t(`dir.defaultWhy.${family.purpose}`)}
			</p>
			<p class="muted small">{t('dir.defaultMode')}</p>
		</section>
	</div>

	<section class="block" aria-labelledby="verify-h">
		<h2 id="verify-h">{t('dir.verify')}</h2>
		{#if verify.length === 0}
			<p>{t('dir.verifyNone')}</p>
		{/if}
		{#if verify.includes('ip')}
			<p>{t('dir.verifyIp')}</p>
		{/if}
		{#if verify.includes('rdns')}
			<p>{t('dir.verifyRdns', { suffixes: rdnsSuffixes || '—' })}</p>
		{/if}
		{#if verify.includes('wba')}
			<p>{t('dir.verifyWba', { origins: (family.wba_origins ?? []).join(', ') || '—' })}</p>
		{/if}
		{#if family.ip_ranges.length}
			<details class="ranges">
				<summary
					>{t('dir.rangesShow')} ({t('dir.rangesCountLabel', {
						count: family.ip_ranges.length
					})})</summary
				>
				<p class="muted small">
					{t('dir.rangesSource', { url: family.ip_ranges_url ?? '—', v: BOTS_VERSION })}
				</p>
				<ul class="prefixes mono">
					{#each family.ip_ranges as cidr (cidr)}<li>{cidr}</li>{/each}
				</ul>
			</details>
		{/if}
	</section>

	<section class="block" aria-labelledby="honours-h">
		<h2 id="honours-h">{t('dir.honours')}</h2>
		<p>{t('dir.honoursBody')}</p>
	</section>

	<div class="grid">
		<section class="block code-col" aria-labelledby="ask-h">
			<h2 id="ask-h">{t('dir.askTitle')}</h2>
			<p>{t('dir.askBody')}</p>
			<CodeBlock code={robotsSnippet(family)} lang="text" title="robots.txt" />
			<a class="btn" href={localHref('/radar')}>{t('dir.radarCta', { name: family.name })} &rarr;</a
			>
		</section>
		<section class="block code-col" aria-labelledby="enforce-h">
			<h2 id="enforce-h">{t('dir.enforceTitle')}</h2>
			<p>{t('dir.enforceBody', { name: family.name })}</p>
			<CodeBlock code={NEXT_MIDDLEWARE} lang="ts" title="middleware.ts" />
			<a class="btn btn-primary" href={localHref('/docs/getting-started')}
				>{t('dir.installCta')} &rarr;</a
			>
		</section>
	</div>

	{#if others.length}
		<section class="block" aria-labelledby="also-h">
			<h2 id="also-h">{t('dir.also', { operator: family.operator })}</h2>
			<ul class="chip-list">
				{#each others as o (o.id)}
					<li>
						<a href={localHref(`/bots/${slugOf(o.id)}`)}
							><span class="mono">{o.name}</span>
							<span class="muted">{PURPOSE_INFO[o.purpose].label}</span></a
						>
					</li>
				{/each}
			</ul>
		</section>
	{/if}

	<p class="muted small note">{t('dir.catalogNote')}</p>
</main>

<style>
	.wrap {
		max-width: 1120px;
		margin: 0 auto;
		padding: 0 24px 96px;
	}
	.crumbs {
		padding-top: 40px;
		font-size: var(--text-sm);
	}
	.head {
		padding: 24px 0 36px;
	}
	h1 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.1;
		margin: 14px 0 14px;
	}
	/* The name is a token, so mono — but at heading size, not the data size. */
	h1 .mono {
		font-size: inherit;
		letter-spacing: -0.02em;
	}
	.sub {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 62ch;
		margin: 0 0 16px;
	}
	.tags {
		display: flex;
		gap: 8px;
		align-items: center;
		margin: 0;
	}
	h2 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.015em;
		margin: 0 0 12px;
	}
	.grid {
		display: grid;
		grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
		gap: 20px;
		align-items: start;
	}
	.panel {
		padding: 24px 26px;
	}
	dl {
		display: grid;
		grid-template-columns: max-content 1fr;
		gap: 10px 20px;
		margin: 0;
		font-size: var(--text-sm);
	}
	dt {
		color: var(--ink-2);
		font-weight: 500;
	}
	dd {
		margin: 0;
		overflow-wrap: anywhere;
	}
	.callout {
		margin: 18px 0 0;
		padding: 10px 14px;
		border-left: 3px solid var(--accent);
		background: var(--accent-tint);
		border-radius: var(--radius);
		font-size: var(--text-sm);
		line-height: 1.55;
	}
	.default p {
		font-size: var(--text-sm);
		line-height: 1.6;
		margin: 0 0 12px;
	}
	.default .action {
		margin-bottom: 14px;
	}
	.small {
		font-size: var(--text-sm);
	}
	.block {
		padding-top: 44px;
	}
	.block p {
		font-size: var(--text-md);
		line-height: 1.6;
		color: var(--ink-2);
		max-width: 70ch;
		margin: 0 0 14px;
	}
	.code-col :global(.code-block),
	.code-col :global(figure) {
		margin-bottom: 16px;
	}
	.code-col .btn {
		margin-top: 4px;
	}
	.ranges {
		margin-top: 8px;
	}
	.ranges summary {
		cursor: pointer;
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--accent);
		width: fit-content;
		border-radius: var(--radius-sm);
	}
	.prefixes {
		list-style: none;
		margin: 12px 0 0;
		padding: 16px;
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
		gap: 4px 16px;
		font-size: var(--text-xs);
		background: var(--bg-panel);
		border-radius: var(--radius);
		max-height: 320px;
		overflow: auto;
	}
	.chip-list {
		list-style: none;
		display: flex;
		flex-wrap: wrap;
		gap: 10px;
		margin: 0;
		padding: 0;
	}
	.chip-list a {
		display: inline-flex;
		align-items: center;
		gap: 10px;
		height: 36px;
		padding: 0 16px;
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius-pill);
		box-shadow: var(--shadow-sm);
		color: var(--ink);
		text-decoration: none;
		font-size: var(--text-sm);
		transition:
			border-color var(--dur-fast) var(--ease),
			box-shadow var(--dur-fast) var(--ease);
	}
	.chip-list a:hover {
		border-color: var(--border-strong);
		box-shadow: var(--shadow-md);
	}
	.chip-list .muted {
		font-size: var(--text-xs);
	}
	.note {
		margin-top: 56px;
		padding-top: 20px;
		border-top: 1px solid var(--border);
		max-width: 80ch;
	}
</style>
