<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import SeoHead from '$lib/marketing/SeoHead.svelte';
	import { GUIDES } from '$lib/resources/guides';
	import { i18n, t } from '$lib/i18n';
</script>

<SeoHead title={t('pos.res.title')} description={t('pos.res.description')} path="/resources" />

<main class="wrap" id="main" tabindex="-1">
	<header class="head">
		<p class="eyebrow">{t('pos.res.eyebrow')}</p>
		<h1>{t('pos.res.h1')}</h1>
		<p class="sub">{t('pos.res.sub')}</p>
	</header>
	<ul class="guides">
		{#each GUIDES as g (g.slug)}
			<li>
				<a class="panel guide" href={localHref(`/resources/${g.slug}`)}>
					<span class="tag">{t('pos.res.minutes', { count: g.minutes })}</span>
					<h2>{g.body[i18n.locale].title}</h2>
					<p>{g.body[i18n.locale].lead}</p>
					<span class="go">{t('pos.res.read')} &rarr;</span>
				</a>
			</li>
		{/each}
	</ul>
</main>

<style>
	.wrap {
		max-width: 1120px;
		margin: 0 auto;
		padding: 0 24px 112px;
	}
	.head {
		padding: 88px 0 40px;
	}
	h1 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.1;
		margin: 14px 0 14px;
	}
	.sub {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 62ch;
		margin: 0;
	}
	.guides {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 20px;
	}
	.guides li {
		display: flex;
	}
	.guide {
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: 12px;
		padding: 26px;
		width: 100%;
		color: inherit;
		text-decoration: none;
		transition:
			box-shadow var(--dur) var(--ease),
			transform var(--dur) var(--ease),
			border-color var(--dur) var(--ease);
	}
	.guide:hover {
		transform: translateY(-3px);
		box-shadow: var(--shadow-md);
		border-color: var(--border-strong);
	}
	h2 {
		font-size: var(--text-lg);
		font-weight: 600;
		letter-spacing: -0.015em;
		line-height: 1.3;
		margin: 0;
	}
	.guide p {
		margin: 0;
		flex: 1;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
	}
	.go {
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--accent);
	}
	@media (prefers-reduced-motion: reduce) {
		.guide,
		.guide:hover {
			transform: none;
			transition: none;
		}
	}
</style>
