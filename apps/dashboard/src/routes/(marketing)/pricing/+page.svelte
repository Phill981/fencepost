<script lang="ts">
	import { appHref } from '$lib/hosts';
	import { onMount } from 'svelte';
	import { auth, hasControlPlane } from '$lib/api/auth';
	import Reveal from '$lib/marketing/Reveal.svelte';
	import {
		commissionNote,
		comparison,
		faq,
		overageNote,
		tiers,
		trialNote
	} from '$lib/marketing/pricing';
	import { planAllows } from '$lib/plans';
	import { planHref } from '$lib/onboarding/plan';
	import { t } from '$lib/i18n';

	/* A visitor's button leads to sign-up with the plan; someone already signed
	   in goes straight to Billing, which opens that plan's checkout. Until the
	   session check answers (or without a control plane) the links are the
	   visitor's, so nothing is ever blocked on it. A visitor must not see a 401
	   in the console, hence the cookie probe before /auth/me. */
	let signedIn = $state(false);
	onMount(async () => {
		if (!hasControlPlane()) return;
		try {
			const config = await auth.config();
			if (config.open_dashboard || !(await auth.hasSession())) return;
			signedIn = (await auth.me()) !== null;
		} catch {
			signedIn = false;
		}
	});
</script>

<svelte:head>
	<title>{t('pricing.title')}</title>
	<meta name="description" content={t('pricing.description')} />
</svelte:head>

<main class="wrap" id="main" tabindex="-1">
	<header class="head glow-bg">
		<h1>{t('pricing.h1')}</h1>
		<p class="sub">{t('pricing.sub')}</p>
	</header>

	<section class="tiers" aria-label={t('pricing.plans')}>
		{#each tiers() as tier, i (tier.name)}
			<Reveal delay={i * 60}>
				<article class="panel tier" class:tier-highlight={tier.highlight}>
					{#if tier.highlight}
						<span class="most-teams">{t('home.mostTeams')}</span>
					{/if}
					<h2>{tier.name}</h2>
					<p class="price">
						<span class="amount">{tier.price}</span>{#if tier.period}<span class="muted"
								>{tier.period}</span
							>{/if}
					</p>
					<p class="audience muted">{tier.audience}</p>
					<ul>
						{#each tier.features as feat (feat)}
							<li>{feat}</li>
						{/each}
					</ul>
					{#if planAllows(tier.id, 'pay_per_crawl')}
						<p class="commission muted" data-testid="commission">{commissionNote()}</p>
					{/if}
					<a
						class="btn tier-cta"
						class:btn-primary={tier.highlight}
						href={appHref(planHref(tier.id, signedIn))}
						data-plan={tier.id}>{signedIn ? tier.ctaSignedIn : tier.cta}</a
					>
				</article>
			</Reveal>
		{/each}
	</section>

	<p class="muted note" data-testid="overage-note">{overageNote()}</p>
	<p class="muted note">{trialNote()} {t('plan.requestsNote')}</p>

	<section class="compare" aria-labelledby="compare-title">
		<h2 id="compare-title">{t('pricing.everything')}</h2>
		<div class="table-scroll" role="region" aria-label={t('pricing.compare')} tabindex="0">
			<table class="data">
				<thead>
					<tr>
						<th>{t('pricing.feature')}</th>
						{#each tiers() as tier (tier.name)}
							<th class:hl={tier.highlight}>{tier.name}</th>
						{/each}
					</tr>
				</thead>
				<tbody>
					{#each comparison() as row (row.label)}
						<tr>
							<td>{row.label}</td>
							{#each row.values as value, i (i)}
								<td
									class="mono"
									class:hl={tiers()[i].highlight}
									class:yes={value === '✓'}
									class:no={value === '—'}
									>{#if value === '✓'}<span aria-hidden="true">✓</span><span class="sr-only"
											>{t('pricing.yes')}</span
										>{:else if value === '—'}<span aria-hidden="true">—</span><span class="sr-only"
											>{t('pricing.no')}</span
										>{:else}{value}{/if}</td
								>
							{/each}
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>

	<section id="faq" class="faq" aria-labelledby="faq-title">
		<h2 id="faq-title">{t('home.questions')}</h2>
		{#each faq() as item (item.id)}
			<details class="faq-card">
				<summary>
					<span>{item.q}</span>
					<span class="marker" aria-hidden="true">+</span>
				</summary>
				<p>{item.a}</p>
			</details>
		{/each}
	</section>

	<section class="cta-band panel">
		<p>{t('pricing.cta')}</p>
		<a class="btn btn-primary btn-lg" href={appHref(signedIn ? '/overview' : '/signup')}
			>{signedIn ? t('home.openDashboard') : t('auth.createAccount')}</a
		>
	</section>
</main>

<style>
	.audience {
		margin: -4px 0 12px;
		font-size: var(--text-sm);
	}
	.commission {
		margin: 12px 0 0;
		font-size: var(--text-xs);
		line-height: 1.45;
	}
	.compare :global(table.data td) {
		white-space: normal;
	}
	.wrap {
		max-width: 1120px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
	}

	.head {
		padding: 88px 0 48px;
		text-align: center;
	}
	.head::before {
		inset: -40px -200px 0;
	}
	h1 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.1;
		margin: 0 0 14px;
	}
	.sub {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 56ch;
		margin: 0 auto;
	}

	/* ------------------------------ Tiers ------------------------------ */
	.tiers {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 20px;
		align-items: stretch;
		padding-top: 12px;
	}
	.tiers > :global(.reveal) {
		display: flex;
	}
	.tier {
		position: relative;
		display: flex;
		flex-direction: column;
		width: 100%;
		padding: 28px 24px 24px;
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
	.tier-highlight,
	.tier-highlight:hover {
		border-color: var(--accent-text);
		box-shadow:
			0 0 0 3px var(--accent-tint),
			var(--shadow-md);
	}
	.tier-highlight {
		transform: translateY(-6px);
	}
	.tier-highlight:hover {
		transform: translateY(-9px);
	}
	.most-teams {
		position: absolute;
		top: 0;
		left: 50%;
		transform: translate(-50%, -50%);
		padding: 4px 12px;
		font-size: var(--text-xs);
		font-weight: 600;
		color: var(--on-accent);
		background: var(--accent);
		border-radius: var(--radius-pill);
		box-shadow: var(--shadow-sm);
		white-space: nowrap;
	}
	.tier h2 {
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--ink-2);
		margin: 0;
	}
	.price {
		margin: 10px 0 18px;
		display: flex;
		align-items: baseline;
		gap: 4px;
	}
	.amount {
		font-size: 34px;
		font-weight: 600;
		letter-spacing: -0.03em;
		line-height: 1;
	}
	.price .muted {
		font-size: var(--text-sm);
	}
	.tier ul {
		list-style: none;
		margin: 0 0 22px;
		padding: 16px 0 0;
		border-top: 1px solid var(--border);
		flex: 1;
		display: flex;
		flex-direction: column;
		gap: 9px;
	}
	.tier li {
		position: relative;
		font-size: var(--text-sm);
		line-height: 1.45;
		color: var(--ink);
		padding-left: 22px;
	}
	.tier li::before {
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
	.tier-cta {
		justify-content: center;
		height: 38px;
	}
	.note {
		margin: 20px 0 0;
		font-size: var(--text-sm);
		text-align: center;
	}

	/* ---------------------------- Comparison ---------------------------- */
	.compare {
		padding: 96px 0 0;
	}
	.compare h2,
	.faq h2 {
		font-size: var(--text-2xl);
		font-weight: 600;
		letter-spacing: -0.02em;
		margin: 0 0 24px;
	}
	.table-scroll {
		overflow: auto;
		max-height: 70vh;
		border: 1px solid var(--border);
		border-radius: var(--radius-lg);
		background: var(--surface);
		box-shadow: var(--shadow-sm);
	}
	.table-scroll :global(table.data th),
	.table-scroll :global(table.data td) {
		padding: 12px 18px;
	}
	.table-scroll :global(table.data thead th) {
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--ink);
		box-shadow: 0 1px 0 var(--border);
		border-bottom: none;
	}
	table.data td:first-child {
		color: var(--ink-2);
		font-family: var(--font-ui);
	}
	table.data tbody tr:nth-child(even) td {
		background: var(--surface-2);
	}
	td.hl,
	th.hl {
		background: var(--accent-tint) !important;
	}
	th.hl {
		color: var(--accent) !important;
	}
	td.yes {
		color: var(--accent);
		font-weight: 600;
	}
	td.no {
		color: var(--ink-2);
	}

	/* ------------------------------- FAQ ------------------------------- */
	.faq {
		padding: 96px 0 0;
		max-width: 760px;
		scroll-margin-top: 72px;
	}
	.faq-card {
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius-lg);
		box-shadow: var(--shadow-sm);
		margin-bottom: 12px;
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
	.faq summary {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		padding: 18px 20px;
		font-weight: 500;
		font-size: var(--text-md);
		cursor: pointer;
		list-style: none;
		border-radius: var(--radius-lg);
	}
	.faq summary::-webkit-details-marker {
		display: none;
	}
	.faq summary::marker {
		content: '';
	}
	.marker {
		flex: none;
		width: 26px;
		height: 26px;
		display: inline-grid;
		place-items: center;
		border-radius: 50%;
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
	.faq details p {
		padding: 0 20px 20px;
		margin: 0;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
		max-width: 62ch;
	}

	/* ----------------------------- CTA band ----------------------------- */
	.cta-band {
		position: relative;
		overflow: hidden;
		margin: 96px 0 96px;
		padding: 40px 44px;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 24px;
		flex-wrap: wrap;
		border-radius: var(--radius-xl);
	}
	.cta-band::before {
		content: '';
		position: absolute;
		inset: 0;
		pointer-events: none;
		background:
			radial-gradient(40% 90% at 0% 50%, var(--glow-accent), transparent 70%),
			radial-gradient(30% 80% at 100% 50%, var(--glow-warm), transparent 70%);
	}
	.cta-band p {
		position: relative;
		margin: 0;
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.015em;
		line-height: 1.3;
		max-width: 40ch;
	}
	.cta-band .btn {
		position: relative;
	}
</style>
