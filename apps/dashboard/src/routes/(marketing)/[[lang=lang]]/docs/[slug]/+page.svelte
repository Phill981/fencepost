<script lang="ts">
	import SeoHead from '$lib/marketing/SeoHead.svelte';
	import { localHref } from '$lib/marketing/lang';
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

<SeoHead
	title={t('docs.pageTitle', { title: head.title })}
	ogTitle={head.title}
	description={plainLead}
	path="/docs/{data.doc.slug}"
	type="article"
/>

<div class="page">
	<article>
		<header class="head">
			<p class="eyebrow">{head.group}</p>
			<h1>{head.title}</h1>
			<p class="lead"><Inline text={head.lead} /></p>
			{#if local.englishOnly}
				<p class="en-only" role="note">
					<span class="tag tag-warn">{t('common.englishOnly')}</span>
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
					<a class="panel pn prev" href={localHref(`/docs/${data.prev.slug}`)}>
						<span class="muted">&larr; {t('docs.prev')}</span>
						<span>{titleOf(data.prev.slug, data.prev.title)}</span>
					</a>
				{:else}
					<span></span>
				{/if}
				{#if data.next}
					<a class="panel pn next" href={localHref(`/docs/${data.next.slug}`)}>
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
		display: flex;
		align-items: center;
		gap: 10px;
		margin-top: 16px;
		padding: 10px 14px;
		border: 1px solid var(--border);
		border-left: 3px solid var(--warn);
		border-radius: var(--radius);
		background: var(--surface);
		font-size: var(--text-sm);
	}
	.page {
		display: grid;
		grid-template-columns: minmax(0, 1fr) 220px;
		gap: 56px;
	}
	article {
		min-width: 0;
		max-width: 760px;
	}
	.head {
		padding: 8px 0 24px;
		border-bottom: 1px solid var(--border);
		margin-bottom: 8px;
	}
	.head .eyebrow {
		margin: 0 0 12px;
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
		max-width: 64ch;
		font-size: var(--text-lg);
		color: var(--ink-2);
		line-height: 1.55;
	}
	.lead :global(code) {
		font-size: 0.9em;
	}
	.body {
		font-size: var(--text-md);
	}
	section {
		padding-top: 36px;
		scroll-margin-top: 84px;
	}
	h2 {
		position: relative;
		margin: 0 0 14px;
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.02em;
	}
	.anchor {
		position: absolute;
		left: -22px;
		color: var(--accent);
		text-decoration: none;
		opacity: 0;
		transition: opacity var(--dur-fast) var(--ease);
	}
	h2:hover .anchor,
	.anchor:focus-visible {
		opacity: 1;
	}
	.foot {
		margin-top: 56px;
		padding-top: 24px;
		border-top: 1px solid var(--border);
	}
	.sources {
		margin: 0 0 20px;
	}
	.sources .mono {
		font-size: var(--text-xs);
	}
	.prevnext {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 16px;
	}
	.pn {
		display: flex;
		flex-direction: column;
		gap: 4px;
		padding: 16px 18px;
		text-decoration: none;
		font-weight: 600;
		transition:
			box-shadow var(--dur) var(--ease),
			transform var(--dur) var(--ease),
			border-color var(--dur) var(--ease);
	}
	.pn .muted {
		font-weight: 400;
		font-size: var(--text-xs);
	}
	.pn:hover {
		transform: translateY(-2px);
		box-shadow: var(--shadow-md);
		border-color: var(--border-strong);
	}
	.next {
		text-align: right;
		grid-column: 2;
	}
	.toc-inner {
		position: sticky;
		top: 84px;
		padding-top: 12px;
	}
	.toc-title {
		margin: 0 0 10px;
		font-size: 11px;
		font-weight: 600;
		color: var(--ink-2);
	}
	.toc ul {
		margin: 0;
		padding: 0;
		list-style: none;
		border-left: 1px solid var(--border);
	}
	.toc li {
		margin: 0;
	}
	.toc a {
		display: block;
		padding: 5px 0 5px 14px;
		margin-left: -1px;
		border-left: 2px solid transparent;
		font-size: var(--text-sm);
		line-height: 1.4;
		color: var(--ink-2);
		text-decoration: none;
		transition:
			color var(--dur-fast) var(--ease),
			border-color var(--dur-fast) var(--ease);
	}
	.toc a:hover {
		color: var(--ink);
		border-left-color: var(--border-strong);
	}
	.toc a:focus-visible,
	.toc a:target {
		color: var(--accent);
		border-left-color: var(--accent);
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
