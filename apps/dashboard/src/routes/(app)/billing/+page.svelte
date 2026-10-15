<script lang="ts">
	import { afterNavigate, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import {
		UNAVAILABLE,
		banners,
		fetchBilling,
		fmtDay,
		fmtEur,
		openPortal,
		planAction,
		projectMonth,
		returnStatus,
		saveSpendCap,
		startCheckout,
		trialCountdown,
		usagePct
	} from '$lib/api/billing';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import type { BillingInfo, PlanOption } from '$lib/types';
	import { fmtNum } from '$lib/utils/format';

	let billing = $state<BillingInfo | null>(null);
	let failed = $state(false);
	let busy = $state<string | null>(null);
	let actionError = $state<string | null>(null);
	let capInput = $state('');
	let confirmingCap = $state(false);
	let capError = $state<string | null>(null);

	// Read the Checkout/portal return status once, then drop it from the URL
	// so a reload does not show the banner again.
	const status = returnStatus(page.url.search);
	// After the router is ready: during init it throws on a full page load.
	afterNavigate(() => {
		if (status && page.url.search) replaceState('/billing', {});
	});

	function capText(cents: number | null): string {
		return cents === null ? '' : String(cents / 100);
	}

	$effect(() => {
		fetchBilling().then((b) => {
			billing = b;
			failed = b === null;
			if (b) capInput = capText(b.spendCapCents);
		});
	});

	const now = new Date();
	const pct = $derived(billing ? usagePct(billing) : 0);
	const trial = $derived(billing ? trialCountdown(billing.trialEndsAt, now) : null);
	const projection = $derived(billing ? projectMonth(billing, now) : null);
	const shown = $derived(billing ? banners(billing, status, now) : []);
	const capCents = $derived(capInput.trim() === '' ? null : Math.round(Number(capInput) * 100));
	const capValid = $derived(capCents === null || (Number.isFinite(capCents) && capCents >= 0));
	const capChanged = $derived(billing !== null && capCents !== billing.spendCapCents);

	async function go(key: string, url: () => Promise<string>) {
		busy = key;
		actionError = null;
		try {
			window.location.assign(await url());
		} catch (e) {
			actionError = e instanceof Error ? e.message : String(e);
			busy = null;
		}
	}

	function choose(plan: PlanOption) {
		if (!billing) return;
		const action = planAction(billing, plan);
		if (action.kind === 'checkout') go(plan.id, () => startCheckout(plan.id));
		else if (action.kind === 'portal')
			go(plan.id, () => openPortal(plan.id === 'free' ? undefined : plan.id));
	}

	async function commitCap() {
		if (!billing) return;
		capError = null;
		try {
			billing.spendCapCents = await saveSpendCap(capCents);
			confirmingCap = false;
		} catch (e) {
			capError = e instanceof Error ? e.message : String(e);
			confirmingCap = false;
		}
	}

	const subLabel: Record<string, string> = {
		active: 'active',
		trialing: 'trialing',
		past_due: 'past due',
		unpaid: 'unpaid',
		incomplete: 'incomplete',
		canceled: 'canceled'
	};
</script>

<PageHeader title="Billing" showRange={false}>
	{#snippet action()}
		{#if billing}
			{#if billing.testMode}
				<span class="badge badge-warn" title="Payments go to the offline test gateway"
					>test mode</span
				>
			{/if}
			<button
				class="btn"
				disabled={!billing.canManage || !billing.hasBillingAccount || busy !== null}
				title={!billing.canManage
					? (billing.manageReason ?? '')
					: !billing.hasBillingAccount
						? 'Choose a plan first: the billing account is created at checkout.'
						: 'Payment method, invoices, plan changes and cancellation'}
				onclick={() => go('portal', () => openPortal())}
				>{busy === 'portal' ? 'Opening…' : 'Manage billing'}</button
			>
		{/if}
	{/snippet}
</PageHeader>

<div class="content p-6 grid grid-cols-12 gap-4" style="align-content: start;">
	{#if billing}
		{#each shown as b (b.title)}
			<div
				class="col-span-12 banner panel-inset {b.kind}"
				role={b.kind === 'block' ? 'alert' : 'status'}
			>
				<strong>{b.title}.</strong>
				{b.text}
			</div>
		{/each}
		{#if actionError}
			<div class="col-span-12 banner panel-inset block" role="alert">
				<strong>That did not work.</strong>
				{actionError}
			</div>
		{/if}
		{#if !billing.canManage && billing.manageReason}
			<p class="col-span-12 muted owner-note">{billing.manageReason}</p>
		{/if}

		<section class="col-span-4 panel section">
			<h2>Plan</h2>
			<p class="plan mono">{billing.plan}</p>
			<p class="muted">
				{fmtEur(billing.pricePerMonthUsd * 100)}/month excl. VAT · {fmtNum(
					billing.includedRequests
				)}
				decisions included
			</p>
			{#if billing.subscription}
				<p class="sub">
					<span
						class="badge {billing.subscription.status === 'active'
							? 'badge-allow'
							: billing.subscription.status === 'canceled'
								? ''
								: 'badge-warn'}"
						>{subLabel[billing.subscription.status] ?? billing.subscription.status}</span
					>
					{#if billing.subscription.currentPeriodEnd}
						<span class="muted">
							{billing.subscription.cancelAtPeriodEnd ? 'Ends' : 'Renews'}
							{fmtDay(billing.subscription.currentPeriodEnd)}
						</span>
					{/if}
				</p>
			{/if}
			{#if trial && !billing.subscription}
				<p class="trial panel-inset mono" class:ended={trial.ended}>{trial.label}</p>
			{/if}
		</section>

		<section class="col-span-8 panel section">
			<h2>Usage this month</h2>
			<p class="mono" style="margin-bottom: 8px;">
				{fmtNum(billing.usedRequests)} / {fmtNum(billing.includedRequests)} decisions ({pct}%)
			</p>
			<svg
				viewBox="0 0 100 2"
				preserveAspectRatio="none"
				style="width: 100%; height: 12px; display: block;"
				role="img"
				aria-label="usage meter {pct}%"
			>
				<rect x="0" y="0" width="100" height="2" fill="var(--rule)" />
				<rect
					x="0"
					y="0"
					width={Math.min(100, pct)}
					height="2"
					fill={pct > 90 ? 'var(--warn)' : 'var(--accent)'}
				/>
			</svg>
			<div class="figures">
				<div>
					<span class="muted">Overage so far</span>
					<span class="mono">{fmtEur(billing.overageCents)}</span>
				</div>
				{#if projection}
					<div>
						<span class="muted">Month-end estimate</span>
						<span class="mono"
							>{fmtNum(projection.projectedRequests)} · {fmtEur(projection.projectedOverageCents)} overage</span
						>
					</div>
				{/if}
				<div>
					<span class="muted">Rate</span>
					<span class="mono">{fmtEur(billing.overagePer100kCents)} per 100k over the plan</span>
				</div>
			</div>

			<h2 style="margin-top: 24px;">Spend cap</h2>
			<div style="display: flex; gap: 8px; align-items: center;">
				<input
					class="input mono"
					type="number"
					min="0"
					step="10"
					placeholder="no cap"
					bind:value={capInput}
					disabled={!billing.canManage}
					style="width: 120px;"
					aria-label="Spend cap in EUR"
				/>
				<span class="muted"
					>EUR of overage per month; above it the daily billing job suspends your sites. Empty = no
					cap.</span
				>
				{#if billing.canManage && capChanged && capValid && !confirmingCap}
					<button class="btn btn-primary" onclick={() => (confirmingCap = true)}>Update cap</button>
				{/if}
			</div>
			{#if confirmingCap}
				<div style="margin-top: 8px;">
					<ConfirmLine
						summary={capCents === null
							? 'Remove the monthly spend cap: overage is billed without a limit.'
							: `Cap overage at ${fmtEur(capCents)} per month; above it your sites are suspended.`}
						onconfirm={commitCap}
						oncancel={() => {
							capInput = capText(billing?.spendCapCents ?? null);
							confirmingCap = false;
						}}
					/>
				</div>
			{/if}
			{#if capError}<p class="error">{capError}</p>{/if}
		</section>

		<section class="col-span-12 panel section">
			<h2>Plans</h2>
			<div class="plans">
				{#each billing.plans as plan (plan.id)}
					{@const action = planAction(billing, plan)}
					<div class="plan-card panel-inset" class:current={plan.id === billing.planId}>
						<div class="plan-head">
							<strong>{plan.name}</strong>
							{#if plan.id === billing.planId}<span class="badge badge-allow">current</span>{/if}
						</div>
						<p class="price mono">
							{fmtEur(plan.priceEur * 100)}<span class="muted">/mo</span>
						</p>
						<ul class="muted">
							<li>
								{plan.maxSites === null
									? 'Unlimited sites'
									: `${plan.maxSites} site${plan.maxSites === 1 ? '' : 's'}`}
							</li>
							<li>{fmtNum(plan.includedDecisions)} decisions/mo</li>
							<li>{plan.id === 'free' ? 'No overage billing' : '€1 per 100k over'}</li>
						</ul>
						{#if action.kind !== 'none'}
							<button
								class="btn {action.primary ? 'btn-primary' : ''}"
								disabled={action.disabled || busy !== null}
								title={action.reason ?? ''}
								onclick={() => choose(plan)}>{busy === plan.id ? 'Opening…' : action.label}</button
							>
						{:else}
							<span class="muted">{action.label}</span>
						{/if}
					</div>
				{/each}
			</div>
			<p class="muted" style="margin-top: 8px;">
				Prices exclude VAT. Upgrades on a running subscription are prorated; the exact amount is
				shown before you confirm.
			</p>
		</section>

		<section class="col-span-12 panel section">
			<h2>Invoices</h2>
			{#if billing.invoices.length === 0}
				<p class="muted">No invoices yet. The first one is issued when you subscribe.</p>
			{:else}
				<div class="panel-inset">
					<table class="data">
						<thead>
							<tr
								><th>Invoice</th><th>Date</th><th class="num">Amount</th><th>Status</th><th
								></th></tr
							>
						</thead>
						<tbody>
							{#each billing.invoices as inv (inv.id)}
								<tr>
									<td class="mono">{inv.number ?? inv.id}</td>
									<td class="mono">{inv.date}</td>
									<td class="num"
										>{fmtEur(inv.amountCents ?? Math.round(inv.amountUsd * 100), true)}</td
									>
									<td>
										<span class="badge {inv.status === 'paid' ? 'badge-allow' : 'badge-warn'}"
											>{inv.status}</span
										>
									</td>
									<td>
										{#if inv.url}<a href={inv.url} target="_blank" rel="noopener">Download</a>{/if}
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{/if}
		</section>
	{:else if failed}
		<p class="muted col-span-12">{UNAVAILABLE}</p>
	{:else}
		<p class="muted col-span-12">Loading…</p>
	{/if}
</div>

<style>
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 8px;
	}
	.plan {
		font-size: var(--text-xl);
	}
	.sub {
		margin-top: 12px;
		display: flex;
		gap: 8px;
		align-items: center;
	}
	.trial {
		margin-top: 12px;
		padding: 6px 10px;
		display: inline-block;
		font-size: var(--text-xs);
		color: var(--warn);
		border-color: var(--warn);
	}
	.trial.ended {
		color: var(--ink-2);
		border-color: var(--rule);
	}
	.banner {
		padding: 8px 12px;
		font-size: var(--text-sm);
		border-left-width: 3px;
	}
	.banner.success {
		border-color: var(--accent);
	}
	.banner.warn {
		border-color: var(--warn);
	}
	.banner.block {
		border-color: var(--block);
	}
	.owner-note {
		margin: 0;
	}
	.figures {
		display: flex;
		gap: 32px;
		margin-top: 12px;
	}
	.figures div {
		display: flex;
		flex-direction: column;
		gap: 2px;
	}
	.plans {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: var(--gutter);
	}
	.plan-card {
		padding: 12px;
		display: flex;
		flex-direction: column;
		gap: 8px;
		align-items: flex-start;
	}
	.plan-card.current {
		border-color: var(--accent);
	}
	.plan-head {
		display: flex;
		gap: 8px;
		align-items: center;
	}
	.price {
		font-size: var(--text-lg);
	}
	.plan-card ul {
		list-style: none;
		padding: 0;
		margin: 0;
		display: flex;
		flex-direction: column;
		gap: 2px;
		flex: 1;
	}
	.error {
		margin-top: 8px;
		color: var(--block);
		font-size: var(--text-sm);
	}
</style>
