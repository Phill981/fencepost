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
		margin: 0 0 14px;
		line-height: 1.65;
		max-width: 70ch;
	}
	ul,
	ol {
		padding-left: 22px;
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
		font-size: 0.88em;
		padding: 1px 5px;
		background: var(--bg-panel);
		border-radius: 5px;
		white-space: nowrap;
	}
	.table-wrap {
		margin: 16px 0 20px;
		overflow-x: auto;
		border-radius: var(--radius);
	}
	.doc-table td {
		white-space: normal;
		height: auto;
		padding-top: 9px;
		padding-bottom: 9px;
		vertical-align: top;
		line-height: 1.5;
	}
	.doc-table td:first-child {
		white-space: nowrap;
	}
	.note {
		margin: 16px 0 20px;
		padding: 12px 16px;
		max-width: 70ch;
		font-size: var(--text-sm);
		line-height: 1.6;
		border-left: 3px solid var(--accent);
		background: var(--accent-tint);
		border-radius: 0 var(--radius) var(--radius) 0;
	}
	.note.warn {
		border-left-color: var(--warn-text);
		background: var(--warn-tint);
	}
	.diagram {
		margin: 16px 0 20px;
		padding: 16px 16px 12px;
	}
	.diagram :global(svg) {
		display: block;
		width: 100%;
		height: auto;
	}
	figcaption {
		margin-top: 10px;
		font-size: var(--text-sm);
		line-height: 1.5;
		color: var(--ink-2);
	}
</style>
