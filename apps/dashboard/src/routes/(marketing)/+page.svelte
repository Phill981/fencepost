<script lang="ts">
	import BotMarquee from '$lib/marketing/BotMarquee.svelte';
	import CountUp from '$lib/marketing/CountUp.svelte';
	import DecisionStream from '$lib/marketing/DecisionStream.svelte';
	import DetectionStack from '$lib/marketing/DetectionStack.svelte';
	import IntegrationTabs from '$lib/marketing/IntegrationTabs.svelte';
	import PolicyFlip from '$lib/marketing/PolicyFlip.svelte';
	import ProductTour from '$lib/marketing/ProductTour.svelte';
	import Reveal from '$lib/marketing/Reveal.svelte';
	import VerdictFeed from '$lib/marketing/VerdictFeed.svelte';
	import VerdictStrip from '$lib/marketing/VerdictStrip.svelte';
	import { FAMILIES, RAW_TOOLS, SEARCH_ENGINES } from '$lib/marketing/bots-data';
	import { faq, tiers } from '$lib/marketing/pricing';
	import { COMPANY } from '$lib/legal/company';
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

	const WHO = ['publishers', 'docs', 'shop', 'agencies'] as const;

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

	/** Audience tagline per tier; names, prices, features and the highlight come from tiers(). */
	const tierTag = (name: string) =>
		['Free', 'Starter', 'Growth', 'Scale'].includes(name)
			? t(`home.tag.${name as 'Free' | 'Starter' | 'Growth' | 'Scale'}`)
			: '';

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

	const companyLine = $derived(`${COMPANY.name} ${COMPANY.legalForm}`.replace(/\s+/g, ' ').trim());
</script>

<svelte:head>
	<title>{t('home.title')}</title>
	<meta name="description" content={t('home.description')} />
</svelte:head>

<main id="main" tabindex="-1">
	<!-- ============================== Hero ============================== -->
	<section class="hero wrap">
		<div class="hero-copy">
			<p class="eyebrow mono">{t('home.eyebrow')}</p>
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
				<a class="btn btn-primary btn-lg" href="/overview">{t('home.openDashboard')}</a>
				<a class="btn btn-lg" href="#detection">{t('home.seeDetection')}</a>
			</div>
		</div>
		<div class="hero-visual">
			<DecisionStream />
			<button
				type="button"
				class="motion-btn"
				aria-pressed={motion.paused}
				onclick={() => setMotionPaused(!motion.paused)}
				>{motion.paused ? t('mkt.play') : t('mkt.pause')}</button
			>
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

	<VerdictStrip />

	<!-- ========================== How it works ========================== -->
	<section id="how" class="section wrap">
		<h2>{t('home.how')}</h2>
		<p class="lead">{t('home.howLead')}</p>

		<Reveal>
			<div class="step">
				<div class="step-copy">
					<span class="step-n mono">1</span>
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
					<span class="step-n mono">2</span>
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
					<span class="step-n mono">3</span>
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
					<div class="legend mono" role="group" aria-label={t('home.legend')}>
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
						<p class="stat-line mono">
							{t('home.botStats', {
								families: FAMILIES.length,
								search: SEARCH_ENGINES.length,
								raw: RAW_TOOLS.length
							})}
						</p>
						<a class="btn" href="/crawlers">{t('home.browse')} &rarr;</a>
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

	<!-- ========================= Beyond blocking ========================= -->
	<section id="beyond" class="section wrap">
		<h2>{t('home.beyond.title')}</h2>
		<p class="lead">{t('home.beyond.lead')}</p>
		<div class="cards3">
			{#each BEYOND as id, i (id)}
				<Reveal delay={(i % 3) * 70}>
					<article class="panel card">
						<h3>
							{t(`home.beyond.${id}.title`)}
							{#if id === 'ppc'}<span class="badge badge-warn beta">{t('home.beta')}</span>{/if}
						</h3>
						<p class="body">{t(`home.beyond.${id}.body`)}</p>
						<a class="card-link" href={BEYOND_HREF[id]}>{t(`home.beyond.${id}.link`)} &rarr;</a>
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
				<a href="/docs/trust">{t('home.trust.linkTrust')}</a>
				<a href="/docs/privacy">{t('home.trust.linkPrivacy')}</a>
				<a href="/legal/privacy">{t('home.trust.linkPolicy')}</a>
				<a href="/legal/terms">{t('site.terms')}</a>
				<a href="/legal/imprint">{t('site.imprint')}</a>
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
							<span class="mono">{t(`home.who.${id}.metric`)}</span>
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
					<a class="tier" class:hot={tier.highlight} href="/pricing">
						{#if tier.highlight}
							<span class="hot-label mono">{t('home.mostTeams')}</span>
						{/if}
						<span class="tier-name">{tier.name}</span>
						<span class="tier-price">
							<span class="amount mono">{tier.price}</span>
							{#if tier.period}<span class="per mono">{tier.period}</span>{/if}
						</span>
						<p class="tier-tag">{tierTag(tier.name)}</p>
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
				<a class="btn" href="/pricing">{t('home.fullPricing')} &rarr;</a>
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
							<span class="marker mono" aria-hidden="true">+</span>
						</summary>
						<p>{item.a}</p>
					</details>
				</Reveal>
			{/each}
			<Reveal delay={210}>
				<a class="faq-ghost" href="/pricing#faq">{t('home.allQuestions')} &rarr;</a>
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
					<a class="btn btn-primary" href="/overview">{t('home.openDashboard')} &rarr;</a>
					<a class="btn" href="/docs/getting-started">{t('home.readDocs')}</a>
				</div>
			</div>
		</Reveal>
	</section>
</main>

<style>
	/* The one display size this page earns, hero headline only. */
	main {
		--text-display: clamp(30px, 3.2vw, 44px);
	}
	.nowrap {
		white-space: nowrap;
	}
	.wrap {
		max-width: 1040px;
		margin: 0 auto;
		padding-left: var(--gutter);
		padding-right: var(--gutter);
	}
	/* Diagrams, screenshots and tables get the wider measure. */
	.wrap-wide {
		max-width: 1240px;
		margin: 0 auto;
		padding-left: var(--gutter);
		padding-right: var(--gutter);
	}

	/* ------------------------------ Hero ------------------------------ */
	.hero {
		display: grid;
		grid-template-columns: minmax(0, 5fr) minmax(0, 7fr);
		align-items: center;
		gap: 36px;
		padding-top: 56px;
		padding-bottom: 32px;
	}
	.eyebrow {
		font-size: var(--text-xs);
		color: var(--ink-2);
		letter-spacing: 0.06em;
		text-transform: uppercase;
		margin: 0 0 12px;
	}
	.hero h1 {
		font-size: var(--text-display);
		line-height: 1.12;
		font-weight: 650;
		letter-spacing: -0.015em;
		margin: 0 0 16px;
	}
	.sub {
		font-size: var(--text-md);
		color: var(--ink-2);
		max-width: 48ch;
		margin: 0 0 18px;
	}
	.problems {
		list-style: none;
		margin: 0 0 24px;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 8px;
		max-width: 52ch;
	}
	.problems li {
		display: grid;
		grid-template-columns: 11ch 1fr;
		gap: 10px;
		font-size: var(--text-sm);
		color: var(--ink-2);
		padding-left: 10px;
		border-left: 2px solid var(--border);
	}
	.problems strong {
		color: var(--ink);
		font-weight: 600;
	}
	.ctas {
		display: flex;
		flex-wrap: wrap;
		gap: 10px;
	}
	.ctas.center {
		justify-content: center;
	}
	.btn-lg {
		height: 36px;
		padding: 0 16px;
		font-size: var(--text-md);
		text-decoration: none;
	}
	.hero-visual {
		position: relative;
		min-width: 0;
		padding-bottom: 30px;
	}
	.motion-btn {
		position: absolute;
		right: 0;
		bottom: 0;
		font: inherit;
		font-size: var(--text-xs);
		padding: 3px 8px;
		color: var(--ink-2);
		background: var(--bg);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		cursor: pointer;
	}
	.motion-btn:hover {
		color: var(--ink);
	}

	/* ------------------------------ Stats ------------------------------ */
	.stats {
		display: grid;
		grid-template-columns: repeat(6, minmax(0, 1fr));
		gap: 16px;
		padding-top: 8px;
		padding-bottom: 40px;
	}
	.stat {
		display: flex;
		flex-direction: column;
		gap: 4px;
		border-left: 2px solid var(--border);
		padding-left: 12px;
	}
	.stat-n {
		font-size: var(--text-xl);
		font-weight: 600;
	}
	.stat-label {
		font-size: var(--text-xs);
		max-width: 26ch;
	}

	/* ---------------------------- Sections ---------------------------- */
	.section {
		padding-top: 56px;
		padding-bottom: 56px;
		scroll-margin-top: 64px;
	}
	.section h2 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.01em;
		margin: 0 0 10px;
	}
	.lead {
		font-size: var(--text-md);
		color: var(--ink-2);
		max-width: 70ch;
		margin: 0 0 28px;
	}
	.lead.small {
		font-size: var(--text-sm);
		margin-bottom: 18px;
	}
	h3 {
		font-size: var(--text-lg);
		font-weight: 600;
		margin: 0 0 8px;
	}
	.sub-h {
		margin-top: 32px;
		margin-bottom: 4px;
	}

	/* ------------------------- How it works rows ------------------------- */
	.step {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: 40px;
		align-items: center;
		padding: 28px 0;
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
		color: var(--ink-2);
		margin: 0;
		max-width: 48ch;
	}
	.step-n {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 26px;
		height: 26px;
		margin-bottom: 12px;
		font-size: var(--text-sm);
		color: var(--accent);
		border: 1px solid var(--accent);
		border-radius: var(--radius);
	}
	.step-visual {
		min-width: 0;
	}
	.code {
		padding: 16px;
		overflow-x: auto;
	}
	.code pre {
		font-size: var(--text-sm);
		line-height: 1.7;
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
		gap: 16px;
	}
	.principle {
		padding: 16px;
	}
	.principle h3 {
		font-size: var(--text-md);
		margin-bottom: 6px;
	}
	.principle p {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--ink-2);
	}

	/* ------------------------------ Cards ------------------------------ */
	.cards3,
	.cards2 {
		display: grid;
		gap: 16px;
	}
	.cards3 {
		grid-template-columns: repeat(3, minmax(0, 1fr));
	}
	.cards2 {
		grid-template-columns: repeat(2, minmax(0, 1fr));
	}
	.cards3 > :global(.reveal),
	.cards2 > :global(.reveal) {
		display: flex;
	}
	.card {
		padding: 16px;
		width: 100%;
		display: flex;
		flex-direction: column;
		transition:
			border-color 0.15s ease,
			transform 0.15s ease;
	}
	.card:hover {
		border-color: var(--accent);
		transform: translateY(-2px);
	}
	.card h3 {
		font-size: var(--text-md);
		margin-bottom: 6px;
		display: flex;
		align-items: center;
		gap: 8px;
		flex-wrap: wrap;
	}
	.card .body {
		font-size: var(--text-sm);
		color: var(--ink-2);
		margin: 0;
		flex: 1;
	}
	.card-link {
		margin-top: 14px;
		padding-top: 10px;
		border-top: 1px solid var(--border);
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--accent);
		text-decoration: none;
	}
	.card-link:hover {
		text-decoration: underline;
	}
	.beta {
		height: 16px;
		font-size: 11px;
	}
	.who .metric {
		margin: 14px 0 0;
		padding-top: 10px;
		border-top: 1px solid var(--border);
		font-size: var(--text-xs);
		display: flex;
		flex-direction: column;
		gap: 3px;
	}
	.who .metric .mono {
		font-size: var(--text-xs);
		color: var(--ink);
	}

	/* --------------------------- Integrations --------------------------- */
	.int-facts {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 16px;
		margin-top: 28px;
	}
	.int-fact {
		border-left: 2px solid var(--border);
		padding-left: 12px;
	}
	.int-fact h3 {
		font-size: var(--text-md);
		margin-bottom: 4px;
	}
	.int-fact p {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--ink-2);
	}

	/* ------------------------- Full-width bands ------------------------- */
	.band {
		border-top: 1px solid var(--border);
		border-bottom: 1px solid var(--border);
		background: var(--bg-panel);
		padding: 36px 0;
	}
	.band h2 {
		font-size: var(--text-lg);
		font-weight: 600;
		margin: 0 0 14px;
	}
	.band .muted {
		margin: 0;
	}

	/* -------------------------- Who shows up band -------------------------- */
	.bots-band h2 {
		margin-bottom: 20px;
	}
	.bots-footer {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 16px;
		flex-wrap: wrap;
		margin-top: 22px;
	}
	.legend {
		display: flex;
		gap: 16px;
		font-size: var(--text-xs);
	}
	.legend-item {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		color: var(--ink-2);
	}
	.ldot {
		width: 7px;
		height: 7px;
		border-radius: 1px;
	}
	.bots-cta {
		display: flex;
		align-items: center;
		gap: 14px;
	}
	.stat-line {
		margin: 0;
		color: var(--ink-2);
	}
	.bots-cta .btn {
		text-decoration: none;
	}
	.bots-caption {
		margin-top: 14px;
	}

	/* ------------------------------ Trust ------------------------------ */
	.trust-band {
		padding: 56px 0;
		scroll-margin-top: 64px;
	}
	.trust-band h2 {
		font-size: var(--text-xl);
		margin-bottom: 10px;
	}
	.trust-band .lead {
		margin-bottom: 24px;
	}
	.trust-grid {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 20px 16px;
	}
	.trust-item h3 {
		font-size: var(--text-sm);
		font-weight: 600;
		margin-bottom: 4px;
	}
	.trust-item p {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.trust-links {
		display: flex;
		flex-wrap: wrap;
		gap: 16px;
		margin-top: 28px;
		padding-top: 16px;
		border-top: 1px solid var(--border);
	}
	.trust-links a {
		font-size: var(--text-sm);
	}

	/* ----------------------------- Compare ----------------------------- */
	.table-scroll {
		overflow-x: auto;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--bg-inset);
	}
	.cmp th,
	.cmp td {
		white-space: normal;
		vertical-align: top;
		height: auto;
		padding: 10px 12px;
		font-size: var(--text-sm);
	}
	.cmp tbody th {
		text-align: left;
		font-weight: 600;
		color: var(--ink);
		background: none;
		border-bottom: 1px solid var(--border);
		width: 20%;
	}
	.cmp td {
		color: var(--ink-2);
		width: 20%;
	}
	.cmp td.fp,
	.cmp th.fp {
		color: var(--ink);
		background: var(--bg-panel);
	}
	.cmp thead th.fp {
		color: var(--ink);
		font-weight: 600;
	}
	.cmp tr:last-child th {
		border-bottom: none;
	}
	.cmp-note {
		margin-top: 12px;
	}

	/* --------------------------- Pricing teaser --------------------------- */
	.tiers {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 16px;
		align-items: stretch;
		/* room for the overlapping "Most teams" tab */
		padding-top: 10px;
	}
	.tiers > :global(.reveal) {
		display: flex;
	}
	.tier {
		position: relative;
		width: 100%;
		padding: 24px 20px 18px;
		display: flex;
		flex-direction: column;
		background: var(--bg-inset);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		color: inherit;
		text-decoration: none;
		transition:
			border-color 0.15s ease,
			transform 0.15s ease;
	}
	.tier:hover {
		border-color: var(--accent);
		transform: translateY(-2px);
	}
	.tier.hot {
		border-color: var(--accent);
	}
	.hot-label {
		position: absolute;
		top: 0;
		left: 50%;
		transform: translate(-50%, -50%);
		background: var(--bg);
		border: 1px solid var(--accent);
		border-radius: var(--radius);
		padding: 2px 10px;
		font-size: var(--text-xs);
		font-weight: 500;
		color: var(--ink);
		letter-spacing: 0.04em;
		white-space: nowrap;
	}
	.tier-name {
		font-size: var(--text-xs);
		font-weight: 600;
		letter-spacing: 0.08em;
		text-transform: uppercase;
		color: var(--ink-2);
	}
	.tier-price {
		display: flex;
		align-items: baseline;
		gap: 3px;
		margin: 10px 0 2px;
	}
	.tier-price .amount {
		font-size: var(--text-xl);
		font-weight: 600;
		line-height: 1;
	}
	.tier-price .per {
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.tier-tag {
		font-size: var(--text-sm);
		color: var(--ink-2);
		margin: 0 0 16px;
	}
	.tier-feats {
		list-style: none;
		margin: 0 0 16px;
		padding: 14px 0 0;
		border-top: 1px solid var(--border);
		display: flex;
		flex-direction: column;
		gap: 8px;
		flex: 1;
	}
	.tier-feats li {
		position: relative;
		font-size: var(--text-sm);
		padding-left: 20px;
	}
	.tier-feats li::before {
		content: '✓';
		position: absolute;
		left: 0;
		color: var(--accent);
		font-weight: 600;
	}
	.tier-go {
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--accent);
	}
	.tiers-cta {
		text-align: center;
		margin: 24px 0 0;
	}
	.tiers-cta .btn {
		text-decoration: none;
	}

	/* ------------------------------- FAQ ------------------------------- */
	.faq-grid {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 12px;
		align-items: start;
	}
	.faq-card {
		background: var(--bg-inset);
		border: 1px solid var(--border);
		border-left-width: 2px;
		border-radius: var(--radius);
	}
	.faq-card[open] {
		border-left-color: var(--accent);
	}
	.faq-card summary {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		padding: 14px;
		font-size: var(--text-md);
		font-weight: 500;
		cursor: pointer;
		list-style: none;
	}
	.faq-card summary::-webkit-details-marker {
		display: none;
	}
	.faq-card summary::marker {
		content: '';
	}
	.marker {
		flex: none;
		font-size: var(--text-md);
		color: var(--ink-2);
		transition:
			transform 0.2s ease,
			color 0.2s ease;
	}
	.faq-card[open] .marker {
		transform: rotate(45deg);
		color: var(--accent);
	}
	.faq-card p {
		margin: 0;
		padding: 0 14px 14px;
		font-size: var(--text-sm);
		color: var(--ink-2);
		max-width: 62ch;
	}
	.faq-ghost {
		display: flex;
		align-items: center;
		justify-content: center;
		min-height: 51px;
		border: 1px dashed var(--border-strong);
		border-radius: var(--radius);
		font-size: var(--text-sm);
		color: var(--ink-2);
		text-decoration: none;
		transition:
			border-color 0.15s ease,
			color 0.15s ease;
	}
	.faq-ghost:hover {
		border-color: var(--accent);
		color: var(--ink);
	}

	/* ---------------------------- Closing CTA ---------------------------- */
	.cta-band {
		padding: 48px 0;
	}
	.cta-inner {
		text-align: center;
	}
	.cta-inner h2 {
		margin: 0 0 8px;
	}
	.cta-inner p {
		font-size: var(--text-sm);
		color: var(--ink-2);
		margin: 0 0 20px;
	}
	.cta-inner .btn {
		text-decoration: none;
	}

	@media (prefers-reduced-motion: reduce) {
		.card,
		.card:hover,
		.tier,
		.tier:hover {
			transform: none;
			transition: none;
		}
		.marker {
			transition: none;
		}
	}
</style>
