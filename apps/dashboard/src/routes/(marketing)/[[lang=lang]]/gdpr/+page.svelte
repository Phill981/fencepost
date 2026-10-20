<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import SeoHead from '$lib/marketing/SeoHead.svelte';
	import { t } from '$lib/i18n';

	const FACTS = ['region', 'metadata', 'ip', 'retention', 'cookies', 'dpa'] as const;
	const QUESTIONS = ['where', 'what', 'long', 'subs', 'breach', 'delete'] as const;
	const GAPS = [1, 2, 3, 4, 5] as const;
</script>

<SeoHead title={t('gdpr.title')} description={t('gdpr.description')} path="/gdpr" />

<main id="main" tabindex="-1">
	<section class="hero glow-bg">
		<div class="wrap">
			<p class="eyebrow">{t('gdpr.eyebrow')}</p>
			<h1>{t('gdpr.h1')}</h1>
			<p class="sub">{t('gdpr.sub')}</p>
			<div class="ctas">
				<a class="btn btn-primary btn-lg" href={localHref('/docs/privacy')}>{t('gdpr.ctaDocs')}</a>
				<a class="btn btn-lg" href={localHref('/docs/trust')}>{t('gdpr.ctaTrust')}</a>
			</div>
		</div>
	</section>

	<section class="wrap section" aria-labelledby="facts-h">
		<h2 id="facts-h">{t('gdpr.factsTitle')}</h2>
		<div class="facts">
			{#each FACTS as id (id)}
				<article class="panel fact">
					<h3>{t(`gdpr.fact.${id}.title`)}</h3>
					<p>{t(`gdpr.fact.${id}.body`)}</p>
				</article>
			{/each}
		</div>
	</section>

	<section class="band" aria-labelledby="dpo-h">
		<div class="wrap">
			<h2 id="dpo-h">{t('gdpr.dpoTitle')}</h2>
			<p class="lead">{t('gdpr.dpoLead')}</p>
			<dl class="qa">
				{#each QUESTIONS as id (id)}
					<div class="qa-row">
						<dt>{t(`gdpr.q.${id}`)}</dt>
						<dd>{t(`gdpr.a.${id}`)}</dd>
					</div>
				{/each}
			</dl>
		</div>
	</section>

	<section class="wrap section split" aria-labelledby="gaps-h">
		<div class="panel-inset gaps">
			<h2 id="gaps-h">{t('gdpr.gapsTitle')}</h2>
			<p>{t('gdpr.gapsLead')}</p>
			<ul>
				{#each GAPS as n (n)}<li>{t(`gdpr.gap${n}`)}</li>{/each}
			</ul>
			<p class="muted small">{t('gdpr.notLegal')}</p>
		</div>
		<nav class="sources" aria-labelledby="src-h">
			<h2 id="src-h">{t('gdpr.linksTitle')}</h2>
			<ul>
				<li><a href={localHref('/docs/privacy')}>{t('gdpr.linkPrivacy')} &rarr;</a></li>
				<li><a href={localHref('/docs/trust')}>{t('gdpr.linkTrust')} &rarr;</a></li>
				<li><a href={localHref('/docs/trust#dpa')}>{t('gdpr.linkDpa')} &rarr;</a></li>
				<li><a href={localHref('/legal/privacy')}>{t('gdpr.linkPolicy')} &rarr;</a></li>
				<li><a href={localHref('/legal/imprint')}>{t('gdpr.linkImprint')} &rarr;</a></li>
			</ul>
		</nav>
	</section>
</main>

<style>
	.wrap {
		max-width: 1120px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
	}
	.hero {
		padding: 96px 0 72px;
	}
	h1 {
		font-size: var(--text-display);
		font-weight: 600;
		letter-spacing: -0.03em;
		line-height: 1.04;
		margin: 18px 0 20px;
		max-width: 18ch;
	}
	.sub {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 60ch;
		margin: 0 0 30px;
	}
	.ctas {
		display: flex;
		gap: 12px;
		flex-wrap: wrap;
	}
	.section {
		padding-top: 96px;
		padding-bottom: 96px;
	}
	h2 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.1;
		margin: 0 0 32px;
		max-width: 26ch;
	}
	h3 {
		font-size: var(--text-md);
		font-weight: 600;
		margin: 0 0 8px;
	}
	.facts {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 20px;
	}
	.fact {
		padding: 24px;
	}
	.fact p {
		margin: 0;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
	}
	.band {
		border-top: 1px solid var(--border);
		border-bottom: 1px solid var(--border);
		background: var(--surface-2);
		padding: 88px 0;
	}
	.band h2 {
		margin-bottom: 14px;
	}
	.lead {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 62ch;
		margin: 0 0 36px;
	}
	.qa {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 0 40px;
		margin: 0;
	}
	.qa-row {
		padding: 18px 0;
		border-top: 1px solid var(--border-strong);
	}
	.qa dt {
		font-weight: 600;
		margin-bottom: 6px;
	}
	.qa dd {
		margin: 0;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
	}
	.split {
		display: grid;
		grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
		gap: 40px;
		align-items: start;
	}
	.split h2 {
		font-size: var(--text-xl);
		letter-spacing: -0.015em;
		margin-bottom: 12px;
	}
	.gaps {
		padding: 26px 28px;
		border-left: 3px solid var(--warn);
	}
	.gaps p,
	.gaps ul {
		font-size: var(--text-sm);
		line-height: 1.65;
		color: var(--ink-2);
		margin: 0 0 12px;
	}
	.gaps ul {
		padding-left: 18px;
	}
	.small {
		font-size: var(--text-xs);
	}
	.sources ul {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 12px;
		font-size: var(--text-md);
		font-weight: 500;
	}
</style>
