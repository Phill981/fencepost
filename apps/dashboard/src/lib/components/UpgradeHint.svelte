<script lang="ts">
	import { siteLink } from '$lib/marketing/lang';
	/* "X is part of the Y plan" with a link into Billing that opens Y's
	   checkout, and one to the comparison. Renders nothing while the plan is
	   unknown or the feature is available ($lib/plans/store.svelte.ts). Pass
	   `required` to show it for a server 402 regardless of the loaded plan. */
	import { t, type MessageKey } from '$lib/i18n';
	import { upgradeHref, type FeatureKey, type PlanId } from '$lib/plans';
	import { lockedFor, planState } from '$lib/plans/store.svelte';

	let {
		feature,
		required = null,
		text = null,
		compact = false
	}: {
		feature: FeatureKey;
		required?: PlanId | null;
		/** Replaces the generic "X is part of the Y plan." line. */
		text?: string | null;
		compact?: boolean;
	} = $props();

	const plan = $derived(required ?? lockedFor(feature));
	const name = (id: PlanId) => t(`plan.name.${id}` as MessageKey);
</script>

{#if plan}
	<div
		class="upgrade panel-inset"
		class:compact
		role="note"
		data-testid="upgrade-hint"
		data-feature={feature}
	>
		<p>
			<strong
				>{text ??
					t('plan.locked', {
						feature: t(`plan.feature.${feature}` as MessageKey),
						plan: name(plan)
					})}</strong
			>
			{#if planState.view}
				{t('plan.lockedCurrent', { current: name(planState.view.planId) })}
			{/if}
		</p>
		<p class="actions">
			<a class="btn btn-primary" href={upgradeHref(plan)}
				>{t('plan.upgradeTo', { plan: name(plan) })}</a
			>
			<a href={siteLink('/pricing')} target="_blank" rel="noopener">{t('plan.comparePlans')}</a>
		</p>
	</div>
{/if}

<style>
	.upgrade {
		padding: 12px 14px;
		border-left: 3px solid var(--accent-text);
		display: flex;
		flex-direction: column;
		gap: 8px;
		font-size: var(--text-sm);
	}
	.upgrade p {
		margin: 0;
	}
	.actions {
		display: flex;
		gap: 14px;
		align-items: center;
	}
	.compact {
		flex-direction: row;
		align-items: center;
		justify-content: space-between;
	}
</style>
