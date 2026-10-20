<script lang="ts">
	import { onMount } from 'svelte';
	import { auth, hasControlPlane } from '$lib/api/auth';
	import Reveal from '$lib/marketing/Reveal.svelte';
	import { comparison, faq, overageNote, tiers } from '$lib/marketing/pricing';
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
	<header class="head">
		<h1>{t('pricing.h1')}</h1>
		<p class="sub">{t('pricing.sub')}</p>
	</header>

	<section class="tiers" aria-label={t('pricing.plans')}>
		{#each tiers() as tier, i (tier.name)}
			<Reveal delay={i * 60}>
				<article class="panel tier" class:tier-highlight={tier.highlight}>
					{#if tier.highlight}
						<span class="most-teams mono">{t('home.mostTeams')}</span>
					{/if}
					<h2>{tier.name}</h2>
					<p class="price">
						<span class="mono amount">{tier.price}</span>{#if tier.period}<span class="muted"
								>{tier.period}</span
							>{/if}
					</p>
					<ul>
						{#each tier.features as feat (feat)}
							<li>{feat}</li>
						{/each}
					</ul>
					<a
						class="btn tier-cta"
						class:btn-primary={tier.highlight}
						href={planHref(tier.id, signedIn)}
						data-plan={tier.id}>{signedIn ? tier.ctaSignedIn : tier.cta}</a
					>
				</article>
			</Reveal>
		{/each}
	</section>

	<p class="muted note">{overageNote()}</p>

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
			<details>
				<summary>{item.q}</summary>
				<p>{item.a}</p>
			</details>
		{/each}
	</section>

	<section class="cta-band panel">
		<p>{t('pricing.cta')}</p>
		<a class="btn btn-primary" href={signedIn ? '/overview' : '/signup'}
			>{signedIn ? t('home.openDashboard') : t('auth.createAccount')}</a
		>
	</section>
</main>

<style>
	.compare :global(table.data td) {
		white-space: normal;
	}
	.wrap {
		max-width: 1040px;
		margin: 0 auto;
		padding-left: var(--gutter);
		padding-right: var(--gutter);
	}

	.head {
		padding: 48px 0 32px;
	}
	h1 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.01em;
		margin: 0 0 10px;
	}
	.sub {
		font-size: var(--text-md);
		color: var(--ink-2);
		max-width: 60ch;
		margin: 0;
	}

	/* ------------------------------ Tiers ------------------------------ */
	.tiers {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
		gap: 12px;
		align-items: stretch;
	}
	@media (max-width: 400px) {
		.tiers {
			grid-template-columns: 1fr;
		}
	}
	.tier {
		position: relative;
		display: flex;
		flex-direction: column;
		height: 100%;
		padding: 20px 16px 16px;
		transition: border-color 0.15s ease;
	}
	.tier:hover {
		border-color: var(--ink-2);
	}
	.tier-highlight,
	.tier-highlight:hover {
		border-color: var(--accent);
	}
	.most-teams {
		position: absolute;
		top: -9px;
		left: 12px;
		padding: 0 6px;
		font-size: var(--text-xs);
		color: var(--accent);
		background: var(--bg);
		border: 1px solid var(--accent);
		border-radius: var(--radius);
	}
	.tier h2 {
		font-size: var(--text-md);
		font-weight: 600;
		margin: 0;
	}
	.price {
		margin: 2px 0 12px;
	}
	.amount {
		font-size: var(--text-xl);
		font-weight: 600;
	}
	.price .muted {
		font-size: var(--text-sm);
	}
	.tier ul {
		list-style: none;
		margin: 0 0 16px;
		padding: 0;
		flex: 1;
	}
	.tier li {
		font-size: var(--text-sm);
		color: var(--ink-2);
		padding: 4px 0;
		border-bottom: 1px solid var(--border);
	}
	.tier li:last-child {
		border-bottom: none;
	}
	.tier-cta {
		justify-content: center;
		text-decoration: none;
	}
	.note {
		margin: 16px 0 0;
		font-size: var(--text-sm);
	}

	/* ---------------------------- Comparison ---------------------------- */
	.compare {
		padding: 56px 0 0;
	}
	.compare h2,
	.faq h2 {
		font-size: var(--text-lg);
		font-weight: 600;
		margin: 0 0 20px;
	}
	.table-scroll {
		overflow-x: auto;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--bg-inset);
	}
	table.data td:first-child {
		color: var(--ink-2);
		font-family: var(--font-ui);
	}
	td.hl,
	th.hl {
		background: var(--bg-panel);
	}
	td.yes {
		color: var(--accent);
	}
	td.no {
		color: var(--ink-2);
	}

	/* ------------------------------- FAQ ------------------------------- */
	.faq {
		padding: 56px 0 0;
		max-width: 720px;
		scroll-margin-top: 64px;
	}
	.faq details {
		border-bottom: 1px solid var(--border);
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

	/* ----------------------------- CTA band ----------------------------- */
	.cta-band {
		margin-top: 56px;
		padding: 24px 20px;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 16px;
		flex-wrap: wrap;
	}
	.cta-band p {
		margin: 0;
		font-size: var(--text-md);
		max-width: 52ch;
	}
	.cta-band .btn {
		text-decoration: none;
	}
</style>
