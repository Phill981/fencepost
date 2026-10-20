<script lang="ts">
	import { replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import {
		banners,
		checkoutIntent,
		fetchBilling,
		fmtDay,
		fmtEur,
		openPortal,
		planAction,
		projectMonth,
		requestedCheckout,
		returnPlan,
		returnStatus,
		saveSpendCap,
		startCheckout,
		trialCountdown,
		usagePct,
		type Banner
	} from '$lib/api/billing';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import type { BillingInfo, PlanId, PlanOption } from '$lib/types';
	import { COMMISSION_PCT, OVERAGE_CENTS_PER_1M, planAllows, type PaidPlanId } from '$lib/plans';
	import { newFeatures } from '$lib/marketing/pricing';
	import type { MessageKey } from '$lib/i18n';
	import { fmtNum, fmtPct } from '$lib/utils/format';
	import { t } from '$lib/i18n';
	import { labelMap } from '$lib/i18n/translate';

	let billing = $state<BillingInfo | null>(null);
	let failed = $state(false);
	let busy = $state<string | null>(null);
	let actionError = $state<string | null>(null);
	let capInput = $state('');
	let confirmingCap = $state(false);
	let capError = $state<string | null>(null);

	// Read the Checkout/portal return status once, then drop it from the URL
	// so a reload does not show the banner again. A cancelled Checkout brings
	// its plan back (`&plan=`) so it stays selected; `?checkout=<plan>` is a
	// pricing-page button asking to open that plan's checkout.
	const status = returnStatus(page.url.search);
	const cancelledPlan = status === 'cancelled' ? returnPlan(page.url.search) : null;
	const requested = requestedCheckout(page.url.search);
	if (status || requested) replaceState('/billing', {});
	let intentBanner = $state<Banner | null>(null);
	let leaving = $state<string | null>(null);

	function capText(cents: number | null): string {
		return cents === null ? '' : String(cents / 100);
	}

	$effect(() => {
		fetchBilling().then((b) => {
			billing = b;
			failed = b === null;
			if (b) capInput = capText(b.spendCapCents);
			if (b && requested) openRequested(b, requested);
		});
	});

	function planName(id: PlanId): string {
		return billing?.plans.find((p) => p.id === id)?.name ?? id;
	}

	function openRequested(b: BillingInfo, plan: PlanId) {
		const intent = checkoutIntent(b, plan);
		intentBanner = intent.banner;
		if (intent.kind === 'checkout') {
			leaving = t('billing.checkoutOpening', { plan: planName(plan) });
			go(plan, () => startCheckout(plan as PaidPlanId));
		} else if (intent.kind === 'portal') {
			leaving = t('billing.portalOpening', { plan: planName(plan) });
			go(plan, () => openPortal(plan as PaidPlanId));
		}
	}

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
			leaving = null;
		}
	}

	function choose(plan: PlanOption) {
		if (!billing) return;
		const action = planAction(billing, plan);
		if (action.kind === 'checkout') go(plan.id, () => startCheckout(plan.id as PaidPlanId));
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

	const subLabel: Record<string, string> = labelMap({
		active: 'billing.sub.active',
		trialing: 'billing.sub.trialing',
		past_due: 'billing.sub.past_due',
		unpaid: 'billing.sub.unpaid',
		incomplete: 'billing.sub.incomplete',
		canceled: 'billing.sub.canceled'
	});
	const invLabel: Record<string, string> = labelMap({
		paid: 'billing.inv.paid',
		open: 'billing.inv.open',
		void: 'billing.inv.void',
		uncollectible: 'billing.inv.uncollectible',
		draft: 'billing.inv.draft'
	});
</script>

<PageHeader title={t('billing.title')} showRange={false}>
	{#snippet action()}
		{#if billing}
			{#if billing.testMode}
				<span class="badge badge-warn" title={t('billing.testModeTitle')}
					>{t('billing.testMode')}</span
				>
			{/if}
			<button
				class="btn"
				disabled={!billing.canManage || !billing.hasBillingAccount || busy !== null}
				title={!billing.canManage
					? (billing.manageReason ?? '')
					: !billing.hasBillingAccount
						? t('billing.choosePlanFirst')
						: t('billing.manageTitle')}
				onclick={() => go('portal', () => openPortal())}
				>{busy === 'portal' ? t('billing.opening') : t('billing.manage')}</button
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
				{#if b.kind === 'success' && status === 'success'}
					<a class="banner-link" href="/overview">{t('billing.backToOverview')} &rarr;</a>
				{/if}
				{#if status === 'cancelled' && cancelledPlan && b.title === t('billing.checkoutCancelled')}
					{t('billing.stillSelected', { plan: planName(cancelledPlan) })}
					<button
						type="button"
						class="btn banner-btn"
						disabled={busy !== null}
						onclick={() => {
							const plan = billing?.plans.find((p) => p.id === cancelledPlan);
							if (plan) choose(plan);
						}}>{busy === cancelledPlan ? t('billing.opening') : t('billing.tryAgain')}</button
					>
				{/if}
			</div>
		{/each}
		{#if intentBanner}
			<div class="col-span-12 banner panel-inset {intentBanner.kind}" role="status">
				<strong>{intentBanner.title}.</strong>
				{intentBanner.text}
			</div>
		{/if}
		{#if leaving}
			<p class="col-span-12 muted owner-note" role="status">{leaving}</p>
		{/if}
		{#if actionError}
			<div class="col-span-12 banner panel-inset block" role="alert">
				<strong>{t('billing.didNotWork')}</strong>
				{actionError}
			</div>
		{/if}
		{#if !billing.canManage && billing.manageReason}
			<p class="col-span-12 muted owner-note">{billing.manageReason}</p>
		{/if}

		<section class="col-span-4 panel section" data-tour="billing-plan">
			<h2>{t('billing.plan')}</h2>
			<p class="plan">{billing.plan}</p>
			<p class="muted">
				{t('billing.perMonth', {
					price: fmtEur(billing.pricePerMonthUsd * 100),
					n: fmtNum(billing.includedRequests)
				})}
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
							{billing.subscription.cancelAtPeriodEnd
								? t('billing.ends', { date: fmtDay(billing.subscription.currentPeriodEnd) })
								: t('billing.renews', { date: fmtDay(billing.subscription.currentPeriodEnd) })}
						</span>
					{/if}
				</p>
			{/if}
			{#if trial && !billing.subscription}
				<p class="trial panel-inset" class:ended={trial.ended}>{trial.label}</p>
			{/if}
		</section>

		<section class="col-span-8 panel section">
			<h2>{t('billing.usage')}</h2>
			<p class="mono" style="margin-bottom: 8px;">
				{t('billing.usageLine', {
					used: fmtNum(billing.usedRequests),
					included: fmtNum(billing.includedRequests),
					pct: fmtPct(pct)
				})}
			</p>
			<svg
				viewBox="0 0 100 2"
				preserveAspectRatio="none"
				style="width: 100%; height: 8px; display: block;"
				role="img"
				aria-label={t('billing.usageMeter', { pct: fmtPct(pct) })}
			>
				<rect x="0" y="0" width="100" height="2" rx="1" fill="var(--bg-panel)" />
				<rect
					x="0"
					y="0"
					width={Math.min(100, pct)}
					height="2"
					rx="1"
					fill={pct > 90 ? 'var(--warn)' : 'var(--accent)'}
				/>
			</svg>
			<div class="figures">
				<div>
					<span class="muted">{t('billing.overageSoFar')}</span>
					<span class="mono">{fmtEur(billing.overageCents)}</span>
				</div>
				{#if projection}
					<div>
						<span class="muted">{t('billing.monthEnd')}</span>
						<span class="mono"
							>{t('billing.monthEndLine', {
								n: fmtNum(projection.projectedRequests),
								cost: fmtEur(projection.projectedOverageCents)
							})}</span
						>
					</div>
				{/if}
				<div>
					<span class="muted">{t('billing.rate')}</span>
					<span class="mono"
						>{t('billing.rateLine', {
							price: fmtEur(billing.overagePer1mCents ?? OVERAGE_CENTS_PER_1M)
						})}</span
					>
				</div>
			</div>
			<p class="muted fail-open">{t('billing.failOpen')}</p>

			<h2 style="margin-top: 24px;">{t('billing.spendCap')}</h2>
			<div style="display: flex; gap: 8px; align-items: center;">
				<input
					class="input mono"
					type="number"
					min="0"
					step="10"
					placeholder={t('billing.noCap')}
					bind:value={capInput}
					disabled={!billing.canManage}
					style="width: 120px;"
					aria-label={t('billing.capLabel')}
					aria-describedby="cap-hint"
				/>
				<span class="muted" id="cap-hint">{t('billing.capHint')}</span>
				{#if billing.canManage && capChanged && capValid && !confirmingCap}
					<button class="btn btn-primary" onclick={() => (confirmingCap = true)}
						>{t('billing.updateCap')}</button
					>
				{/if}
			</div>
			{#if confirmingCap}
				<div style="margin-top: 8px;">
					<ConfirmLine
						summary={capCents === null
							? t('billing.removeCap')
							: t('billing.setCap', { amount: fmtEur(capCents) })}
						onconfirm={commitCap}
						oncancel={() => {
							capInput = capText(billing?.spendCapCents ?? null);
							confirmingCap = false;
						}}
					/>
				</div>
			{/if}
			{#if capError}<p class="error" role="alert">{capError}</p>{/if}
		</section>

		<section class="col-span-12 panel section">
			<h2>{t('billing.plans')}</h2>
			<div class="plans">
				{#each billing.plans as plan (plan.id)}
					{@const action = planAction(billing, plan)}
					<div
						class="plan-card panel-inset"
						class:current={plan.id === billing.planId}
						class:selected={plan.id === cancelledPlan}
						role="group"
						aria-label={plan.name}
					>
						<div class="plan-head">
							<strong>{plan.name}</strong>
							{#if plan.id === billing.planId}<span class="badge badge-allow"
									>{t('billing.current')}</span
								>{/if}
						</div>
						<p class="price">
							{plan.priceFrom
								? t('billing.priceFrom', { price: fmtEur(plan.priceEur * 100) })
								: fmtEur(plan.priceEur * 100)}<span class="muted">{t('billing.perMo')}</span>
						</p>
						<ul class="muted">
							<li>
								{plan.maxSites === null
									? t('billing.unlimitedSites')
									: t('billing.sites', { count: plan.maxSites })}
							</li>
							<li>{t('billing.decisionsMo', { n: fmtNum(plan.includedDecisions) })}</li>
							<li>
								{plan.id === 'free'
									? t('billing.noOverage')
									: t('billing.overageRate', {
											price: fmtEur(billing.overagePer1mCents ?? OVERAGE_CENTS_PER_1M)
										})}
							</li>
							{#each newFeatures(plan.id) as key (key)}
								<li class="feat">{t(`plan.feature.${key}` as MessageKey)}</li>
							{/each}
							{#if plan.id === 'agency'}
								<li>{t('billing.agencyNote')}</li>
							{/if}
						</ul>
						{#if planAllows(plan.id, 'pay_per_crawl')}
							<p class="commission muted">
								{t('plan.commission', { pct: billing.commissionPct ?? COMMISSION_PCT })}
							</p>
						{/if}
						{#if action.kind !== 'none'}
							<button
								class="btn {action.primary ? 'btn-primary' : ''}"
								disabled={action.disabled || busy !== null}
								title={action.reason ?? ''}
								onclick={() => choose(plan)}
								>{busy === plan.id ? t('billing.opening') : action.label}</button
							>
						{:else}
							<span class="muted">{action.label}</span>
						{/if}
					</div>
				{/each}
			</div>
			<p class="muted" style="margin-top: 8px;">
				{t('billing.pricesNote')}
			</p>
		</section>

		<section class="col-span-12 panel section">
			<h2>{t('billing.invoices')}</h2>
			{#if billing.invoices.length === 0}
				<p class="muted">{t('billing.noInvoices')}</p>
			{:else}
				<div class="panel-inset">
					<table class="data">
						<thead>
							<tr
								><th>{t('billing.invoice')}</th><th>{t('billing.date')}</th><th class="num"
									>{t('billing.amount')}</th
								><th>{t('billing.status')}</th><th
									><span class="sr-only">{t('billing.download')}</span></th
								></tr
							>
						</thead>
						<tbody>
							{#each billing.invoices as inv (inv.id)}
								<tr>
									<td class="mono">{inv.number ?? inv.id}</td>
									<td class="mono">{inv.date ? fmtDay(inv.date) : '—'}</td>
									<td class="num"
										>{fmtEur(inv.amountCents ?? Math.round(inv.amountUsd * 100), true)}</td
									>
									<td>
										<span class="badge {inv.status === 'paid' ? 'badge-allow' : 'badge-warn'}"
											>{invLabel[inv.status] ?? inv.status}</span
										>
									</td>
									<td>
										{#if inv.url}<a
												href={inv.url}
												target="_blank"
												rel="noopener"
												aria-label={t('billing.downloadInvoice', { n: inv.number ?? inv.id })}
												>{t('billing.download')}</a
											>{/if}
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{/if}
		</section>
	{:else if failed}
		<p class="muted col-span-12" role="alert">{t('billing.unavailable')}</p>
	{:else}
		<p class="muted col-span-12" role="status">{t('common.loading')}</p>
	{/if}
</div>

<style>
	.section h2 {
		margin-bottom: 8px;
	}
	.plan {
		font-size: var(--text-2xl);
		font-weight: 600;
		letter-spacing: -0.02em;
		line-height: 1.1;
		margin-bottom: 4px;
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
	.banner-link {
		margin-left: 8px;
	}
	.banner-btn {
		margin-left: 8px;
		height: 24px;
		padding: 0 8px;
		font-size: var(--text-xs);
	}
	.plan-card.selected {
		border-color: var(--ink-2);
	}
	.owner-note {
		margin: 0;
	}
	.figures {
		display: flex;
		gap: 40px;
		margin-top: 16px;
	}
	.figures div {
		display: flex;
		flex-direction: column;
		gap: 2px;
	}
	.figures .muted {
		font-size: var(--text-xs);
	}
	.figures .mono {
		font-weight: 600;
	}
	.plans {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: var(--gutter);
	}
	.plan-card {
		padding: 18px;
		display: flex;
		flex-direction: column;
		gap: 10px;
		align-items: flex-start;
		transition:
			transform var(--dur-fast) var(--ease),
			box-shadow var(--dur-fast) var(--ease),
			border-color var(--dur-fast) var(--ease);
	}
	.plan-card:hover {
		transform: translateY(-2px);
		box-shadow: var(--shadow-md);
	}
	.plan-card.current {
		border-color: var(--accent-text);
		box-shadow: 0 0 0 3px var(--accent-tint);
	}
	.plan-head {
		display: flex;
		gap: 8px;
		align-items: center;
	}
	.price {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.02em;
		font-family: var(--font-ui);
	}
	.price .muted {
		font-weight: 400;
		margin-left: 2px;
	}
	.fail-open {
		margin-top: 10px;
		font-size: var(--text-xs);
	}
	.plan-card .feat {
		color: var(--ink-2);
	}
	.commission {
		font-size: var(--text-xs);
		margin: 0;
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
