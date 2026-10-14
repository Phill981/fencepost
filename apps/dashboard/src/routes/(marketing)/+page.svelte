<script lang="ts">
	import CountUp from '$lib/marketing/CountUp.svelte';
	import GlobeHero from '$lib/marketing/GlobeHero.svelte';
	import PolicyFlip from '$lib/marketing/PolicyFlip.svelte';
	import Reveal from '$lib/marketing/Reveal.svelte';
	import VerdictFeed from '$lib/marketing/VerdictFeed.svelte';
	import VerdictStrip from '$lib/marketing/VerdictStrip.svelte';
	import { FAMILIES } from '$lib/marketing/bots-data';
	import { FAQ } from '$lib/marketing/pricing';
	import { highlight } from '$lib/utils/highlight';

	const SNIPPET = `import { fencepost } from "@fencepost/next";
export default fencepost({ key: process.env.FENCEPOST_KEY, mode: "monitor" });`;

	// Every number here is true of the product, never a usage or customer stat.
	const STATS = [
		{ value: FAMILIES.length, suffix: '', label: 'crawler families in the operator table' },
		{ value: 5, suffix: '', label: 'verdict actions: allow, monitor, limit, challenge, block' },
		{ value: 15, suffix: ' ms', prefix: 'p99 < ', label: 'decision time on the fast path' },
		{ value: 25, suffix: ' ms', label: 'hard timeout — then the request is allowed through' }
	];

	const FEATURES = [
		{
			title: 'Every crawler by name',
			body: 'GPTBot, ClaudeBot, Bytespider and the long tail behind them, identified per request and verified against the operator where verification exists.'
		},
		{
			title: 'Per-route policy in code, decided in a dashboard',
			body: 'Route rules ship with your app. Which action each rule takes — allow, limit, block — is flipped in the dashboard without a redeploy.'
		},
		{
			title: 'Verified search engines always allowed',
			body: 'Googlebot and friends are verified by reverse DNS and always pass, whatever your other rules say. Your SEO is not an experiment.'
		},
		{
			title: 'Fail-open by design',
			body: 'No verdict in time means the request goes through. Your site never goes down because of us.'
		},
		{
			title: 'Monitor first, enforce when sure',
			body: 'Every rule starts in monitor mode and records what it would have done. You enforce with evidence, not guesses.'
		},
		{
			title: 'EU-hosted, GDPR-clean',
			body: 'Processing in the EU. IPs truncated before storage, 30-day raw retention. Metadata only — never request bodies.'
		}
	];

	const TEASER_BOTS = FAMILIES.slice(0, 8).map((f) => f.name);

	// Two items on home; the rest live on the pricing page.
	const HOME_FAQ = FAQ.filter((f) => f.q.includes('down') || f.q.includes('proxy'));
</script>

<svelte:head>
	<title>Fencepost — Know what's crawling you. Then decide.</title>
	<meta
		name="description"
		content="One middleware install shows you every AI crawler on your site, by name. Monitor first, then block, limit or challenge per route. No DNS change, no enterprise contract."
	/>
</svelte:head>

<main>
	<!-- ============================== Hero ============================== -->
	<section class="hero wrap">
		<div class="hero-copy">
			<h1>Know what's crawling you. Then&nbsp;decide.</h1>
			<p class="sub">
				One middleware install. Every AI crawler, by name. No DNS change, no enterprise contract.
			</p>
			<div class="ctas">
				<a class="btn btn-primary btn-lg" href="/overview">Open the dashboard</a>
				<a class="btn btn-lg" href="/pricing">See pricing</a>
			</div>
		</div>
		<div class="hero-globe">
			<GlobeHero />
		</div>
	</section>

	<!-- ============================ True numbers ============================ -->
	<section class="stats wrap" aria-label="Product facts">
		{#each STATS as stat (stat.label)}
			<Reveal>
				<div class="stat">
					<span class="stat-n"
						><CountUp value={stat.value} prefix={stat.prefix ?? ''} suffix={stat.suffix} /></span
					>
					<span class="stat-label muted">{stat.label}</span>
				</div>
			</Reveal>
		{/each}
	</section>

	<VerdictStrip />

	<!-- ========================== How it works ========================== -->
	<section id="how" class="section wrap">
		<h2>How it works</h2>

		<Reveal>
			<div class="step">
				<div class="step-copy">
					<span class="step-n mono">1</span>
					<h3>Install in minutes</h3>
					<p>
						One package, two lines, shipped with your next deploy. The SDK classifies every request
						locally against the fast-path table — no DNS change, nothing in front of your origin,
						nothing new in your critical path.
					</p>
				</div>
				<div class="step-visual">
					<div class="code panel">
						<!-- eslint-disable-next-line svelte/no-at-html-tags -- static snippet, highlighter escapes all input -->
						<pre>{@html highlight(SNIPPET, 'ts')}</pre>
					</div>
				</div>
			</div>
		</Reveal>

		<Reveal>
			<div class="step flip-order">
				<div class="step-copy">
					<span class="step-n mono">2</span>
					<h3>Blocking from the first request</h3>
					<p>
						The versioned operator table identifies GPTBot, ClaudeBot, Bytespider and {FAMILIES.length -
							3} other families on their very first request — and the default policy can block known AI
						training crawlers from day one. Verified search engines always pass.
					</p>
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
					<h3>Tune the long tail with evidence</h3>
					<p>
						For the unverified rest — headless browsers, HTTP libraries, the odd unknown UA —
						monitor mode records what every rule would have done. When the log looks right, flip a
						route from monitor to enforce in the dashboard. No redeploy.
					</p>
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
		<h2>What you get</h2>
		<div class="features">
			{#each FEATURES as f, i (f.title)}
				<Reveal delay={(i % 3) * 70}>
					<article class="panel feature">
						<h3>{f.title}</h3>
						<p>{f.body}</p>
					</article>
				</Reveal>
			{/each}
		</div>
	</section>

	<!-- ========================== Bots teaser ========================== -->
	<section class="band">
		<div class="wrap">
			<h2>Who shows up</h2>
			<p class="bot-teaser mono">
				{TEASER_BOTS.join(' · ')} ·
				<a href="/crawlers">all {FAMILIES.length} families &rarr;</a>
			</p>
			<p class="muted">The operator table is versioned, refreshed daily, and open source.</p>
		</div>
	</section>

	<!-- ========================= Pricing teaser ========================= -->
	<section class="section wrap">
		<h2>Pricing</h2>
		<Reveal>
			<div class="panel price-teaser">
				<p>Free monitors one site and blocks known AI crawlers — no card, no time limit.</p>
				<p>
					Paid tiers from <span class="mono">€19/mo</span> add sites, every action, alerts and
					longer retention; most teams land on Growth at <span class="mono">€79/mo</span>.
				</p>
				<p>Overage is metered at €1 per 100k decisions, under a spend cap you set.</p>
				<a class="btn" href="/pricing">Full pricing &rarr;</a>
			</div>
		</Reveal>
	</section>

	<!-- ======================= Honest positioning ======================= -->
	<section class="band">
		<div class="wrap">
			<p class="honest">
				Fencepost raises the cost of scraping and shows you who pays it. It is not a wall, a WAF, or
				DDoS protection.
			</p>
		</div>
	</section>

	<!-- =============================== FAQ =============================== -->
	<section class="section wrap faq">
		<h2>Questions</h2>
		{#each HOME_FAQ as item (item.q)}
			<details>
				<summary>{item.q}</summary>
				<p>{item.a}</p>
			</details>
		{/each}
		<p class="faq-more"><a href="/pricing#faq">All questions &rarr;</a></p>
	</section>
</main>

<style>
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
		grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
		gap: 12px;
	}
	.feature {
		padding: 16px;
		height: 100%;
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
	.feature h3 {
		font-size: var(--text-md);
		margin-bottom: 6px;
	}
	.feature p {
		font-size: var(--text-sm);
		color: var(--ink-2);
		margin: 0;
	}
	@media (max-width: 400px) {
		.features {
			grid-template-columns: 1fr;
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
	.bot-teaser {
		font-size: var(--text-sm);
		margin: 0 0 10px;
		line-height: 1.9;
	}
	.band .muted {
		margin: 0;
	}
	.honest {
		max-width: 56ch;
		margin: 0 auto;
		text-align: center;
		font-size: var(--text-md);
		color: var(--ink-2);
	}

	/* --------------------------- Pricing teaser --------------------------- */
	.price-teaser {
		padding: 20px;
		max-width: 640px;
	}
	.price-teaser p {
		font-size: var(--text-md);
		margin: 0 0 10px;
	}
	.price-teaser .btn {
		margin-top: 6px;
		text-decoration: none;
	}

	/* ------------------------------- FAQ ------------------------------- */
	.faq {
		max-width: 720px;
	}
	.faq details {
		border-bottom: 1px solid var(--rule);
	}
	.faq summary {
		padding: 14px 0;
		font-weight: 500;
		font-size: var(--text-md);
		cursor: pointer;
	}
	.faq details p {
		padding: 0 0 16px;
		margin: 0;
		font-size: var(--text-sm);
		color: var(--ink-2);
		max-width: 62ch;
	}
	.faq-more {
		margin: 16px 0 0;
		font-size: var(--text-sm);
	}
</style>
