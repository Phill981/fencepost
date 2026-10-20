<script lang="ts">
	import { page } from '$app/state';
	import {
		COUNTRIES,
		EU_COUNTRIES,
		FakeStripeApiError,
		authenticateCheckout,
		cardPayload,
		checkoutTotals,
		fmtEurCents,
		getCheckout,
		payCheckout,
		validateCard,
		type CardErrors,
		type CheckoutView,
		type PayResult
	} from '$lib/api/fakeStripe';
	import CardFields from '$lib/components/fakeStripe/CardFields.svelte';
	import TestModeBar from '$lib/components/fakeStripe/TestModeBar.svelte';
	import ThreeDSecure from '$lib/components/fakeStripe/ThreeDSecure.svelte';
	import { fmtNum } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	const id = page.params.id ?? '';

	let view = $state<CheckoutView | null>(null);
	let loadError = $state<string | null>(null);
	let email = $state('');
	let name = $state('');
	let country = $state('AT');
	let vatId = $state('');
	let number = $state('');
	let expiry = $state('');
	let cvc = $state('');
	let cardErrors = $state<CardErrors>({});
	let formError = $state<string | null>(null);
	let paying = $state(false);
	let challenge = $state(false);

	$effect(() => {
		getCheckout(id)
			.then((v) => {
				view = v;
				email = v.email ?? '';
				country = v.country || 'AT';
				vatId = v.vatId ?? '';
				challenge = v.requiresAction;
			})
			.catch((e: unknown) => {
				loadError = e instanceof Error ? e.message : String(e);
			});
	});

	const totals = $derived(view ? checkoutTotals(view.unitAmountCents, country, vatId) : null);
	const isEu = $derived(EU_COUNTRIES.has(country));

	function done(result: PayResult) {
		if (result.status === 'complete') window.location.assign(result.redirectUrl);
		else challenge = true;
	}

	function fail(e: unknown) {
		formError = e instanceof FakeStripeApiError || e instanceof Error ? e.message : String(e);
		if (e instanceof FakeStripeApiError && e.status === 409)
			view = view && { ...view, status: 'expired' };
	}

	async function pay(event: SubmitEvent) {
		event.preventDefault();
		formError = null;
		cardErrors = validateCard({ number, expiry, cvc });
		if (Object.keys(cardErrors).length) return;
		paying = true;
		try {
			done(
				await payCheckout(id, {
					email,
					name,
					country,
					vat_id: isEu ? vatId : '',
					card: cardPayload({ number, expiry, cvc })
				})
			);
		} catch (e) {
			fail(e);
		} finally {
			paying = false;
		}
	}

	async function decide(approve: boolean) {
		paying = true;
		try {
			done(await authenticateCheckout(id, approve));
			challenge = false;
		} catch (e) {
			challenge = false;
			fail(e);
		} finally {
			paying = false;
		}
	}
</script>

<svelte:head><title>{t('fs.checkoutTitle')}</title></svelte:head>

<div class="page">
	<TestModeBar what={t('fs.thisCheckout')} />
	{#if view}
		<main class="checkout" id="main">
			<section class="summary">
				<a class="back muted" href={view.cancelUrl}>{t('fs.back')}</a>
				<p class="muted">{t('fs.subscribeTo')}</p>
				<h1>Fencepost {view.planName}</h1>
				<p class="big mono">
					{fmtEurCents(view.unitAmountCents)}<span class="muted">{t('fs.perMonth')}</span>
				</p>
				<p class="muted">
					{view.maxSites === null
						? t('fs.unlimitedSites')
						: t('fs.nSites', { count: view.maxSites })} · {t('fs.decisionsMo', {
						n: fmtNum(view.includedDecisions)
					})} · {t('fs.overage')}
				</p>
				{#if totals}
					<table class="lines">
						<tbody>
							<tr
								><td>{t('fs.planLine', { plan: view.planName })}</td><td class="num"
									>{fmtEurCents(totals.netCents)}</td
								></tr
							>
							<tr class="muted"
								><td>{t('fs.subtotal')}</td><td class="num">{fmtEurCents(totals.netCents)}</td></tr
							>
							<tr class="muted"
								><td>{totals.tax.label}</td><td class="num">{fmtEurCents(totals.vatCents)}</td></tr
							>
							<tr class="total"
								><td>{t('fs.totalToday')}</td><td class="num">{fmtEurCents(totals.totalCents)}</td
								></tr
							>
						</tbody>
					</table>
					<p class="muted">
						{t('fs.vatNote')}
					</p>
				{/if}
			</section>

			<section class="form panel">
				{#if view.status === 'complete'}
					<h2>{t('fs.alreadyPaid')}</h2>
					<p class="muted">{t('fs.complete')}</p>
					<a class="btn btn-primary" href={view.successUrl}>{t('fs.return')}</a>
				{:else if view.status === 'expired'}
					<h2>{t('fs.expired')}</h2>
					<p class="muted">{t('fs.startAgain')}</p>
					<a class="btn" href={view.cancelUrl}>{t('fs.backPlain')}</a>
				{:else}
					<form onsubmit={pay} novalidate>
						<label>
							<span>{t('fs.email')}</span>
							<input class="input" type="email" autocomplete="email" bind:value={email} required />
						</label>
						<CardFields bind:number bind:expiry bind:cvc errors={cardErrors} />
						<label>
							<span>{t('fs.cardholder')}</span>
							<input class="input" autocomplete="cc-name" bind:value={name} />
						</label>
						<label>
							<span>{t('fs.country')}</span>
							<select class="input" bind:value={country} autocomplete="country">
								{#each COUNTRIES as c (c.code)}<option value={c.code}>{c.name}</option>{/each}
							</select>
						</label>
						{#if isEu && country !== 'AT'}
							<label>
								<span>{t('fs.vatId')}</span>
								<input
									class="input mono"
									placeholder="{country === 'GR' ? 'EL' : country}123456789"
									bind:value={vatId}
								/>
							</label>
						{/if}
						{#if formError}<p class="error" role="alert">{formError}</p>{/if}
						<button class="btn btn-primary pay" type="submit" disabled={paying}>
							{paying
								? t('fs.processing')
								: t('fs.subscribe', { total: totals ? fmtEurCents(totals.totalCents) : '' })}
						</button>
						<p class="muted fine">
							{t('fs.fine')}
						</p>
					</form>
				{/if}
			</section>
		</main>
		{#if challenge && totals}
			<ThreeDSecure amount={fmtEurCents(totals.totalCents)} busy={paying} ondecide={decide} />
		{/if}
	{:else if loadError}
		<main class="checkout" id="main">
			<section class="summary">
				<h1>{t('fs.checkoutUnavailable')}</h1>
				<p class="muted">{loadError}</p>
			</section>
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
	.checkout {
		max-width: 960px;
		margin: 0 auto;
		padding: 48px 24px;
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 48px;
		align-items: start;
	}
	.summary {
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.back {
		margin-bottom: 16px;
	}
	.big {
		font-size: var(--text-2xl);
		font-weight: 600;
		letter-spacing: -0.02em;
	}
	.lines {
		width: 100%;
		margin-top: 16px;
		border-collapse: collapse;
		font-size: var(--text-sm);
	}
	.lines td {
		padding: 8px 0;
		border-bottom: 1px solid var(--border);
	}
	.lines .num {
		text-align: right;
		font-family: var(--font-mono);
	}
	.lines .total td {
		font-weight: 600;
		border-bottom: none;
	}
	.form {
		padding: 28px;
	}
	form,
	.form {
		display: flex;
		flex-direction: column;
		gap: 14px;
	}
	label {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	label span {
		font-size: var(--text-xs);
		font-weight: 500;
		color: var(--ink-2);
	}
	label .input {
		width: 100%;
	}
	.pay {
		height: 40px;
		justify-content: center;
		font-size: var(--text-md);
	}
	.error {
		color: var(--block);
		font-size: var(--text-sm);
	}
	.fine {
		line-height: 1.4;
	}
	.loading {
		padding: 48px;
	}
</style>
