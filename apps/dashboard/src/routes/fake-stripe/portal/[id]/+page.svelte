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
	import { fmtNum } from '$lib/utils/format';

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
		await run(
			() => changePlan(id, plan),
			`Plan changed to ${plan[0].toUpperCase()}${plan.slice(1)}.`
		);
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
		notice = 'Payment method updated. Open invoices were retried with the new card.';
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
</script>

<svelte:head><title>Billing portal (test mode) · Fencepost</title></svelte:head>

<div class="page">
	<TestModeBar what="This billing portal" />
	{#if view}
		<main class="portal">
			<aside class="side">
				<a class="back muted" href={view.returnUrl}>← Return to Fencepost</a>
				<h1>Fencepost</h1>
				<p class="muted">Billing for {view.customer.email}</p>
				<p class="muted">
					Tax: {view.tax.label}{view.customer.vatId ? ` · VAT ID ${view.customer.vatId}` : ''}
				</p>
				{#if view.customer.balanceCents < 0}
					<p class="mono credit">Credit balance {fmtEurCents(-view.customer.balanceCents)}</p>
				{/if}
			</aside>

			<div class="main">
				{#if notice}<p class="banner panel-inset ok" role="status">{notice}</p>{/if}
				{#if error}<p class="banner panel-inset err" role="alert">{error}</p>{/if}

				<section class="panel block">
					<h2>Current plan</h2>
					{#if sub}
						<p class="plan mono">{name(sub.plan)} · {fmtEurCents(sub.unitAmountCents)}/month</p>
						<p class="muted">
							<span class="badge {sub.status === 'active' ? 'badge-allow' : 'badge-warn'}"
								>{sub.status.replace('_', ' ')}</span
							>
							{#if sub.currentPeriodEnd}
								{sub.cancelAtPeriodEnd ? 'Cancels on' : 'Renews on'}
								{fmtDay(sub.currentPeriodEnd)}
							{/if}
						</p>
						<div class="actions">
							<button class="btn" disabled={busy} onclick={() => (picking = !picking)}
								>Change plan</button
							>
							{#if sub.cancelAtPeriodEnd}
								<button
									class="btn btn-primary"
									disabled={busy}
									onclick={() =>
										run(() => resumeSubscription(id), 'Your plan will renew as usual.')}
									>Resume plan</button
								>
							{:else}
								<button
									class="btn btn-danger"
									disabled={busy}
									onclick={() =>
										run(
											() => cancelAtPeriodEnd(id),
											'Your plan stays active until the end of the period, then ends.'
										)}>Cancel plan</button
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
										<span class="mono">{fmtEurCents(plan.priceCents)}/mo</span>
										<span class="muted"
											>{fmtNum(plan.includedDecisions)} decisions · {plan.maxSites ?? 'unlimited'} sites</span
										>
										{#if plan.id === sub.plan}<span class="muted">current</span>{/if}
									</button>
								{/each}
							</div>
							{#if preview && target}
								<div class="preview panel-inset">
									<p>
										<strong
											>{preview.direction === 'upgrade' ? 'Upgrade' : 'Downgrade'} to {name(
												target
											)}</strong
										>
										<span class="badge">estimate</span>
									</p>
									<table class="lines">
										<tbody>
											<tr
												><td>Unused time on {name(preview.current_plan)}</td><td class="num"
													>−{fmtEurCents(preview.credit_cents)}</td
												></tr
											>
											<tr
												><td>Remaining time on {name(target)}</td><td class="num"
													>{fmtEurCents(preview.charge_cents)}</td
												></tr
											>
											<tr class="muted"><td>{preview.tax_label}</td><td></td></tr>
											{#if preview.amount_due_now_cents > 0}
												<tr class="total"
													><td>Charged now (incl. VAT)</td><td class="num"
														>{fmtEurCents(preview.amount_due_now_cents)}</td
													></tr
												>
											{:else}
												<tr class="total"
													><td>Credited to your balance</td><td class="num"
														>{fmtEurCents(preview.credit_to_balance_cents)}</td
													></tr
												>
											{/if}
											<tr class="muted"
												><td
													>Then {fmtEurCents(
														preview.next_invoice_cents
													)}/month{preview.next_invoice_at
														? ` from ${fmtDay(preview.next_invoice_at)}`
														: ''}</td
												><td></td></tr
											>
										</tbody>
									</table>
									<div class="actions">
										<button class="btn" onclick={() => ((target = null), (preview = null))}
											>Cancel</button
										>
										<button class="btn btn-primary" disabled={busy} onclick={confirmPlan}
											>Confirm change</button
										>
									</div>
								</div>
							{/if}
						{/if}
					{:else}
						<p class="muted">
							No active subscription. Choose a plan on Fencepost's Billing screen.
						</p>
					{/if}
				</section>

				<section class="panel block">
					<h2>Payment method</h2>
					{#if view.paymentMethod && !editingCard}
						<p class="mono">
							{view.paymentMethod.brand.toUpperCase()} •••• {view.paymentMethod.last4} · expires {String(
								view.paymentMethod.exp_month
							).padStart(2, '0')}/{view.paymentMethod.exp_year}
						</p>
					{/if}
					{#if editingCard}
						<form class="card-form" onsubmit={saveCard} novalidate>
							<CardFields bind:number bind:expiry bind:cvc errors={cardErrors} />
							<div class="actions">
								<button type="button" class="btn" onclick={() => (editingCard = false)}
									>Cancel</button
								>
								<button class="btn btn-primary" type="submit" disabled={busy}>Save card</button>
							</div>
						</form>
					{:else}
						<div class="actions">
							<button class="btn" onclick={() => (editingCard = true)}
								>{view.paymentMethod ? 'Update card' : 'Add card'}</button
							>
						</div>
					{/if}
				</section>

				<section class="panel block">
					<h2>Invoice history</h2>
					{#if view.invoices.length === 0}
						<p class="muted">No invoices yet.</p>
					{:else}
						<div class="panel-inset">
							<table class="data">
								<tbody>
									{#each view.invoices as inv (inv.id)}
										<tr>
											<td class="mono">{inv.number}</td>
											<td class="mono">{inv.date}</td>
											<td class="num">{fmtEurCents(inv.totalCents)}</td>
											<td>
												<span class="badge {inv.status === 'paid' ? 'badge-allow' : 'badge-warn'}"
													>{inv.status}</span
												>
											</td>
											<td>
												{#if inv.url}<a href={inv.url} target="_blank" rel="noopener">Download</a
													>{/if}
												{#if inv.status === 'open'}
													<button
														class="btn"
														disabled={busy}
														onclick={() => run(() => payInvoice(id, inv.id), 'Invoice paid.')}
														>Pay {fmtEurCents(inv.amountDueCents)}</button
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
						<h2>Test mode tools</h2>
						<p class="muted">
							Like a Stripe test clock: end the current billing period now. The renewal invoice is
							charged to the card on file (use 4000 0000 0000 0341 to simulate a failed payment and
							the dunning flow); a plan set to cancel ends instead.
						</p>
						<div class="actions">
							<button
								class="btn"
								disabled={busy}
								onclick={() => run(() => advancePeriod(id), 'Billing period advanced.')}
								>Simulate renewal</button
							>
						</div>
					</section>
				{/if}
			</div>
		</main>
		{#if challenge}
			<ThreeDSecure amount="the card setup" {busy} ondecide={decide} />
		{/if}
	{:else if loadError}
		<main class="portal">
			<aside class="side">
				<h1>Portal unavailable</h1>
				<p class="muted">{loadError}</p>
			</aside>
		</main>
	{:else}
		<p class="muted loading">Loading…</p>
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
		border-bottom: 1px solid var(--rule);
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
