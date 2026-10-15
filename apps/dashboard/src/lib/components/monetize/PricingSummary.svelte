<script lang="ts">
	/** Where the policy charges and at what price, with a shortcut to edit it. */
	import { fmtPrice, ruleLabel, type Pricing } from '$lib/api/monetize';
	import { ACTION_LABELS, GROUP_LABELS } from '$lib/types';
	import { t } from '$lib/i18n';

	let { pricing }: { pricing: Pricing } = $props();
</script>

<section class="pricing panel" aria-labelledby="ppc-pricing">
	<div class="head">
		<h2 id="ppc-pricing">{t('ppc.pricing')}</h2>
		<a href="/policies" class="btn" style="text-decoration: none;">{t('ppc.editInPolicies')}</a>
	</div>
	{#if !pricing.enabled}
		<p class="muted">
			{t('ppc.noRule1')}
			<span class="mono">charge</span>
			{t('ppc.noRule2')}
		</p>
	{:else}
		<dl class="facts">
			<div>
				<dt>{t('ppc.defaultPrice')}</dt>
				<dd class="mono">{t('ppc.perRequest', { price: fmtPrice(pricing.defaultPriceUsd) })}</dd>
			</div>
			<div>
				<dt>{t('ppc.fallback')}</dt>
				<dd class="mono">{ACTION_LABELS[pricing.fallback] ?? pricing.fallback}</dd>
			</div>
		</dl>
		<table class="data">
			<thead>
				<tr>
					<th>{t('ppc.rule')}</th>
					<th class="num">{t('ppc.price')}</th>
					<th>{t('ppc.mode')}</th>
				</tr>
			</thead>
			<tbody>
				{#each pricing.rules as r (r.scope + r.target + (r.group ?? ''))}
					<tr>
						<td>{ruleLabel(r, GROUP_LABELS)}</td>
						<td class="num mono">{fmtPrice(r.priceUsd)}</td>
						<td class="mono">
							{t(`policies.mode.${r.mode}`)}{#if r.mode === 'monitor'}&nbsp;<em class="would-have"
									>{t('ppc.wouldCharge')}</em
								>{/if}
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
