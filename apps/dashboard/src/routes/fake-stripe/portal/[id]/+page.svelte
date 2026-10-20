<script lang="ts">
	import { page } from '$app/state';
	import {
		FakeStripeApiError,
		advancePeriod,
		authenticatePortal,
		cancelAtPeriodEnd,
		cardPayload,
		changePlan,
		fmtEurCents,
		getPortal,
		payInvoice,
		previewPlan,
		resumeSubscription,
		updateCard,
		validateCard,
		type CardErrors,
		type PlanPreview,
		type PortalView
	} from '$lib/api/fakeStripe';
	import { fmtDay } from '$lib/api/billing';
	import CardFields from '$lib/components/fakeStripe/CardFields.svelte';
	import TestModeBar from '$lib/components/fakeStripe/TestModeBar.svelte';
	import ThreeDSecure from '$lib/components/fakeStripe/ThreeDSecure.svelte';
	import { fmtDate, fmtNum } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	const id = page.params.id ?? '';

	let view = $state<PortalView | null>(null);
	let loadError = $state<string | null>(null);
	let error = $state<string | null>(null);
	let notice = $state<string | null>(null);
	let busy = $state(false);

	let picking = $state(false);
	let target = $state<string | null>(null);
	let preview = $state<PlanPreview | null>(null);

	let editingCard = $state(false);
	let number = $state('');
	let expiry = $state('');
	let cvc = $state('');
	let cardErrors = $state<CardErrors>({});
	let challenge = $state(false);

	async function load() {
		try {
			view = await getPortal(id);
			challenge = view.requiresAction;
		} catch (e) {
			loadError = e instanceof Error ? e.message : String(e);
		}
	}

	$effect(() => {
		load().then(() => {
			const flow = view?.flow;
			if (flow?.type === 'subscription_update_confirm') pick(flow.subscription_update_confirm.plan);
		});
	});

	async function run(fn: () => Promise<unknown>, ok?: string) {
		busy = true;
		error = null;
		notice = null;
		try {
			await fn();
			if (ok) notice = ok;
			await load();
		} catch (e) {
			error = e instanceof FakeStripeApiError || e instanceof Error ? e.message : String(e);
			await load();
		} finally {
			busy = false;
		}
	}

	async function pick(plan: string) {
		picking = true;
		target = plan;
		preview = null;
		error = null;
		try {
			preview = await previewPlan(id, plan);
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
	}

	async function confirmPlan() {
		if (!target) return;
		const plan = target;
		await run(() => changePlan(id, plan), t('fs.planChanged', { plan: name(plan) }));
		picking = false;
		target = null;
		preview = null;
	}

	async function saveCard(event: SubmitEvent) {
		event.preventDefault();
		cardErrors = validateCard({ number, expiry, cvc });
		if (Object.keys(cardErrors).length) return;
		busy = true;
		error = null;
		try {
			const res = await updateCard(id, cardPayload({ number, expiry, cvc }));
			if (res.status === 'requires_action') challenge = true;
			else finishCard();
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		} finally {
			busy = false;
		}
	}

	async function finishCard() {
		editingCard = false;
		number = expiry = cvc = '';
		notice = t('fs.cardUpdated');
		await load();
	}

	async function decide(approve: boolean) {
		busy = true;
		try {
			await authenticatePortal(id, approve);
			challenge = false;
			await finishCard();
		} catch (e) {
			challenge = false;
			error = e instanceof Error ? e.message : String(e);
		} finally {
			busy = false;
		}
	}

	const sub = $derived(view?.subscription ?? null);
	const name = (plan: string) => plan[0].toUpperCase() + plan.slice(1);
	const SUB_STATUS = [
		'active',
		'trialing',
		'past_due',
		'unpaid',
		'incomplete',
		'canceled'
	] as const;
	const subStatus = (s: string) =>
		(SUB_STATUS as readonly string[]).includes(s)
			? t(`billing.sub.${s as (typeof SUB_STATUS)[number]}`)
			: s.replace('_', ' ');
	const INV = ['paid', 'open', 'void', 'uncollectible', 'draft'] as const;
	const invStatus = (s: string) =>
		(INV as readonly string[]).includes(s) ? t(`billing.inv.${s as (typeof INV)[number]}`) : s;
</script>

<svelte:head><title>{t('fs.portalTitle')}</title></svelte:head>

<div class="page">
	<TestModeBar what={t('fs.thisPortal')} />
	{#if view}
		<main class="portal" id="main">
			<aside class="side">
				<a class="back muted" href={view.returnUrl}>{t('fs.returnArrow')}</a>
				<h1>Fencepost</h1>
				<p class="muted">{t('fs.billingFor', { email: view.customer.email ?? '' })}</p>
				<p class="muted">
					{t('fs.tax', { label: view.tax.label })}{view.customer.vatId
						? t('fs.vatIdSuffix', { id: view.customer.vatId })
						: ''}
				</p>
				{#if view.customer.balanceCents < 0}
					<p class="mono credit">
						{t('fs.credit', { amount: fmtEurCents(-view.customer.balanceCents) })}
					</p>
				{/if}
			</aside>

			<div class="main">
				{#if notice}<p class="banner panel-inset ok" role="status">{notice}</p>{/if}
				{#if error}<p class="banner panel-inset err" role="alert">{error}</p>{/if}

				<section class="panel block">
					<h2>{t('fs.currentPlan')}</h2>
					{#if sub}
						<p class="plan mono">
							{t('fs.planPrice', { plan: name(sub.plan), price: fmtEurCents(sub.unitAmountCents) })}
						</p>
						<p class="muted">
							<span class="badge {sub.status === 'active' ? 'badge-allow' : 'badge-warn'}"
								>{subStatus(sub.status)}</span
							>
							{#if sub.currentPeriodEnd}
								{sub.cancelAtPeriodEnd
									? t('fs.cancelsOn', { date: fmtDay(sub.currentPeriodEnd) })
									: t('fs.renewsOn', { date: fmtDay(sub.currentPeriodEnd) })}
							{/if}
						</p>
						<div class="actions">
							<button class="btn" disabled={busy} onclick={() => (picking = !picking)}
								>{t('fs.changePlan')}</button
							>
							{#if sub.cancelAtPeriodEnd}
								<button
									class="btn btn-primary"
									disabled={busy}
									onclick={() => run(() => resumeSubscription(id), t('fs.resumeOk'))}
									>{t('fs.resume')}</button
								>
							{:else}
								<button
									class="btn btn-danger"
									disabled={busy}
									onclick={() => run(() => cancelAtPeriodEnd(id), t('fs.cancelOk'))}
									>{t('fs.cancelPlan')}</button
								>
							{/if}
						</div>

						{#if picking}
							<div class="plans">
								{#each view.plans as plan (plan.id)}
									<button
										class="plan-option panel-inset"
										class:selected={target === plan.id}
										disabled={plan.id === sub.plan || busy}
										onclick={() => pick(plan.id)}
									>
										<strong>{plan.name}</strong>
										<span class="mono"
											>{t('fs.perMo', { price: fmtEurCents(plan.priceCents) })}</span
										>
										<span class="muted"
											>{t('fs.planMeta', {
												n: fmtNum(plan.includedDecisions),
												sites: plan.maxSites === null ? t('fs.unlimited') : String(plan.maxSites)
											})}</span
										>
										{#if plan.id === sub.plan}<span class="muted">{t('fs.current')}</span>{/if}
									</button>
								{/each}
							</div>
							{#if preview && target}
								<div class="preview panel-inset">
									<p>
										<strong
											>{preview.direction === 'upgrade'
												? t('fs.upgradeTo', { plan: name(target) })
												: t('fs.downgradeTo', { plan: name(target) })}</strong
										>
										<span class="badge">{t('fs.estimate')}</span>
									</p>
									<table class="lines">
										<tbody>
											<tr
												><td>{t('fs.unused', { plan: name(preview.current_plan) })}</td><td
													class="num">−{fmtEurCents(preview.credit_cents)}</td
												></tr
											>
											<tr
												><td>{t('fs.remaining', { plan: name(target) })}</td><td class="num"
													>{fmtEurCents(preview.charge_cents)}</td
												></tr
											>
											<tr class="muted"><td>{preview.tax_label}</td><td></td></tr>
											{#if preview.amount_due_now_cents > 0}
												<tr class="total"
													><td>{t('fs.chargedNow')}</td><td class="num"
														>{fmtEurCents(preview.amount_due_now_cents)}</td
													></tr
												>
											{:else}
												<tr class="total"
													><td>{t('fs.credited')}</td><td class="num"
														>{fmtEurCents(preview.credit_to_balance_cents)}</td
													></tr
												>
											{/if}
											<tr class="muted"
												><td
													>{t('fs.then', {
														amount: fmtEurCents(preview.next_invoice_cents)
													})}{preview.next_invoice_at
														? t('fs.from', { date: fmtDay(preview.next_invoice_at) })
														: ''}</td
												><td></td></tr
											>
										</tbody>
									</table>
									<div class="actions">
										<button class="btn" onclick={() => ((target = null), (preview = null))}
											>{t('common.cancel')}</button
										>
										<button class="btn btn-primary" disabled={busy} onclick={confirmPlan}
											>{t('fs.confirmChange')}</button
										>
									</div>
								</div>
							{/if}
						{/if}
					{:else}
						<p class="muted">
							{t('fs.noSub')}
						</p>
					{/if}
				</section>

				<section class="panel block">
					<h2>{t('fs.paymentMethod')}</h2>
					{#if view.paymentMethod && !editingCard}
						<p class="mono">
							{t('fs.cardLine', {
								brand: view.paymentMethod.brand.toUpperCase(),
								last4: view.paymentMethod.last4,
								exp: `${String(view.paymentMethod.exp_month).padStart(2, '0')}/${view.paymentMethod.exp_year}`
							})}
						</p>
					{/if}
					{#if editingCard}
						<form class="card-form" onsubmit={saveCard} novalidate>
							<CardFields bind:number bind:expiry bind:cvc errors={cardErrors} />
							<div class="actions">
								<button type="button" class="btn" onclick={() => (editingCard = false)}
									>{t('common.cancel')}</button
								>
								<button class="btn btn-primary" type="submit" disabled={busy}
									>{t('fs.saveCard')}</button
								>
							</div>
						</form>
					{:else}
						<div class="actions">
							<button class="btn" onclick={() => (editingCard = true)}
								>{view.paymentMethod ? t('fs.updateCard') : t('fs.addCard')}</button
							>
						</div>
					{/if}
				</section>

				<section class="panel block">
					<h2>{t('fs.invoices')}</h2>
					{#if view.invoices.length === 0}
						<p class="muted">{t('fs.noInvoices')}</p>
					{:else}
						<div class="panel-inset">
							<table class="data">
								<thead class="sr-only">
									<tr>
										<th>{t('fs.invoice')}</th>
										<th>{t('fs.date')}</th>
										<th>{t('fs.amount')}</th>
										<th>{t('fs.status')}</th>
										<th>{t('fs.actions')}</th>
									</tr>
								</thead>
								<tbody>
									{#each view.invoices as inv (inv.id)}
										<tr>
											<td class="mono">{inv.number}</td>
											<td class="mono">{inv.date ? fmtDate(inv.date) : '—'}</td>
											<td class="num">{fmtEurCents(inv.totalCents)}</td>
											<td>
												<span class="badge {inv.status === 'paid' ? 'badge-allow' : 'badge-warn'}"
													>{invStatus(inv.status)}</span
												>
											</td>
											<td>
												{#if inv.url}<a href={inv.url} target="_blank" rel="noopener"
														>{t('fs.download')}</a
													>{/if}
												{#if inv.status === 'open'}
													<button
														class="btn"
														disabled={busy}
														onclick={() => run(() => payInvoice(id, inv.id), t('fs.invoicePaid'))}
														>{t('fs.pay', { amount: fmtEurCents(inv.amountDueCents) })}</button
													>
												{/if}
											</td>
										</tr>
									{/each}
								</tbody>
							</table>
						</div>
					{/if}
				</section>

				{#if sub}
					<section class="panel block tools">
						<h2>{t('fs.tools')}</h2>
						<p class="muted">{t('fs.toolsBody')}</p>
						<div class="actions">
							<button
								class="btn"
								disabled={busy}
								onclick={() => run(() => advancePeriod(id), t('fs.advanced'))}
								>{t('fs.simulate')}</button
							>
						</div>
					</section>
				{/if}
			</div>
		</main>
		{#if challenge}
			<ThreeDSecure amount={t('fs.tdsCardSetup')} {busy} ondecide={decide} />
		{/if}
	{:else if loadError}
		<main class="portal" id="main">
			<aside class="side">
				<h1>{t('fs.portalUnavailable')}</h1>
				<p class="muted">{loadError}</p>
			</aside>
		</main>
	{:else}
		<p class="muted loading" role="status">{t('common.loading')}</p>
	{/if}
</div>

<style>
	.page {
		min-height: 100vh;
		background: var(--bg);
	}
	.portal {
		max-width: 1040px;
		margin: 0 auto;
		padding: 48px 24px;
		display: grid;
		grid-template-columns: 280px 1fr;
		gap: 48px;
		align-items: start;
	}
	.side {
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.back {
		margin-bottom: 16px;
	}
	.credit {
		color: var(--accent);
	}
	.main {
		display: flex;
		flex-direction: column;
		gap: var(--gutter);
	}
	.block {
		padding: var(--gutter);
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.plan {
		font-size: var(--text-lg);
	}
	.actions {
		display: flex;
		gap: 8px;
		align-items: center;
	}
	.plans {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 8px;
		margin-top: 8px;
	}
	.plan-option {
		display: flex;
		flex-direction: column;
		gap: 4px;
		padding: 10px;
		text-align: left;
		color: var(--ink);
		cursor: pointer;
		font: inherit;
	}
	.plan-option.selected {
		border-color: var(--accent);
	}
	.plan-option[disabled] {
		cursor: default;
		opacity: 0.6;
	}
	.preview {
		padding: 12px;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.lines {
		width: 100%;
		border-collapse: collapse;
		font-size: var(--text-sm);
	}
	.lines td {
		padding: 6px 0;
		border-bottom: 1px solid var(--border);
	}
	.lines .num {
		text-align: right;
		font-family: var(--font-mono);
	}
	.lines .total td {
		font-weight: 600;
	}
	.card-form {
		display: flex;
		flex-direction: column;
		gap: 10px;
		max-width: 420px;
	}
	.banner {
		padding: 8px 12px;
		font-size: var(--text-sm);
		border-left-width: 3px;
	}
	.banner.ok {
		border-color: var(--accent);
	}
	.banner.err {
		border-color: var(--block);
	}
	.tools {
		border-style: dashed;
		border-color: var(--warn);
	}
	.loading {
		padding: 48px;
	}
</style>
