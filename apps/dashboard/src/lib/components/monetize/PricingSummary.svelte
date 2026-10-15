<script lang="ts">
	/** Where the policy charges and at what price, with a shortcut to edit it. */
	import { fmtPrice, ruleLabel, type Pricing } from '$lib/api/monetize';
	import { GROUP_LABELS } from '$lib/types';

	let { pricing }: { pricing: Pricing } = $props();
</script>

<section class="pricing panel" aria-labelledby="ppc-pricing">
	<div class="head">
		<h2 id="ppc-pricing">Pricing</h2>
		<a href="/policies" class="btn" style="text-decoration: none;">Edit in Policies</a>
	</div>
	{#if !pricing.enabled}
		<p class="muted">
			No rule charges yet. In Policies, set an AI group (or a route) to
			<span class="mono">charge</span> and give it a price per request.
		</p>
	{:else}
		<dl class="facts">
			<div>
				<dt>Default price</dt>
				<dd class="mono">{fmtPrice(pricing.defaultPriceUsd)} / request</dd>
			</div>
			<div>
				<dt>Unverified traffic gets</dt>
				<dd class="mono">{pricing.fallback}</dd>
			</div>
		</dl>
		<table class="data">
			<thead>
				<tr><th>Rule</th><th class="num">Price</th><th>Mode</th></tr>
			</thead>
			<tbody>
				{#each pricing.rules as r (r.scope + r.target + (r.group ?? ''))}
					<tr>
						<td>{ruleLabel(r, GROUP_LABELS)}</td>
						<td class="num mono">{fmtPrice(r.priceUsd)}</td>
						<td class="mono">
							{r.mode}{#if r.mode === 'monitor'}&nbsp;<em class="would-have">would charge</em>{/if}
						</td>
					</tr>
				{/each}
			</tbody>
		</table>
	{/if}
</section>

<style>
	.pricing {
		padding: var(--gutter);
	}
	.head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--gutter);
		margin-bottom: 8px;
	}
	.facts {
		display: flex;
		flex-wrap: wrap;
		gap: 24px;
		margin: 0 0 12px;
	}
	dt {
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	dd {
		margin: 0;
	}
	.num {
		text-align: right;
	}
	p {
		font-size: var(--text-sm);
	}
</style>
