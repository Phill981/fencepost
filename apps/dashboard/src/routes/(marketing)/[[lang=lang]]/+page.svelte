<script lang="ts">
	import SeoHead from '$lib/marketing/SeoHead.svelte';
	import { localHref } from '$lib/marketing/lang';
	import { appHref, hostHref } from '$lib/hosts';
	import { SHOW_AGENCIES } from '$lib/marketing/site';
	import BotMarquee from '$lib/marketing/BotMarquee.svelte';
	import CountUp from '$lib/marketing/CountUp.svelte';
	import DecisionStream from '$lib/marketing/DecisionStream.svelte';
	import DetectionStack from '$lib/marketing/DetectionStack.svelte';
	import Ecosystem from '$lib/marketing/Ecosystem.svelte';
	import FreeTools from '$lib/marketing/FreeTools.svelte';
	import Positioning from '$lib/marketing/Positioning.svelte';
	import IntegrationTabs from '$lib/marketing/IntegrationTabs.svelte';
	import PolicyFlip from '$lib/marketing/PolicyFlip.svelte';
	import ProductTour from '$lib/marketing/ProductTour.svelte';
	import Reveal from '$lib/marketing/Reveal.svelte';
	import VerdictFeed from '$lib/marketing/VerdictFeed.svelte';
	import VerdictStrip from '$lib/marketing/VerdictStrip.svelte';
	import { FAMILIES, RAW_TOOLS, SEARCH_ENGINES } from '$lib/marketing/bots-data';
	import { faq, tiers } from '$lib/marketing/pricing';
	import { liveCompany, loadLiveCompany } from '$lib/legal/companyLive.svelte';
	import { t, type MessageKey } from '$lib/i18n';
	import { highlight } from '$lib/utils/highlight';
	import { motion, setMotionPaused } from '$lib/marketing/motion.svelte';

	// The one-line install, as the docs show it.
	const SNIPPET = `import { fencepost } from "@fencepost/node/next";

export default fencepost({
  key: process.env.FENCEPOST_KEY,
  mode: "monitor", // flip routes to enforce in the dashboard
});`;

	// Every number here is true of the product, never a usage or customer stat.
	const STATS: { value: number; suffix: string; prefix?: string; label: MessageKey }[] = [
		{ value: FAMILIES.length, suffix: '', label: 'home.stat.families' },
		{ value: 5, suffix: '', label: 'home.stat.layers' },
		{ value: 15, suffix: ' ms', prefix: 'p99 < ', label: 'home.stat.p99' },
		{ value: 25, suffix: ' ms', label: 'home.stat.timeout' },
		{ value: 6, suffix: '', label: 'home.stat.sdks' },
		{ value: 30, suffix: ' d', label: 'home.stat.retention' }
	];

	const PROBLEMS = ['take', 'inflate', 'cost'] as const;

	const BEYOND = ['analytics', 'visibility', 'llms', 'ppc', 'report', 'agency'] as const;
	const BEYOND_HREF: Record<(typeof BEYOND)[number], string> = {
		analytics: '/analytics-check',
		visibility: '/visibility',
		llms: '/docs/policies#robots-txt',
		ppc: '/monetize',
		report: '/docs/privacy#public-report',
		agency: '/portfolio'
	};

	const TRUST = [
		'region',
		'stored',
		'retention',
		'docs',
		'signin',
		'hardening',
		'failopen',
		'company'
	] as const;

	const WHO = (['publishers', 'docs', 'shop', 'agencies'] as const).filter(
		(id) => SHOW_AGENCIES || id !== 'agencies'
	);

	const CMP_ROWS = [
		'see',
		'enforce',
		'dns',
		'route',
		'monitor',
		'search',
		'failopen',
		'region',
		'ppc',
		'depth',
		'price'
	] as const;
	const CMP_COLS = ['robots', 'cdn', 'toll', 'fp'] as const;

	// Shared FAQ items (pricing.ts) plus the questions that belong on the home page.
	const HOME_FAQ = $derived([
		{ id: 'google', q: t('home.faq.googleQ'), a: t('home.faq.googleA') },
		...faq().filter((f) => f.id === 'down'),
		{ id: 'stored', q: t('home.faq.storedQ'), a: t('home.faq.storedA') },
		{ id: 'try', q: t('home.faq.tryQ'), a: t('home.faq.tryA') },
		{ id: 'ppc', q: t('home.faq.ppcQ'), a: t('home.faq.ppcA') },
		...faq().filter((f) => f.id === 'proxy' || f.id === 'latency'),
		{ id: 'honest', q: t('home.honestQ'), a: t('home.honestA') }
	]);

	// The trust section names the operator as the admin panel's company profile has it.
	loadLiveCompany();
	const companyLine = $derived(
		`${liveCompany.value.name} ${liveCompany.value.legalForm}`.replace(/\s+/g, ' ').trim()
	);
</script>

<SeoHead title={t('home.title')} description={t('home.description')} path="/" />

<main id="main" tabindex="-1" class="landing">
	<!-- ============================== Hero ============================== -->
	<section class="hero-band glow-bg">
		<div class="hero wrap">
			<div class="hero-copy">
				<p class="eyebrow">{t('home.eyebrow')}</p>
				<h1>{t('home.h1a')} <span class="nowrap">{t('home.h1b')}</span></h1>
				<p class="sub">{t('home.sub')}</p>
				<ul class="problems">
					{#each PROBLEMS as p (p)}
						<li>
							<strong>{t(`home.problem.${p}.title`)}</strong>
							<span>{t(`home.problem.${p}.body`)}</span>
						</li>
					{/each}
				</ul>
				<div class="ctas">
					<a class="btn btn-primary btn-lg" href={appHref('/signup')}>{t('site.signUp')} &rarr;</a>
					<a class="btn btn-lg" href={appHref('/login')}>{t('site.signIn')}</a>
					<a class="btn btn-ghost btn-lg" href="#detection">{t('home.seeDetection')}</a>
				</div>
				<p class="radar-line">
					<a href={localHref('/radar')}>{t('pos.tool.radar.title')}</a> — {t('pos.tool.radar.body')}
				</p>
			</div>
			<div class="hero-visual">
				<div class="hero-window">
					<DecisionStream />
				</div>
				<button
					type="button"
					class="btn btn-ghost btn-sm motion-btn"
					aria-pressed={motion.paused}
					onclick={() => setMotionPaused(!motion.paused)}
					>{motion.paused ? t('mkt.play') : t('mkt.pause')}</button
				>
			</div>
		</div>
	</section>

	<!-- ============================ True numbers ============================ -->
	<section class="stats wrap" aria-label={t('home.facts')}>
		{#each STATS as stat (stat.label)}
			<Reveal>
				<div class="stat">
					<span class="stat-n"
						><CountUp value={stat.value} prefix={stat.prefix ?? ''} suffix={stat.suffix} /></span
					>
					<span class="stat-label muted">{t(stat.label)}</span>
				</div>
			</Reveal>
		{/each}
	</section>

	<!-- ===================== Category + two audiences ===================== -->
	<Positioning />

	<VerdictStrip />

	<!-- ========================== How it works ========================== -->
	<section id="how" class="section wrap">
		<h2>{t('home.how')}</h2>
		<p class="lead">{t('home.howLead')}</p>

		<Reveal>
			<div class="step">
				<div class="step-copy">
					<span class="step-n">1</span>
					<h3>{t('home.step1')}</h3>
					<p>{t('home.step1Body')}</p>
				</div>
				<div class="step-visual">
					<div class="code panel">
						<!-- eslint-disable-next-line svelte/no-at-html-tags -- static snippet, highlighter escapes all input -->
						<pre tabindex="0">{@html highlight(SNIPPET, 'ts')}</pre>
					</div>
				</div>
			</div>
		</Reveal>

		<Reveal>
			<div class="step flip-order">
				<div class="step-copy">
					<span class="step-n">2</span>
					<h3>{t('home.step2')}</h3>
					<p>{t('home.step2Body', { n: FAMILIES.length - 3 })}</p>
				</div>
				<div class="step-visual">
					<VerdictFeed />
				</div>
			</div>
		</Reveal>

		<Reveal>
			<div class="step">
				<div class="step-copy">
					<span class="step-n">3</span>
					<h3>{t('home.step3')}</h3>
					<p>{t('home.step3Body')}</p>
				</div>
				<div class="step-visual">
					<PolicyFlip />
				</div>
			</div>
		</Reveal>
	</section>

	<VerdictStrip />

	<!-- ========================= Detection stack ========================= -->
	<section id="detection" class="section wrap-wide">
		<h2>{t('home.detect.title')}</h2>
		<p class="lead">{t('home.detect.lead')}</p>
		<Reveal>
			<div class="principles">
				<div class="principle panel">
					<h3>{t('home.detect.p1.title')}</h3>
					<p>{t('home.detect.p1.body')}</p>
				</div>
				<div class="principle panel">
					<h3>{t('home.detect.p2.title')}</h3>
					<p>{t('home.detect.p2.body')}</p>
				</div>
				<div class="principle panel">
					<h3>{t('home.detect.p3.title')}</h3>
					<p>{t('home.detect.p3.body')}</p>
				</div>
			</div>
		</Reveal>
		<Reveal>
			<h3 class="sub-h">{t('home.demo.title')}</h3>
			<p class="lead small">{t('home.demo.lead')}</p>
			<DetectionStack />
		</Reveal>
	</section>

	<!-- ========================== Who shows up ========================== -->
	<section class="band bots-band">
		<Reveal>
			<div class="wrap">
				<h2>{t('home.whoShowsUp')}</h2>
			</div>
			<BotMarquee />
			<div class="wrap">
				<div class="bots-footer">
					<div class="legend" role="group" aria-label={t('home.legend')}>
						<span class="legend-item"
							><span class="ldot" style:background="var(--cat-2)"></span>{t(
								'home.legendTraining'
							)}</span
						>
						<span class="legend-item"
							><span class="ldot" style:background="var(--cat-3)"></span>{t(
								'home.legendSearch'
							)}</span
						>
						<span class="legend-item"
							><span class="ldot" style:background="var(--cat-1)"></span>{t(
								'home.legendAgent'
							)}</span
						>
					</div>
					<div class="bots-cta">
						<p class="stat-line">
							{t('home.botStats', {
								families: FAMILIES.length,
								search: SEARCH_ENGINES.length,
								raw: RAW_TOOLS.length
							})}
						</p>
						<a class="btn" href={localHref('/crawlers')}>{t('home.browse')} &rarr;</a>
					</div>
				</div>
				<p class="muted bots-caption">
					{t('home.tableNote')}
				</p>
			</div>
		</Reveal>
	</section>

	<!-- =========================== Product tour =========================== -->
	<section id="tour" class="section wrap-wide">
		<h2>{t('home.tour.title')}</h2>
		<p class="lead">{t('home.tour.lead')}</p>
		<Reveal>
			<ProductTour />
		</Reveal>
	</section>

	<VerdictStrip />

	<!-- ========================== Integrations ========================== -->
	<section id="integrations" class="section wrap-wide">
		<h2>{t('home.int.title')}</h2>
		<p class="lead">{t('home.int.lead')}</p>
		<Reveal>
			<IntegrationTabs />
		</Reveal>
		<Reveal>
			<div class="int-facts">
				<div class="int-fact">
					<h3>{t('home.int.f1.title')}</h3>
					<p>{t('home.int.f1.body')}</p>
				</div>
				<div class="int-fact">
					<h3>{t('home.int.f2.title')}</h3>
					<p>{t('home.int.f2.body')}</p>
				</div>
				<div class="int-fact">
					<h3>{t('home.int.f3.title')}</h3>
					<p>{t('home.int.f3.body')}</p>
				</div>
			</div>
		</Reveal>
	</section>

	<!-- ============================ Ecosystem ============================ -->
	<section id="ecosystem" class="section wrap-wide">
		<h2>{t('pos.eco.title')}</h2>
		<p class="lead">{t('pos.eco.lead')}</p>
		<Ecosystem />
	</section>

	<!-- ============================ Free tools ============================ -->
	<section id="tools" class="section wrap">
		<h2>{t('pos.toolsTitle')}</h2>
		<FreeTools />
	</section>

	<!-- ========================= Beyond blocking ========================= -->
	<section id="beyond" class="section wrap">
		<h2>{t('home.beyond.title')}</h2>
		<p class="lead">{t('home.beyond.lead')}</p>
		<div class="bento">
			{#each BEYOND as id, i (id)}
				<Reveal delay={(i % 3) * 70}>
					<article class="panel card bento-{i}">
						<h3>
							{t(`home.beyond.${id}.title`)}
							{#if id === 'ppc'}<span class="badge badge-warn beta">{t('home.beta')}</span>{/if}
						</h3>
						<p class="body">{t(`home.beyond.${id}.body`)}</p>
						<a class="card-link" href={hostHref(localHref(BEYOND_HREF[id]))}
							>{t(`home.beyond.${id}.link`)} &rarr;</a
						>
					</article>
				</Reveal>
			{/each}
		</div>
	</section>

	<!-- ======================== Trust & compliance ======================== -->
	<section id="trust" class="band trust-band">
		<div class="wrap">
			<h2>{t('home.trust.title')}</h2>
			<p class="lead">{t('home.trust.lead')}</p>
			<div class="trust-grid">
				{#each TRUST as id, i (id)}
					<Reveal delay={(i % 4) * 60}>
						<div class="trust-item">
							<h3>{t(`home.trust.${id}.title`)}</h3>
							<p>
								{#if id === 'company'}
									{t('home.trust.company.body', { company: companyLine })}
								{:else}
									{t(`home.trust.${id}.body`)}
								{/if}
							</p>
						</div>
					</Reveal>
				{/each}
			</div>
			<nav class="trust-links" aria-label={t('home.trust.linksLabel')}>
				<a href={localHref('/docs/trust')}>{t('home.trust.linkTrust')}</a>
				<a href={localHref('/docs/privacy')}>{t('home.trust.linkPrivacy')}</a>
				<a href={localHref('/legal/privacy')}>{t('home.trust.linkPolicy')}</a>
				<a href={localHref('/legal/terms')}>{t('site.terms')}</a>
				<a href={localHref('/legal/imprint')}>{t('site.imprint')}</a>
			</nav>
		</div>
	</section>

	<!-- =========================== Who it is for =========================== -->
	<section id="who" class="section wrap">
		<h2>{t('home.who.title')}</h2>
		<p class="lead">{t('home.who.lead')}</p>
		<div class="cards2">
			{#each WHO as id, i (id)}
				<Reveal delay={(i % 2) * 70}>
					<article class="panel card who">
						<h3>{t(`home.who.${id}.title`)}</h3>
						<p class="body">{t(`home.who.${id}.body`)}</p>
						<p class="metric">
							<span class="muted">{t('home.who.metricLabel')}</span>
							<span class="metric-v">{t(`home.who.${id}.metric`)}</span>
						</p>
					</article>
				</Reveal>
			{/each}
		</div>
	</section>

	<!-- =========================== How it compares =========================== -->
	<section id="compare" class="section wrap-wide">
		<h2>{t('home.cmp.title')}</h2>
		<p class="lead">{t('home.cmp.lead')}</p>
		<div class="table-scroll" role="region" aria-label={t('home.cmp.title')} tabindex="0">
			<table class="data cmp">
				<thead>
					<tr>
						<th>{t('home.cmp.capability')}</th>
						{#each CMP_COLS as col (col)}
							<th class:fp={col === 'fp'}>{t(`home.cmp.col.${col}`)}</th>
						{/each}
					</tr>
				</thead>
				<tbody>
					{#each CMP_ROWS as row (row)}
						<tr>
							<th scope="row">{t(`home.cmp.row.${row}.label`)}</th>
							{#each CMP_COLS as col (col)}
								<td class:fp={col === 'fp'}>{t(`home.cmp.row.${row}.${col}`)}</td>
							{/each}
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
		<p class="muted cmp-note">{t('home.cmp.note')}</p>
	</section>

	<!-- ========================= Pricing teaser ========================= -->
	<section id="pricing" class="section wrap">
		<h2>{t('home.pricing')}</h2>
		<p class="lead">{t('home.pricingLead')}</p>
		<div class="tiers">
			{#each tiers() as tier, i (tier.name)}
				<Reveal delay={i * 70}>
					<a class="tier" class:hot={tier.highlight} href={localHref('/pricing')}>
						{#if tier.highlight}
							<span class="hot-label">{t('home.mostTeams')}</span>
						{/if}
						<span class="tier-name">{tier.name}</span>
						<span class="tier-price">
							<span class="amount">{tier.price}</span>
							{#if tier.period}<span class="per">{tier.period}</span>{/if}
						</span>
						<p class="tier-tag">{tier.audience}</p>
						<ul class="tier-feats">
							{#each tier.features.slice(0, 4) as f (f)}
								<li>{f}</li>
							{/each}
						</ul>
						<span class="tier-go">{t('home.seeDetails')} &rarr;</span>
					</a>
				</Reveal>
			{/each}
		</div>
		<Reveal delay={280}>
			<p class="tiers-cta">
				<a class="btn" href={localHref('/pricing')}>{t('home.fullPricing')} &rarr;</a>
			</p>
		</Reveal>
	</section>

	<!-- =============================== FAQ =============================== -->
	<section id="faq" class="section wrap faq">
		<h2>{t('home.questions')}</h2>
		<div class="faq-grid">
			{#each HOME_FAQ as item, i (item.id)}
				<Reveal delay={(i % 2) * 70}>
					<details class="faq-card">
						<summary>
							<span>{item.q}</span>
							<span class="marker" aria-hidden="true">+</span>
						</summary>
						<p>{item.a}</p>
					</details>
				</Reveal>
			{/each}
			<Reveal delay={210}>
				<a class="faq-ghost" href={localHref('/pricing#faq')}>{t('home.allQuestions')} &rarr;</a>
			</Reveal>
		</div>
	</section>

	<!-- ============================ Closing CTA ============================ -->
	<section class="band cta-band">
		<Reveal>
			<div class="wrap cta-inner">
				<h2>{t('home.ctaTitle')}</h2>
				<p>{t('home.ctaBody')}</p>
				<div class="ctas center">
					<a class="btn btn-primary btn-lg" href={appHref('/signup')}>{t('site.signUp')} &rarr;</a>
					<a class="btn btn-lg" href={appHref('/login')}>{t('site.signIn')}</a>
					<a class="btn btn-ghost btn-lg" href={localHref('/docs/getting-started')}
						>{t('home.readDocs')}</a
					>
				</div>
			</div>
		</Reveal>
	</section>
</main>

<style>
	.nowrap {
		white-space: nowrap;
	}
	.wrap {
		max-width: 1120px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
	}
	/* Diagrams, screenshots and tables get the wider measure. */
	.wrap-wide {
		max-width: 1240px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
	}

	/* ------------------------------ Hero ------------------------------ */
	.hero-band {
		overflow: hidden;
	}
	.hero {
		display: grid;
		grid-template-columns: minmax(0, 5fr) minmax(0, 7fr);
		align-items: center;
		gap: 56px;
		padding-top: 96px;
		padding-bottom: 72px;
	}
	.hero-copy {
		animation: fade-up 0.6s var(--ease) both;
	}
	.hero .eyebrow {
		margin: 0 0 20px;
	}
	.hero h1 {
		font-size: var(--text-display);
		line-height: 1.04;
		font-weight: 600;
		letter-spacing: -0.03em;
		margin: 0 0 22px;
	}
	.sub {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 44ch;
		margin: 0 0 26px;
	}
	.problems {
		list-style: none;
		margin: 0 0 32px;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 10px;
		max-width: 52ch;
	}
	.problems li {
		display: grid;
		grid-template-columns: 11ch 1fr;
		gap: 12px;
		font-size: var(--text-sm);
		line-height: 1.5;
		color: var(--ink-2);
		padding-left: 14px;
		border-left: 2px solid var(--accent-ring);
	}
	.problems strong {
		color: var(--ink);
		font-weight: 600;
	}
	.ctas {
		display: flex;
		flex-wrap: wrap;
		gap: 12px;
	}
	.radar-line {
		margin: 18px 0 0;
		font-size: var(--text-sm);
		color: var(--ink-2);
		max-width: 52ch;
	}
	.radar-line a {
		font-weight: 600;
	}
	.ctas.center {
		justify-content: center;
	}
	.hero-visual {
		position: relative;
		min-width: 0;
		padding-bottom: 36px;
		animation: fade-up 0.7s var(--ease) 0.1s both;
	}
	.hero-window {
		position: relative;
	}
	.hero-window::before {
		content: '';
		position: absolute;
		inset: 10% -6% -8% -6%;
		z-index: -1;
		border-radius: 40px;
		background: radial-gradient(50% 60% at 50% 60%, var(--glow-accent), transparent 70%);
		filter: blur(12px);
	}
	.motion-btn {
		position: absolute;
		right: 0;
		bottom: 0;
	}

	/* ------------------------------ Stats ------------------------------ */
	.stats {
		display: grid;
		grid-template-columns: repeat(6, minmax(0, 1fr));
		gap: 24px;
		padding-top: 8px;
		padding-bottom: 72px;
	}
	.stat {
		display: flex;
		flex-direction: column;
		gap: 6px;
		padding-left: 16px;
		border-left: 1px solid var(--border-strong);
	}
	.stat-n {
		font-size: 30px;
		font-weight: 600;
		letter-spacing: -0.03em;
		line-height: 1;
		font-variant-numeric: tabular-nums;
	}
	.stat-label {
		font-size: var(--text-sm);
		line-height: 1.4;
		max-width: 26ch;
	}

	/* ---------------------------- Sections ---------------------------- */
	.section {
		padding-top: 112px;
		padding-bottom: 112px;
		scroll-margin-top: 72px;
	}
	.section + .section,
	:global(.strip) + .section {
		padding-top: 96px;
	}
	.section h2,
	.band h2 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.1;
		margin: 0 0 14px;
		max-width: 24ch;
	}
	.lead {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 62ch;
		margin: 0 0 44px;
	}
	.lead.small {
		font-size: var(--text-md);
		margin-bottom: 24px;
	}
	h3 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.015em;
		margin: 0 0 10px;
	}
	.sub-h {
		margin-top: 56px;
		margin-bottom: 6px;
	}

	/* ------------------------- How it works rows ------------------------- */
	.step {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: 56px;
		align-items: center;
		padding: 36px 0;
	}
	:global(.reveal + .reveal) .step {
		border-top: 1px solid var(--border);
	}
	.step.flip-order .step-copy {
		order: 2;
	}
	.step.flip-order .step-visual {
		order: 1;
	}
	.step-copy p {
		font-size: var(--text-md);
		line-height: 1.6;
		color: var(--ink-2);
		margin: 0;
		max-width: 46ch;
	}
	.step-n {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 30px;
		height: 30px;
		margin-bottom: 16px;
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--accent-text);
		background: var(--accent-tint);
		border-radius: var(--radius-pill);
	}
	.step-visual {
		min-width: 0;
	}
	.code {
		padding: 20px 22px;
		overflow-x: auto;
		background: var(--bg-panel);
		border-color: transparent;
		box-shadow: none;
	}
	.code pre {
		font-size: var(--text-sm);
		line-height: 1.75;
		white-space: pre;
	}
	/* Highlighter tokens arrive via {@html}, so they need :global. */
	.code pre :global(.tok-comment) {
		color: var(--ink-2);
		font-style: italic;
	}
	.code pre :global(.tok-string) {
		color: var(--accent);
	}
	.code pre :global(.tok-keyword) {
		font-weight: 600;
	}

	/* ---------------------------- Detection ---------------------------- */
	.principles {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 20px;
	}
	.principle {
		padding: 24px;
	}
	.principle h3 {
		font-size: var(--text-md);
		margin-bottom: 8px;
	}
	.principle p {
		margin: 0;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
	}

	/* ------------------------------ Bento ------------------------------ */
	.bento,
	.cards2 {
		display: grid;
		gap: 20px;
	}
	.bento {
		grid-template-columns: repeat(6, minmax(0, 1fr));
	}
	.cards2 {
		grid-template-columns: repeat(2, minmax(0, 1fr));
	}
	.bento > :global(.reveal),
	.cards2 > :global(.reveal) {
		display: flex;
		min-width: 0;
	}
	.bento > :global(.reveal:nth-child(1)),
	.bento > :global(.reveal:nth-child(4)) {
		grid-column: span 4;
	}
	.bento > :global(.reveal:nth-child(2)),
	.bento > :global(.reveal:nth-child(3)) {
		grid-column: span 2;
	}
	.bento > :global(.reveal:nth-child(5)),
	.bento > :global(.reveal:nth-child(6)) {
		grid-column: span 3;
	}
	.card {
		padding: 26px 26px 22px;
		width: 100%;
		display: flex;
		flex-direction: column;
		position: relative;
		overflow: hidden;
		transition:
			box-shadow var(--dur) var(--ease),
			transform var(--dur) var(--ease),
			border-color var(--dur) var(--ease);
	}
	.card::after {
		content: '';
		position: absolute;
		right: -40px;
		top: -40px;
		width: 160px;
		height: 160px;
		border-radius: 50%;
		background: radial-gradient(circle, var(--glow-accent), transparent 70%);
		opacity: 0;
		transition: opacity var(--dur) var(--ease);
		pointer-events: none;
	}
	.card:hover {
		transform: translateY(-3px);
		box-shadow: var(--shadow-md);
		border-color: var(--border-strong);
	}
	.card:hover::after {
		opacity: 1;
	}
	.card h3 {
		font-size: var(--text-lg);
		margin-bottom: 8px;
		display: flex;
		align-items: center;
		gap: 10px;
		flex-wrap: wrap;
	}
	.card .body {
		font-size: var(--text-md);
		line-height: 1.6;
		color: var(--ink-2);
		margin: 0;
		flex: 1;
		max-width: 52ch;
	}
	.card-link {
		margin-top: 18px;
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--accent);
		text-decoration: none;
	}
	.card-link:hover {
		text-decoration: underline;
	}
	.beta {
		font-size: 11px;
	}
	.who .metric {
		margin: 18px 0 0;
		padding-top: 14px;
		border-top: 1px solid var(--border);
		font-size: var(--text-xs);
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.metric-v {
		font-family: var(--font-mono);
		font-size: var(--text-sm);
		color: var(--ink);
	}

	/* --------------------------- Integrations --------------------------- */
	.int-facts {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 24px;
		margin-top: 40px;
	}
	.int-fact {
		border-left: 2px solid var(--accent-ring);
		padding-left: 16px;
	}
	.int-fact h3 {
		font-size: var(--text-md);
		margin-bottom: 6px;
	}
	.int-fact p {
		margin: 0;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
	}

	/* ------------------------- Full-width bands ------------------------- */
	.band {
		position: relative;
		border-top: 1px solid var(--border);
		border-bottom: 1px solid var(--border);
		background: var(--surface-2);
		padding: 72px 0;
	}
	.band h2 {
		margin-bottom: 20px;
	}
	.band .muted {
		margin: 0;
	}

	/* -------------------------- Who shows up band -------------------------- */
	.bots-band h2 {
		margin-bottom: 32px;
	}
	.bots-footer {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 16px;
		flex-wrap: wrap;
		margin-top: 32px;
	}
	.legend {
		display: flex;
		gap: 18px;
		font-size: var(--text-sm);
	}
	.legend-item {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		color: var(--ink-2);
	}
	.ldot {
		width: 8px;
		height: 8px;
		border-radius: 50%;
	}
	.bots-cta {
		display: flex;
		align-items: center;
		gap: 16px;
	}
	.stat-line {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.bots-caption {
		margin-top: 18px;
	}

	/* ------------------------------ Trust ------------------------------ */
	.trust-band {
		padding: 112px 0;
		scroll-margin-top: 72px;
		background: var(--bg);
	}
	.trust-band::before {
		content: '';
		position: absolute;
		inset: 0;
		pointer-events: none;
		background: radial-gradient(40% 50% at 85% 10%, var(--glow-accent), transparent 60%);
		opacity: 0.7;
	}
	.trust-band .wrap {
		position: relative;
	}
	.trust-band .lead {
		margin-bottom: 44px;
	}
	.trust-grid {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 28px 24px;
	}
	.trust-item {
		padding-top: 14px;
		border-top: 1px solid var(--border-strong);
	}
	.trust-item h3 {
		font-size: var(--text-md);
		font-weight: 600;
		margin-bottom: 6px;
	}
	.trust-item p {
		margin: 0;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
	}
	.trust-links {
		display: flex;
		flex-wrap: wrap;
		gap: 20px;
		margin-top: 44px;
		padding-top: 20px;
		border-top: 1px solid var(--border);
	}
	.trust-links a {
		font-size: var(--text-sm);
		font-weight: 500;
	}

	/* ----------------------------- Compare ----------------------------- */
	.table-scroll {
		overflow: auto;
		max-height: 70vh;
		border: 1px solid var(--border);
		border-radius: var(--radius-lg);
		background: var(--surface);
		box-shadow: var(--shadow-sm);
	}
	.cmp th,
	.cmp td {
		white-space: normal;
		vertical-align: top;
		height: auto;
		padding: 14px 18px;
		font-size: var(--text-sm);
		line-height: 1.5;
	}
	.cmp thead th {
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--ink);
		background: var(--surface);
		box-shadow: 0 1px 0 var(--border);
		border-bottom: none;
	}
	.cmp tbody th {
		text-align: left;
		font-weight: 600;
		color: var(--ink);
		background: none;
		border-bottom: 1px solid var(--border);
		width: 20%;
	}
	.cmp tbody tr:nth-child(even) td,
	.cmp tbody tr:nth-child(even) th {
		background: var(--surface-2);
	}
	.cmp td {
		color: var(--ink-2);
		width: 20%;
	}
	.cmp td.fp,
	.cmp th.fp {
		color: var(--ink);
		background: var(--accent-tint) !important;
	}
	.cmp thead th.fp {
		color: var(--accent);
	}
	.cmp tr:last-child th,
	.cmp tr:last-child td {
		border-bottom: none;
	}
	.cmp-note {
		margin-top: 14px;
	}

	/* --------------------------- Pricing teaser --------------------------- */
	.tiers {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 20px;
		align-items: stretch;
		/* room for the overlapping "Most teams" tab */
		padding-top: 12px;
	}
	.tiers > :global(.reveal) {
		display: flex;
	}
	.tier {
		position: relative;
		width: 100%;
		padding: 28px 24px 22px;
		display: flex;
		flex-direction: column;
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius-lg);
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-sm);
		color: inherit;
		text-decoration: none;
		transition:
			box-shadow var(--dur) var(--ease),
			transform var(--dur) var(--ease),
			border-color var(--dur) var(--ease);
	}
	.tier:hover {
		transform: translateY(-3px);
		box-shadow: var(--shadow-md);
		border-color: var(--border-strong);
	}
	.tier.hot {
		border-color: var(--accent-text);
		box-shadow:
			0 0 0 3px var(--accent-tint),
			var(--shadow-md);
		transform: translateY(-6px);
	}
	.tier.hot:hover {
		transform: translateY(-9px);
	}
	.hot-label {
		position: absolute;
		top: 0;
		left: 50%;
		transform: translate(-50%, -50%);
		background: var(--accent);
		border-radius: var(--radius-pill);
		padding: 4px 12px;
		font-size: var(--text-xs);
		font-weight: 600;
		color: var(--on-accent);
		white-space: nowrap;
		box-shadow: var(--shadow-sm);
	}
	.tier-name {
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--ink-2);
	}
	.tier-price {
		display: flex;
		align-items: baseline;
		gap: 4px;
		margin: 12px 0 4px;
	}
	.tier-price .amount {
		font-size: 34px;
		font-weight: 600;
		letter-spacing: -0.03em;
		line-height: 1;
	}
	.tier-price .per {
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.tier-tag {
		font-size: var(--text-sm);
		color: var(--ink-2);
		margin: 0 0 18px;
	}
	.tier-feats {
		list-style: none;
		margin: 0 0 18px;
		padding: 16px 0 0;
		border-top: 1px solid var(--border);
		display: flex;
		flex-direction: column;
		gap: 9px;
		flex: 1;
	}
	.tier-feats li {
		position: relative;
		font-size: var(--text-sm);
		line-height: 1.45;
		padding-left: 22px;
	}
	.tier-feats li::before {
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
	.tier-go {
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--accent);
	}
	.tiers-cta {
		text-align: center;
		margin: 32px 0 0;
	}

	/* ------------------------------- FAQ ------------------------------- */
	.faq-grid {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 14px;
		align-items: start;
		margin-top: 36px;
	}
	.faq-card {
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius-lg);
		box-shadow: var(--shadow-sm);
		transition:
			border-color var(--dur) var(--ease),
			box-shadow var(--dur) var(--ease);
	}
	.faq-card:hover {
		border-color: var(--border-strong);
	}
	.faq-card[open] {
		border-color: var(--accent-ring);
		box-shadow: var(--shadow-md);
	}
	.faq-card summary {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		padding: 18px 20px;
		font-size: var(--text-md);
		font-weight: 500;
		cursor: pointer;
		list-style: none;
		border-radius: var(--radius-lg);
	}
	.faq-card summary::-webkit-details-marker {
		display: none;
	}
	.faq-card summary::marker {
		content: '';
	}
	.marker {
		flex: none;
		width: 26px;
		height: 26px;
		display: inline-grid;
		place-items: center;
		border-radius: 50%;
		font-size: var(--text-md);
		color: var(--ink-2);
		background: var(--ink-soft);
		transition:
			transform var(--dur) var(--ease),
			color var(--dur) var(--ease),
			background var(--dur) var(--ease);
	}
	.faq-card[open] .marker {
		transform: rotate(45deg);
		color: var(--accent-text);
		background: var(--accent-tint);
	}
	.faq-card p {
		margin: 0;
		padding: 0 20px 20px;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
		max-width: 62ch;
		animation: fade-up var(--dur) var(--ease) both;
	}
	.faq-ghost {
		display: flex;
		align-items: center;
		justify-content: center;
		min-height: 60px;
		border: 1px dashed var(--border-strong);
		border-radius: var(--radius-lg);
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink-2);
		text-decoration: none;
		transition:
			border-color var(--dur) var(--ease),
			color var(--dur) var(--ease);
	}
	.faq-ghost:hover {
		border-color: var(--accent);
		color: var(--ink);
	}

	/* ---------------------------- Closing CTA ---------------------------- */
	.cta-band {
		padding: 120px 0;
		background: var(--bg);
		border-bottom: none;
		overflow: hidden;
	}
	.cta-band::before {
		content: '';
		position: absolute;
		inset: 0;
		pointer-events: none;
		background:
			radial-gradient(50% 70% at 50% 100%, var(--glow-accent), transparent 70%),
			radial-gradient(30% 40% at 20% 20%, var(--glow-warm), transparent 70%);
	}
	.cta-inner {
		position: relative;
		text-align: center;
	}
	.cta-inner h2 {
		margin: 0 auto 14px;
		max-width: 20ch;
	}
	.cta-inner p {
		font-size: var(--text-lg);
		color: var(--ink-2);
		margin: 0 auto 32px;
		max-width: 48ch;
	}

	@media (prefers-reduced-motion: reduce) {
		.card,
		.card:hover,
		.tier,
		.tier:hover,
		.tier.hot,
		.tier.hot:hover {
			transform: none;
			transition: none;
		}
		.marker {
			transition: none;
		}
	}
</style>
