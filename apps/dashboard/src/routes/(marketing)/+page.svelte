<script lang="ts">
	import BotMarquee from '$lib/marketing/BotMarquee.svelte';
	import CountUp from '$lib/marketing/CountUp.svelte';
	import GlobeHero from '$lib/marketing/GlobeHero.svelte';
	import PolicyFlip from '$lib/marketing/PolicyFlip.svelte';
	import Reveal from '$lib/marketing/Reveal.svelte';
	import VerdictFeed from '$lib/marketing/VerdictFeed.svelte';
	import VerdictStrip from '$lib/marketing/VerdictStrip.svelte';
	import { FAMILIES, RAW_TOOLS, SEARCH_ENGINES } from '$lib/marketing/bots-data';
	import { faq, tiers } from '$lib/marketing/pricing';
	import { t, type MessageKey } from '$lib/i18n';
	import { highlight } from '$lib/utils/highlight';
	import { motion, setMotionPaused } from '$lib/marketing/motion.svelte';

	const SNIPPET = `import { fencepost } from "@fencepost/next";
export default fencepost({ key: process.env.FENCEPOST_KEY, mode: "monitor" });`;

	// Every number here is true of the product, never a usage or customer stat.
	const STATS: { value: number; suffix: string; prefix?: string; label: MessageKey }[] = [
		{ value: FAMILIES.length, suffix: '', label: 'home.stat.families' },
		{ value: 5, suffix: '', label: 'home.stat.actions' },
		{ value: 15, suffix: ' ms', prefix: 'p99 < ', label: 'home.stat.p99' },
		{ value: 25, suffix: ' ms', label: 'home.stat.timeout' }
	];

	const FEATURE_IDS = ['crawler', 'routes', 'search', 'failopen', 'monitor', 'eu'] as const;
	const FEATURES = $derived(
		FEATURE_IDS.map((id) => ({
			id,
			title: t(`home.f.${id}.title`),
			body: t(`home.f.${id}.body`),
			fact: t(`home.f.${id}.fact`, { n: SEARCH_ENGINES.length - 3 })
		}))
	);

	/** Audience tagline per tier; names, prices, features and the highlight come from tiers(). */
	const tierTag = (name: string) =>
		['Free', 'Starter', 'Growth', 'Scale'].includes(name)
			? t(`home.tag.${name as 'Free' | 'Starter' | 'Growth' | 'Scale'}`)
			: '';

	// Two items from the shared FAQ; the honesty question lives only on home.
	const HOME_FAQ = $derived([
		...faq().filter((f) => f.id === 'down' || f.id === 'proxy'),
		{ id: 'honest', q: t('home.honestQ'), a: t('home.honestA') }
	]);
</script>

<svelte:head>
	<title>{t('home.title')}</title>
	<meta name="description" content={t('home.description')} />
</svelte:head>

<main id="main" tabindex="-1">
	<!-- ============================== Hero ============================== -->
	<section class="hero wrap">
		<div class="hero-copy">
			<h1>{t('home.h1a')} <span class="nowrap">{t('home.h1b')}</span></h1>
			<p class="sub">{t('home.sub')}</p>
			<div class="ctas">
				<a class="btn btn-primary btn-lg" href="/overview">{t('home.openDashboard')}</a>
				<a class="btn btn-lg" href="/pricing">{t('home.seePricing')}</a>
			</div>
		</div>
		<div class="hero-globe">
			<GlobeHero />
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

	<!-- ============================ Features ============================ -->
	<section class="section wrap">
		<h2>{t('home.whatYouGet')}</h2>
		<div class="features">
			{#each FEATURES as f, i (f.title)}
				<Reveal delay={(i % 3) * 70}>
					<article class="panel feature">
						<div class="vignette" aria-hidden="true">
							{#if f.id === 'crawler'}
								<span class="vchip"
									><span class="vdot" style:background="var(--cat-2)"></span>GPTBot</span
								>
								<span class="vchip"
									><span class="vdot" style:background="var(--cat-2)"></span>ClaudeBot</span
								>
								<span class="vchip"
									><span class="vdot" style:background="var(--cat-1)"></span>curl</span
								>
							{:else if f.id === 'routes'}
								<div class="vlines">
									<span class="vline"
										><span class="vpath">/blog/*</span><span class="varrow">&rarr;</span><span
											class="v-block">{t('home.v.block')}</span
										></span
									>
									<span class="vline"
										><span class="vpath">/api/*</span><span class="varrow">&rarr;</span><span
											class="v-allow">{t('home.v.allow')}</span
										></span
									>
								</div>
							{:else if f.id === 'search'}
								<div class="vlines">
									<span class="vline"
										><span class="vname">Googlebot</span><span
											><span class="v-allow">&check;</span> {t('home.v.rdns')}</span
										></span
									>
									<span class="vline vfaded"
										><span class="vname">spoofed-Googlebot</span><span
											><span class="v-block">&cross;</span> 95.216.&hellip;</span
										></span
									>
								</div>
							{:else if f.id === 'failopen'}
								<span class="vtimeline"
									><span>0 ms</span><span class="vrule"></span><span>25 ms</span><span
										class="v-allow">{t('home.v.toAllow')}</span
									></span
								>
							{:else if f.id === 'monitor'}
								<span class="vghost">{t('home.v.wouldHave')}</span>
							{:else if f.id === 'eu'}
								<div class="vlines">
									<span class="vline"
										><span
											>203.0.113.87 <span class="varrow">&rarr;</span> 203.0.113.0<span
												class="v-allow">/24</span
											></span
										></span
									>
									<span class="vafter">{t('home.v.after7')}</span>
								</div>
							{/if}
						</div>
						<h3>{f.title}</h3>
						<p class="body">{f.body}</p>
						<p class="fact mono">{f.fact}</p>
					</article>
				</Reveal>
			{/each}
		</div>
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

	<!-- ========================= Pricing teaser ========================= -->
	<section class="section wrap">
		<h2>{t('home.pricing')}</h2>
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
	<section class="section wrap faq">
		<h2>{t('home.questions')}</h2>
		<div class="faq-grid">
			{#each HOME_FAQ as item, i (item.id)}
				<Reveal delay={i * 70}>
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
				<a class="btn btn-primary" href="/overview">{t('home.openDashboard')} &rarr;</a>
			</div>
		</Reveal>
	</section>
</main>

<style>
	.hero-globe {
		position: relative;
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
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		cursor: pointer;
	}
	.motion-btn:hover {
		color: var(--ink);
	}
	.nowrap {
		white-space: nowrap;
	}
	/* The one display size this page earns, hero headline only. */
	main {
		--text-display: clamp(34px, 6.5vw, 44px);
	}

	.wrap {
		max-width: 1040px;
		margin: 0 auto;
		padding-left: var(--gutter);
		padding-right: var(--gutter);
	}

	/* ------------------------------ Hero ------------------------------ */
	.hero {
		display: grid;
		grid-template-columns: minmax(0, 7fr) minmax(0, 5fr);
		align-items: center;
		gap: 32px;
		padding-top: 56px;
		padding-bottom: 32px;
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
		max-width: 44ch;
		margin: 0 0 24px;
	}
	.ctas {
		display: flex;
		flex-wrap: wrap;
		gap: 10px;
	}
	.btn-lg {
		height: 36px;
		padding: 0 16px;
		font-size: var(--text-md);
		text-decoration: none;
	}
	.hero-globe {
		aspect-ratio: 1 / 1;
		width: 100%;
		max-width: 440px;
		justify-self: end;
	}
	@media (max-width: 820px) {
		.hero {
			grid-template-columns: 1fr;
			padding-top: 36px;
		}
		.hero-globe {
			justify-self: center;
			max-width: 340px;
		}
	}

	/* ------------------------------ Stats ------------------------------ */
	.stats {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
		gap: 16px;
		padding-top: 8px;
		padding-bottom: 40px;
	}
	.stat {
		display: flex;
		flex-direction: column;
		gap: 4px;
		border-left: 2px solid var(--rule);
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
		margin: 0 0 28px;
	}
	h3 {
		font-size: var(--text-lg);
		font-weight: 600;
		margin: 0 0 8px;
	}

	/* ------------------------- How it works rows ------------------------- */
	.step {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: 40px;
		align-items: center;
		padding: 28px 0;
	}
	.step + .step,
	:global(.reveal + .reveal) .step {
		border-top: 1px solid var(--rule);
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
	@media (max-width: 820px) {
		.step {
			grid-template-columns: 1fr;
			gap: 16px;
			padding: 24px 0;
		}
		.step.flip-order .step-copy {
			order: 1;
		}
		.step.flip-order .step-visual {
			order: 2;
		}
	}

	/* ----------------------------- Features ----------------------------- */
	.features {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 16px;
	}
	.features > :global(.reveal) {
		display: flex;
	}
	.feature {
		padding: 16px;
		width: 100%;
		display: flex;
		flex-direction: column;
		transition:
			border-color 0.15s ease,
			transform 0.15s ease;
	}
	.feature:hover {
		border-color: var(--accent);
		transform: translateY(-2px);
	}
	@media (prefers-reduced-motion: reduce) {
		.feature,
		.feature:hover {
			transform: none;
			transition: none;
		}
	}
	/* Micro-vignettes: the product's own language in miniature, never icons. */
	.vignette {
		display: flex;
		align-items: center;
		gap: 6px;
		min-height: 40px;
		padding: 6px 10px;
		margin-bottom: 12px;
		background: var(--bg-inset);
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		font-family: var(--font-mono);
		font-size: var(--text-xs);
		color: var(--ink);
		white-space: nowrap;
		overflow: hidden;
	}
	.vchip {
		display: inline-flex;
		align-items: center;
		gap: 5px;
		padding: 2px 6px;
		background: var(--bg);
		border: 1px solid var(--rule);
		border-radius: var(--radius);
	}
	.vdot {
		flex: none;
		width: 5px;
		height: 5px;
		border-radius: 1px;
	}
	.vlines {
		display: flex;
		flex-direction: column;
		gap: 3px;
		min-width: 0;
	}
	.vline {
		display: flex;
		align-items: baseline;
		gap: 8px;
	}
	.vpath {
		min-width: 7ch;
	}
	.vname {
		min-width: 17ch;
	}
	/* Receded by colour, not opacity: it must keep AA contrast. */
	.vfaded,
	.vfaded .vname {
		color: var(--ink-2);
	}
	.varrow {
		color: var(--ink-2);
	}
	.v-allow {
		color: var(--accent);
	}
	.v-block {
		color: var(--block);
	}
	.vtimeline {
		display: flex;
		align-items: center;
		gap: 8px;
		width: 100%;
	}
	.vrule {
		flex: 1;
		min-width: 20px;
		height: 1px;
		background: var(--rule);
	}
	.vghost {
		padding: 4px 8px;
		border: 1px dashed var(--ink-2);
		border-radius: var(--radius);
		color: var(--ink-2);
	}
	.vafter {
		color: var(--ink-2);
	}
	.feature h3 {
		font-size: var(--text-md);
		margin-bottom: 6px;
	}
	.feature .body {
		font-size: var(--text-sm);
		color: var(--ink-2);
		margin: 0;
		flex: 1;
	}
	.feature .fact {
		font-size: var(--text-xs);
		color: var(--ink-2);
		margin: 14px 0 0;
		padding-top: 10px;
		border-top: 1px solid var(--rule);
	}
	@media (max-width: 900px) {
		.features {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}
	}

	/* ------------------------- Full-width bands ------------------------- */
	.band {
		border-top: 1px solid var(--rule);
		border-bottom: 1px solid var(--rule);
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
	.stat-line b {
		font-weight: 600;
		color: var(--ink);
	}
	.bots-cta .btn {
		text-decoration: none;
	}
	.bots-caption {
		margin-top: 14px;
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
		border: 1px solid var(--rule);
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
	@media (prefers-reduced-motion: reduce) {
		.tier,
		.tier:hover {
			transform: none;
			transition: none;
		}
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
		border-top: 1px solid var(--rule);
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
	@media (max-width: 900px) {
		.tiers {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}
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
		border: 1px solid var(--rule);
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
	@media (prefers-reduced-motion: reduce) {
		.marker {
			transition: none;
		}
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
		border: 1px dashed var(--rule);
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
</style>
