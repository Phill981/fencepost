<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import CodeBlock from './CodeBlock.svelte';
	import ConnectivityDiagram from './diagrams/ConnectivityDiagram.svelte';
	import Inline from './Inline.svelte';
	import type { Block } from './types';

	let { blocks }: { blocks: Block[] } = $props();
</script>

{#each blocks as block, i (i)}
	{#if block.type === 'p'}
		<p><Inline text={block.text} /></p>
	{:else if block.type === 'list'}
		{#if block.ordered}
			<ol>
				{#each block.items as item, j (j)}<li><Inline text={item} /></li>{/each}
			</ol>
		{:else}
			<ul>
				{#each block.items as item, j (j)}<li><Inline text={item} /></li>{/each}
			</ul>
		{/if}
	{:else if block.type === 'code'}
		<CodeBlock code={block.code} lang={block.lang} title={block.title} />
	{:else if block.type === 'table'}
		<div class="table-wrap panel" use:scrollRegion>
			<table class="data doc-table">
				<thead>
					<tr>
						{#each block.head as h (h)}<th>{h}</th>{/each}
					</tr>
				</thead>
				<tbody>
					{#each block.rows as row, r (r)}
						<tr>
							{#each row as cell, c (c)}<td><Inline text={cell} /></td>{/each}
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{:else if block.type === 'note'}
		<aside class="note" class:warn={block.tone === 'warn'}><Inline text={block.text} /></aside>
	{:else if block.type === 'diagram'}
		<figure class="diagram panel">
			{#if block.id === 'connectivity'}
				<ConnectivityDiagram alt={block.alt} />
			{/if}
			{#if block.caption}
				<figcaption><Inline text={block.caption} /></figcaption>
			{/if}
		</figure>
	{/if}
{/each}

<style>
	p,
	ul,
	ol {
		margin: 0 0 12px;
		line-height: 1.6;
		max-width: 72ch;
	}
	ul,
	ol {
		padding-left: 20px;
	}
	ul {
		list-style: disc;
	}
	ol {
		list-style: decimal;
	}
	li {
		margin: 0 0 6px;
	}
	li::marker {
		color: var(--ink-2);
	}
	p :global(code),
	li :global(code),
	td :global(code),
	.note :global(code) {
		font-size: 0.92em;
		padding: 0 3px;
		background: var(--bg-panel);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		white-space: nowrap;
	}
	.table-wrap {
		margin: 12px 0 16px;
		overflow-x: auto;
		background: var(--bg-inset);
	}
	.doc-table td {
		white-space: normal;
		height: auto;
		padding-top: 7px;
		padding-bottom: 7px;
		vertical-align: top;
		line-height: 1.5;
	}
	.doc-table td:first-child {
		white-space: nowrap;
	}
	.note {
		margin: 12px 0 16px;
		padding: 10px 14px;
		max-width: 72ch;
		font-size: var(--text-sm);
		line-height: 1.55;
		border-left: 3px solid var(--accent);
		background: var(--bg-panel);
		border-radius: var(--radius);
	}
	.note.warn {
		border-left-color: var(--warn);
	}
	.diagram {
		margin: 12px 0 16px;
		padding: 12px 12px 8px;
		background: var(--bg-inset);
	}
	.diagram :global(svg) {
		display: block;
		width: 100%;
		height: auto;
	}
	figcaption {
		margin-top: 8px;
		font-size: var(--text-sm);
		line-height: 1.5;
		color: var(--ink-2);
	}
</style>
