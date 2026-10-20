<script lang="ts">
	import SeoHead from '$lib/marketing/SeoHead.svelte';
	import { localHref } from '$lib/marketing/lang';
	import { NAV, getPage } from '$lib/docs/content';
	import Inline from '$lib/docs/Inline.svelte';
	import { headOf, localizeNav } from '$lib/docs/de';
	import { i18n, t } from '$lib/i18n';

	const nav = $derived(localizeNav(NAV, i18n.locale));
</script>

<SeoHead title={t('docs.title')} description={t('docs.description')} path="/docs" />

<header class="head">
	<h1>{t('docs.h1')}</h1>
	<p class="lead">
		{t('docs.lead1')} <a href={localHref('/docs/getting-started')}>{t('docs.gettingStarted')}</a>.
	</p>
</header>

{#each nav as group, gi (group.label)}
	<section class="group" aria-labelledby="g-{gi}">
		<h2 id="g-{gi}">{group.label}</h2>
		<div class="cards">
			{#each group.items as item (item.slug)}
				{@const p = getPage(item.slug)}
				<a class="card panel" href={localHref(`/docs/${item.slug}`)}>
					<span class="card-title">{item.title}</span>
					{#if p}<span class="card-lead"><Inline text={headOf(p, i18n.locale).lead} /></span>{/if}
				</a>
			{/each}
		</div>
	</section>
{/each}

<style>
	.head {
		padding: 8px 0 40px;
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
		max-width: 60ch;
		font-size: var(--text-lg);
		color: var(--ink-2);
		line-height: 1.55;
	}
	.group {
		margin-bottom: 40px;
	}
	h2 {
		margin: 0 0 14px;
		font-size: var(--text-md);
		font-weight: 600;
		color: var(--ink);
	}
	.cards {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
		gap: 16px;
	}
	.card {
		display: flex;
		flex-direction: column;
		gap: 8px;
		padding: 20px 22px;
		text-decoration: none;
		transition:
			box-shadow var(--dur) var(--ease),
			transform var(--dur) var(--ease),
			border-color var(--dur) var(--ease);
	}
	.card:hover {
		transform: translateY(-2px);
		box-shadow: var(--shadow-md);
		border-color: var(--border-strong);
	}
	.card-title {
		font-weight: 600;
		font-size: var(--text-md);
		letter-spacing: -0.01em;
	}
	.card-lead {
		font-size: var(--text-sm);
		color: var(--ink-2);
		line-height: 1.55;
	}
	.card-lead :global(code) {
		font-size: 0.92em;
	}
</style>
