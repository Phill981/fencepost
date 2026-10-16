<script lang="ts">
	import { NAV, getPage } from '$lib/docs/content';
	import Inline from '$lib/docs/Inline.svelte';
	import { headOf, localizeNav } from '$lib/docs/de';
	import { i18n, t } from '$lib/i18n';

	const nav = $derived(localizeNav(NAV, i18n.locale));
</script>

<svelte:head>
	<title>{t('docs.title')}</title>
	<meta name="description" content={t('docs.description')} />
</svelte:head>

<header class="head">
	<h1>{t('docs.h1')}</h1>
	<p class="lead">
		{t('docs.lead1')} <a href="/docs/getting-started">{t('docs.gettingStarted')}</a>.
	</p>
</header>

{#each nav as group, gi (group.label)}
	<section class="group" aria-labelledby="g-{gi}">
		<h2 id="g-{gi}">{group.label}</h2>
		<div class="cards">
			{#each group.items as item (item.slug)}
				{@const p = getPage(item.slug)}
				<a class="card panel" href="/docs/{item.slug}">
					<span class="card-title">{item.title}</span>
					{#if p}<span class="card-lead"><Inline text={headOf(p, i18n.locale).lead} /></span>{/if}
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
