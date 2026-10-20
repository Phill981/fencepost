<script lang="ts">
	import { sectionId } from '$lib/docs/content';
	import DocBlocks from '$lib/docs/DocBlocks.svelte';
	import Inline from '$lib/docs/Inline.svelte';
	import { parseInline } from '$lib/docs/inline';
	import { getPage } from '$lib/docs/content';
	import { headOf, localizeDoc } from '$lib/docs/de';
	import { i18n, t } from '$lib/i18n';

	let { data } = $props();
	const local = $derived(localizeDoc(data.doc, i18n.locale));
	const doc = $derived(local.doc);
	const head = $derived(headOf(data.doc, i18n.locale));
	const titleOf = (slug: string, fallback: string) => {
		const p = getPage(slug);
		return p ? headOf(p, i18n.locale).title : fallback;
	};
	const plainLead = $derived(
		parseInline(head.lead)
			.map((s) => s.text)
			.join('')
	);
</script>

<svelte:head>
	<title>{t('docs.pageTitle', { title: head.title })}</title>
	<meta name="description" content={plainLead} />
</svelte:head>

<div class="page">
	<article>
		<header class="head">
			<p class="eyebrow mono">{head.group}</p>
			<h1>{head.title}</h1>
			<p class="lead"><Inline text={head.lead} /></p>
			{#if local.englishOnly}
				<p class="en-only" role="note">
					<span class="mono tag">{t('common.englishOnly')}</span>
					{t('docs.englishOnlyNote')}
				</p>
			{/if}
		</header>

		<div class="body" lang={local.englishOnly ? 'en' : undefined}>
			{#each doc.sections as section (sectionId(section))}
				<section id={sectionId(section)}>
					<h2>
						<a class="anchor" href="#{sectionId(section)}" aria-label={t('docs.anchor')}>#</a>
						{section.heading}
					</h2>
					<DocBlocks blocks={section.blocks} />
				</section>
			{/each}
		</div>

		<footer class="foot">
			<p class="muted sources">
				{t('docs.writtenFrom')}
				<span class="mono"
					>{#each doc.sources as src, i (src)}{i > 0 ? ', ' : ''}{src}{/each}</span
				>
				{t('docs.inRepo')}
			</p>
			<nav class="prevnext" aria-label={t('docs.prevNext')}>
				{#if data.prev}
					<a class="panel pn prev" href="/docs/{data.prev.slug}">
						<span class="muted">&larr; {t('docs.prev')}</span>
						<span>{titleOf(data.prev.slug, data.prev.title)}</span>
					</a>
				{:else}
					<span></span>
				{/if}
				{#if data.next}
					<a class="panel pn next" href="/docs/{data.next.slug}">
						<span class="muted">{t('docs.next')} &rarr;</span>
						<span>{titleOf(data.next.slug, data.next.title)}</span>
					</a>
				{/if}
			</nav>
		</footer>
	</article>

	<aside class="toc" aria-label={t('docs.onThisPage')}>
		<div class="toc-inner">
			<p class="toc-title">{t('docs.onThisPage')}</p>
			<ul lang={local.englishOnly ? 'en' : undefined}>
				{#each doc.sections as section (sectionId(section))}
					<li><a href="#{sectionId(section)}">{section.heading}</a></li>
				{/each}
			</ul>
		</div>
	</aside>
</div>

<style>
	.en-only {
		margin-top: 12px;
		padding: 8px 12px;
		border: 1px solid var(--border);
		border-left: 3px solid var(--warn);
		border-radius: var(--radius);
		background: var(--bg-panel);
		font-size: var(--text-sm);
	}
	.en-only .tag {
		font-size: var(--text-xs);
		color: var(--warn);
		margin-right: 6px;
	}
	.page {
		display: grid;
		grid-template-columns: minmax(0, 1fr) 200px;
		gap: 40px;
	}
	article {
		min-width: 0;
		max-width: 780px;
	}
	.head {
		padding: 16px 0 12px;
		border-bottom: 1px solid var(--border);
		margin-bottom: 8px;
	}
	.eyebrow {
		margin: 0 0 6px;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	h1 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.01em;
		margin: 0 0 10px;
	}
	.lead {
		margin: 0 0 12px;
		max-width: 68ch;
		font-size: var(--text-md);
		color: var(--ink-2);
		line-height: 1.55;
	}
	.lead :global(code) {
		font-size: 0.92em;
	}
	section {
		padding-top: 20px;
		scroll-margin-top: 68px;
	}
	h2 {
		position: relative;
		margin: 0 0 10px;
		font-size: var(--text-lg);
		font-weight: 600;
		letter-spacing: -0.01em;
	}
	.anchor {
		position: absolute;
		left: -18px;
		color: var(--ink-2);
		text-decoration: none;
		opacity: 0;
		transition: opacity 0.1s ease;
	}
	h2:hover .anchor,
	.anchor:focus-visible {
		opacity: 1;
	}
	.foot {
		margin-top: 40px;
		padding-top: 16px;
		border-top: 1px solid var(--border);
	}
	.sources {
		margin: 0 0 16px;
	}
	.sources .mono {
		font-size: var(--text-xs);
	}
	.prevnext {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 12px;
	}
	.pn {
		display: flex;
		flex-direction: column;
		gap: 2px;
		padding: 12px 14px;
		text-decoration: none;
		transition: border-color 0.15s ease;
	}
	.pn:hover {
		border-color: var(--ink-2);
	}
	.next {
		text-align: right;
		grid-column: 2;
	}
	.toc-inner {
		position: sticky;
		top: 68px;
		padding-top: 16px;
	}
	.toc-title {
		margin: 0 0 8px;
		font-size: var(--text-xs);
		font-weight: 500;
		text-transform: uppercase;
		letter-spacing: 0.06em;
		color: var(--ink-2);
	}
	.toc ul {
		margin: 0;
		padding: 0 0 0 10px;
		list-style: none;
		border-left: 1px solid var(--border);
	}
	.toc li {
		margin: 0 0 6px;
	}
	.toc a {
		font-size: var(--text-sm);
		color: var(--ink-2);
		text-decoration: none;
	}
	.toc a:hover {
		color: var(--ink);
	}
	@media (max-width: 1100px) {
		.page {
			grid-template-columns: minmax(0, 1fr);
		}
		.toc {
			display: none;
		}
	}
</style>
