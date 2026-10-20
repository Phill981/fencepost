<script lang="ts">
	import { page } from '$app/state';
	import Inline from '$lib/docs/Inline.svelte';
	import { i18n, isLocale, setLocale, t, useLocaleForView } from '$lib/i18n';
	import { LEGAL_PAGES, TEMPLATE_NOTICE } from './index';
	import type { Lang, LegalPageContent } from './types';

	let {
		content,
		preview = false,
		previewLang = 'de'
	}: {
		content: LegalPageContent;
		/** The admin panel's live preview: no head tags, no page nav, `previewLang` only. */
		preview?: boolean;
		previewLang?: Lang;
	} = $props();

	// The German text is authoritative. The page follows the UI language; an
	// explicit ?lang=de|en (shareable links) wins and switches the site chrome
	// for this view too, without storing it.
	const query = $derived(preview ? null : page.url.searchParams.get('lang'));
	const lang = $derived<Lang>(preview ? previewLang : isLocale(query) ? query : i18n.locale);
	$effect(() => {
		if (isLocale(query) && query !== i18n.locale) useLocaleForView(query);
	});
	const doc = $derived(content.docs[lang]);
	const href = (slug: string, l: Lang) => `/legal/${slug}${isLocale(query) ? `?lang=${l}` : ''}`;
	const langHref = (l: Lang) => `/legal/${content.slug}?lang=${l}`;
</script>

<svelte:head>
	{#if !preview}
		<title>{doc.title} — Fencepost</title>
		<meta name="robots" content="noindex" />
	{/if}
</svelte:head>

<svelte:element
	this={preview ? 'article' : 'main'}
	class="wrap"
	class:preview
	id={preview ? undefined : 'main'}
	tabindex={preview ? undefined : -1}
	{lang}
>
	{#if !preview}
		<nav class="legal-nav" aria-label={t('site.legal')}>
			<div class="pages">
				{#each LEGAL_PAGES as p (p.slug)}
					<a href={href(p.slug, lang)} aria-current={p.slug === content.slug ? 'page' : undefined}
						>{p.nav[lang]}</a
					>
				{/each}
			</div>
			<div class="langs" role="group" aria-label="Sprache / Language">
				<a
					href={langHref('de')}
					lang="de"
					hreflang="de"
					aria-current={lang === 'de' ? 'true' : undefined}
					onclick={() => setLocale('de')}>Deutsch</a
				>
				<a
					href={langHref('en')}
					lang="en"
					hreflang="en"
					aria-current={lang === 'en' ? 'true' : undefined}
					onclick={() => setLocale('en')}>English</a
				>
			</div>
		</nav>
	{/if}

	<header class="head">
		<h1>{doc.title}</h1>
		<p class="lead"><Inline text={doc.lead} /></p>
	</header>

	<aside class="notice" role="note">
		<Inline text={TEMPLATE_NOTICE[lang]} />
	</aside>

	{#each doc.sections as section (section.id)}
		<section id={section.id}>
			<h2>{section.heading}</h2>
			{#each section.blocks as block, i (i)}
				{#if block.type === 'p'}
					<p><Inline text={block.text} /></p>
				{:else if block.type === 'list'}
					<ul>
						{#each block.items as item, j (j)}
							<li><Inline text={item} /></li>
						{/each}
					</ul>
				{:else if block.type === 'rows'}
					<dl class="rows">
						{#each block.rows as [label, value] (label)}
							<dt><Inline text={label} /></dt>
							<dd><Inline text={value} /></dd>
						{/each}
					</dl>
				{:else}
					<p class="note"><Inline text={block.text} /></p>
				{/if}
			{/each}
		</section>
	{/each}

	<section id="sources" class="sources">
		<h2>{lang === 'de' ? 'Rechtsgrundlagen' : 'Sources'}</h2>
		<!-- Statutes and regulations are cited under their official titles, in either language. -->
		<ul data-i18n-skip>
			{#each content.sources as src (src.href)}
				<li><a href={src.href} rel="noopener noreferrer">{src.label}</a></li>
			{/each}
		</ul>
	</section>
</svelte:element>

<style>
	.wrap {
		max-width: 760px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
		padding-bottom: 96px;
	}
	.wrap.preview {
		padding: 0 8px 24px;
	}
	.legal-nav {
		display: flex;
		align-items: center;
		gap: 16px;
		padding-top: 36px;
		font-size: var(--text-sm);
		font-weight: 500;
	}
	.legal-nav .pages,
	.legal-nav .langs {
		display: flex;
		gap: 14px;
	}
	.legal-nav .langs {
		margin-left: auto;
	}
	.legal-nav a {
		color: var(--ink-2);
		text-decoration: none;
	}
	.legal-nav a:hover,
	.legal-nav a[aria-current] {
		color: var(--ink);
		text-decoration: underline;
		text-decoration-color: var(--accent);
	}
	.head {
		padding: 40px 0 16px;
	}
	h1 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.1;
		margin: 0 0 14px;
	}
	.lead {
		margin: 0;
		font-size: var(--text-lg);
		color: var(--ink-2);
		line-height: 1.55;
	}
	.notice {
		border-left: 3px solid var(--warn);
		background: var(--warn-tint);
		border-radius: 0 var(--radius) var(--radius) 0;
		padding: 12px 16px;
		font-size: var(--text-sm);
		line-height: 1.55;
		margin: 16px 0 8px;
	}
	section {
		margin-top: 36px;
	}
	h2 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.015em;
		margin: 0 0 12px;
	}
	p,
	li {
		line-height: 1.6;
		max-width: 70ch;
	}
	p {
		margin: 0 0 10px;
	}
	ul {
		margin: 0 0 10px;
		padding-left: 20px;
		list-style: disc;
	}
	li {
		margin-bottom: 6px;
	}
	.rows {
		display: grid;
		grid-template-columns: minmax(160px, 34%) 1fr;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		margin: 0 0 10px;
	}
	.rows dt,
	.rows dd {
		margin: 0;
		padding: 10px 14px;
		border-bottom: 1px solid var(--border);
		font-size: var(--text-sm);
		line-height: 1.5;
	}
	.rows dt {
		color: var(--ink-2);
		background: var(--bg-panel);
	}
	.rows dt:last-of-type,
	.rows dd:last-of-type {
		border-bottom: 0;
	}
	.note {
		border-left: 3px solid var(--accent);
		padding-left: 12px;
	}
	.sources ul {
		font-size: var(--text-sm);
	}
</style>
