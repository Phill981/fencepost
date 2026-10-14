<script lang="ts">
	import Reveal from '$lib/marketing/Reveal.svelte';
	import { COMPARISON, FAQ, OVERAGE_NOTE, TIERS } from '$lib/marketing/pricing';
</script>

<svelte:head>
	<title>Pricing — Fencepost</title>
	<meta
		name="description"
		content="Fencepost pricing: free monitoring and known-crawler blocking, paid tiers from €19/mo. Metered overage with a spend cap you set, 14-day Growth trial, no card."
	/>
</svelte:head>

<main class="wrap">
	<header class="head">
		<h1>Pricing</h1>
		<p class="sub">
			Decisions are what you pay for — one classified request is one decision. Every tier includes
			the full operator table and fail-open middleware.
		</p>
	</header>

	<section class="tiers" aria-label="Plans">
		{#each TIERS as tier, i (tier.name)}
			<Reveal delay={i * 60}>
				<article class="panel tier" class:tier-highlight={tier.highlight}>
					{#if tier.highlight}
						<span class="most-teams mono">Most teams</span>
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
					<a class="btn tier-cta" class:btn-primary={tier.highlight} href="/overview">{tier.cta}</a>
				</article>
			</Reveal>
		{/each}
	</section>

	<p class="muted note">{OVERAGE_NOTE}</p>

	<section class="compare" aria-label="Feature comparison">
		<h2>Everything, by tier</h2>
		<div class="table-scroll">
			<table class="data">
				<thead>
					<tr>
						<th>Feature</th>
						{#each TIERS as tier (tier.name)}
							<th class:hl={tier.highlight}>{tier.name}</th>
						{/each}
					</tr>
				</thead>
				<tbody>
					{#each COMPARISON as row (row.label)}
						<tr>
							<td>{row.label}</td>
							{#each row.values as value, i (i)}
								<td
									class="mono"
									class:hl={TIERS[i].highlight}
									class:yes={value === '✓'}
									class:no={value === '—'}>{value}</td
								>
							{/each}
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>

	<section id="faq" class="faq" aria-label="Frequently asked questions">
		<h2>Questions</h2>
		{#each FAQ as item (item.q)}
			<details>
				<summary>{item.q}</summary>
				<p>{item.a}</p>
			</details>
		{/each}
	</section>

	<section class="cta-band panel">
		<p>Start in monitor mode on the free tier — see your own traffic before you decide anything.</p>
		<a class="btn btn-primary" href="/overview">Open the dashboard</a>
	</section>
</main>

<style>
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
		border-bottom: 1px solid var(--rule);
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
		border: 1px solid var(--rule);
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
