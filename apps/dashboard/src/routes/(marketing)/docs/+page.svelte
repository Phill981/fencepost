<script lang="ts">
	import { NAV, getPage } from '$lib/docs/content';
	import Inline from '$lib/docs/Inline.svelte';
</script>

<svelte:head>
	<title>Docs — Fencepost</title>
	<meta
		name="description"
		content="Fencepost documentation: install the Next.js, ASGI or Cloudflare Worker integration, how detection and policies work, the management API, MCP server and log analyzer."
	/>
</svelte:head>

<header class="head">
	<h1>Documentation</h1>
	<p class="lead">
		Install a fail-open middleware in an afternoon, watch your traffic in monitor mode, then enforce
		per route. Start with <a href="/docs/getting-started">Getting started</a>.
	</p>
</header>

{#each NAV as group (group.label)}
	<section class="group" aria-labelledby="g-{group.label}">
		<h2 id="g-{group.label}">{group.label}</h2>
		<div class="cards">
			{#each group.items as item (item.slug)}
				{@const p = getPage(item.slug)}
				<a class="card panel" href="/docs/{item.slug}">
					<span class="card-title">{item.title}</span>
					{#if p}<span class="card-lead"><Inline text={p.lead} /></span>{/if}
				</a>
			{/each}
		</div>
	</section>
{/each}

<style>
	.head {
		padding: 16px 0 24px;
	}
	h1 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.01em;
		margin: 0 0 10px;
	}
	.lead {
		margin: 0;
		max-width: 64ch;
		color: var(--ink-2);
		line-height: 1.55;
	}
	.group {
		margin-bottom: 28px;
	}
	h2 {
		margin: 0 0 10px;
		font-size: var(--text-xs);
		font-weight: 500;
		text-transform: uppercase;
		letter-spacing: 0.06em;
		color: var(--ink-2);
	}
	.cards {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
		gap: 12px;
	}
	.card {
		display: flex;
		flex-direction: column;
		gap: 6px;
		padding: 16px;
		text-decoration: none;
		transition: border-color 0.15s ease;
	}
	.card:hover {
		border-color: var(--ink-2);
	}
	.card-title {
		font-weight: 600;
		font-size: var(--text-md);
	}
	.card-lead {
		font-size: var(--text-sm);
		color: var(--ink-2);
		line-height: 1.5;
	}
	.card-lead :global(code) {
		font-size: 0.92em;
	}
</style>
