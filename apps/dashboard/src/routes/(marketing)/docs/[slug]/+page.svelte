<script lang="ts">
	import { sectionId } from '$lib/docs/content';
	import DocBlocks from '$lib/docs/DocBlocks.svelte';
	import Inline from '$lib/docs/Inline.svelte';
	import { parseInline } from '$lib/docs/inline';

	let { data } = $props();
	const doc = $derived(data.doc);
	const plainLead = $derived(
		parseInline(doc.lead)
			.map((s) => s.text)
			.join('')
	);
</script>

<svelte:head>
	<title>{doc.title} — Fencepost docs</title>
	<meta name="description" content={plainLead} />
</svelte:head>

<div class="page">
	<article>
		<header class="head">
			<p class="eyebrow mono">{doc.group}</p>
			<h1>{doc.title}</h1>
			<p class="lead"><Inline text={doc.lead} /></p>
		</header>

		{#each doc.sections as section (sectionId(section))}
			<section id={sectionId(section)}>
				<h2>
					<a class="anchor" href="#{sectionId(section)}" aria-label="Link to this section">#</a>
					{section.heading}
				</h2>
				<DocBlocks blocks={section.blocks} />
			</section>
		{/each}

		<footer class="foot">
			<p class="muted sources">
				Written from <span class="mono"
					>{#each doc.sources as src, i (src)}{i > 0 ? ', ' : ''}{src}{/each}</span
				>
				in the Fencepost repository.
			</p>
			<nav class="prevnext" aria-label="Previous and next page">
				{#if data.prev}
					<a class="panel pn prev" href="/docs/{data.prev.slug}">
						<span class="muted">&larr; Previous</span>
						<span>{data.prev.title}</span>
					</a>
				{:else}
					<span></span>
				{/if}
				{#if data.next}
					<a class="panel pn next" href="/docs/{data.next.slug}">
						<span class="muted">Next &rarr;</span>
						<span>{data.next.title}</span>
					</a>
				{/if}
			</nav>
		</footer>
	</article>

	<aside class="toc" aria-label="On this page">
		<div class="toc-inner">
			<p class="toc-title">On this page</p>
			<ul>
				{#each doc.sections as section (sectionId(section))}
					<li><a href="#{sectionId(section)}">{section.heading}</a></li>
				{/each}
			</ul>
		</div>
	</aside>
</div>

<style>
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
		border-bottom: 1px solid var(--rule);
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
		border-top: 1px solid var(--rule);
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
		border-left: 1px solid var(--rule);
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
