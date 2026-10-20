<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import { sectionId } from '$lib/docs/content';
	import DocBlocks from '$lib/docs/DocBlocks.svelte';
	import SeoHead from '$lib/marketing/SeoHead.svelte';
	import { GUIDES, guideBySlug } from '$lib/resources/guides';
	import { i18n, t } from '$lib/i18n';
	import { fmtDate } from '$lib/utils/format';

	let { data } = $props();

	const guide = $derived(guideBySlug(data.slug)!);
	const body = $derived(guide.body[i18n.locale]);
	const next = $derived(GUIDES[(GUIDES.indexOf(guide) + 1) % GUIDES.length]);
</script>

<SeoHead
	title={t('pos.res.pageTitle', { title: body.title })}
	ogTitle={body.title}
	description={body.lead}
	path="/resources/{guide.slug}"
	type="article"
/>

<main class="wrap" id="main" tabindex="-1">
	<nav class="crumbs" aria-label={t('pos.res.back')}>
		<a href={localHref('/resources')}>&larr; {t('pos.res.back')}</a>
	</nav>
	<div class="page">
		<article>
			<header class="head">
				<p class="eyebrow">{t('pos.res.eyebrow')}</p>
				<h1>{body.title}</h1>
				<p class="lead">{body.lead}</p>
				<p class="meta muted">
					{t('pos.res.minutes', { count: guide.minutes })} · {t('pos.res.updated', {
						date: fmtDate(guide.updated)
					})}
				</p>
			</header>
			<div class="body">
				{#each body.sections as section (sectionId(section))}
					<section id={sectionId(section)}>
						<h2>{section.heading}</h2>
						<DocBlocks blocks={section.blocks} />
					</section>
				{/each}
			</div>
			<footer class="foot">
				<p class="muted sources">
					{t('pos.res.sources')}
					<span class="mono">{guide.sources.join(', ')}</span>
				</p>
				{#if next.slug !== guide.slug}
					<a class="panel next" href={localHref(`/resources/${next.slug}`)}>
						<span class="muted">{t('pos.res.next')} &rarr;</span>
						<span>{next.body[i18n.locale].title}</span>
					</a>
				{/if}
			</footer>
		</article>
		<aside class="toc" aria-label={t('pos.res.onThisPage')}>
			<p class="toc-title">{t('pos.res.onThisPage')}</p>
			<ul>
				{#each body.sections as section (sectionId(section))}
					<li><a href="#{sectionId(section)}">{section.heading}</a></li>
				{/each}
			</ul>
		</aside>
	</div>
</main>

<style>
	.wrap {
		max-width: 1120px;
		margin: 0 auto;
		padding: 0 24px 112px;
	}
	.crumbs {
		padding-top: 40px;
		font-size: var(--text-sm);
	}
	.page {
		display: grid;
		grid-template-columns: minmax(0, 1fr) 220px;
		gap: 56px;
	}
	article {
		min-width: 0;
		max-width: 740px;
	}
	.head {
		padding: 24px 0 24px;
		border-bottom: 1px solid var(--border);
	}
	h1 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.12;
		margin: 14px 0 14px;
	}
	.lead {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		margin: 0 0 12px;
	}
	.meta {
		margin: 0;
		font-size: var(--text-sm);
	}
	.body section {
		scroll-margin-top: 80px;
		padding-top: 12px;
	}
	.body h2 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.015em;
		margin: 28px 0 10px;
	}
	.body :global(p),
	.body :global(li) {
		font-size: var(--text-md);
		line-height: 1.7;
	}
	.body :global(ul),
	.body :global(ol) {
		padding-left: 20px;
	}
	.foot {
		margin-top: 48px;
		padding-top: 20px;
		border-top: 1px solid var(--border);
	}
	.sources {
		font-size: var(--text-xs);
		margin: 0 0 20px;
	}
	.next {
		display: flex;
		flex-direction: column;
		gap: 4px;
		padding: 16px 20px;
		color: var(--ink);
		text-decoration: none;
		font-weight: 500;
		max-width: 420px;
		margin-left: auto;
		text-align: right;
	}
	.next:hover {
		border-color: var(--border-strong);
		box-shadow: var(--shadow-md);
	}
	.next .muted {
		font-size: var(--text-xs);
		font-weight: 400;
	}
	.toc {
		position: sticky;
		top: 88px;
		align-self: start;
		padding-top: 40px;
	}
	.toc-title {
		font-size: var(--text-xs);
		font-weight: 600;
		color: var(--ink-2);
		margin: 0 0 10px;
	}
	.toc ul {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 8px;
		font-size: var(--text-sm);
	}
	.toc a {
		color: var(--ink-2);
		text-decoration: none;
	}
	.toc a:hover {
		color: var(--ink);
	}
</style>
