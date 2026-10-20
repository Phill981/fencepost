<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import { SHOW_AGENCIES } from './site';
	import { t } from '$lib/i18n';

	const REACTIONS = ['cache', 'delay', 'toll'] as const;
	const VS = [1, 2, 3, 4] as const;
	const POINTS = [1, 2, 3] as const;
</script>

<section id="category" class="section wrap" aria-labelledby="category-h">
	<p class="eyebrow">{t('pos.categoryEyebrow')}</p>
	<h2 id="category-h">{t('pos.categoryTitle')}</h2>
	<p class="lead">{t('pos.categoryLead')}</p>
	<div class="category">
		<ul class="reactions">
			{#each REACTIONS as id (id)}
				<li class="panel">
					<h3>{t(`pos.react.${id}.title`)}</h3>
					<p>{t(`pos.react.${id}.body`)}</p>
				</li>
			{/each}
		</ul>
		<div class="vs panel-inset">
			<h3>{t('pos.vsTitle')}</h3>
			<ul>
				{#each VS as n (n)}<li>{t(`pos.vs${n}`)}</li>{/each}
			</ul>
		</div>
	</div>
</section>

<!-- The two-audience section returns together with the agency channel. -->
{#if SHOW_AGENCIES}
	<section id="audiences" class="section wrap" aria-labelledby="aud-h">
		<h2 id="aud-h">{t('pos.audTitle')}</h2>
		<p class="lead">{t('pos.audLead')}</p>
		<div class="aud">
			<article class="panel pitch">
				<p class="eyebrow">{t('pos.dev.eyebrow')}</p>
				<h3>{t('pos.dev.title')}</h3>
				<p class="body">{t('pos.dev.body')}</p>
				<ul class="points">
					{#each POINTS as n (n)}<li>{t(`pos.dev.p${n}`)}</li>{/each}
				</ul>
				<a class="btn btn-primary" href={localHref('/docs/getting-started')}
					>{t('pos.dev.cta')} &rarr;</a
				>
			</article>
			<article class="panel pitch">
				<p class="eyebrow">{t('pos.ag.eyebrow')}</p>
				<h3>{t('pos.ag.title')}</h3>
				<p class="body">{t('pos.ag.body')}</p>
				<ul class="points">
					{#each POINTS as n (n)}<li>{t(`pos.ag.p${n}`)}</li>{/each}
				</ul>
				<a class="btn" href={localHref('/agencies')}>{t('pos.ag.cta')} &rarr;</a>
			</article>
		</div>
	</section>
{/if}

<style>
	.wrap {
		max-width: 1120px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
	}
	.section {
		padding-top: 96px;
		padding-bottom: 32px;
		scroll-margin-top: 72px;
	}
	h2 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.1;
		margin: 12px 0 14px;
		max-width: 24ch;
	}
	.lead {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 62ch;
		margin: 0 0 40px;
	}
	h3 {
		font-size: var(--text-lg);
		font-weight: 600;
		letter-spacing: -0.015em;
		margin: 0 0 8px;
	}
	.category {
		display: grid;
		grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
		gap: 20px;
		align-items: stretch;
	}
	.reactions {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 16px;
	}
	.reactions li {
		padding: 22px;
	}
	.reactions p,
	.vs li {
		margin: 0;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
	}
	.vs {
		padding: 22px 24px;
	}
	.vs h3 {
		font-size: var(--text-md);
	}
	.vs ul {
		margin: 0;
		padding-left: 18px;
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	.aud {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 20px;
	}
	.pitch {
		padding: 28px;
		display: flex;
		flex-direction: column;
		align-items: flex-start;
	}
	.pitch h3 {
		font-size: var(--text-xl);
		margin-top: 12px;
	}
	.pitch .body {
		margin: 0 0 16px;
		font-size: var(--text-md);
		line-height: 1.6;
		color: var(--ink-2);
	}
	.points {
		list-style: none;
		margin: 0 0 22px;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 8px;
		flex: 1;
	}
	.points li {
		position: relative;
		padding-left: 22px;
		font-size: var(--text-sm);
		line-height: 1.5;
	}
	.points li::before {
		content: '✓';
		position: absolute;
		left: 0;
		top: 1px;
		width: 15px;
		height: 15px;
		display: inline-grid;
		place-items: center;
		font-size: 10px;
		font-weight: 700;
		color: var(--accent-text);
		background: var(--accent-tint);
		border-radius: 50%;
	}
</style>
