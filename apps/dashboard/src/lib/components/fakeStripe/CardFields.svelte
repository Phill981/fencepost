<script lang="ts">
	import {
		TEST_CARDS,
		cardBrand,
		cardHint,
		formatCardNumber,
		formatExpiry,
		type CardErrors
	} from '$lib/api/fakeStripe';

	let {
		number = $bindable(''),
		expiry = $bindable(''),
		cvc = $bindable(''),
		errors = {}
	}: { number?: string; expiry?: string; cvc?: string; errors?: CardErrors } = $props();

	const brand = $derived(cardBrand(number));
	const hint = $derived(cardHint(number));
	let showCards = $state(false);

	function fill(n: string) {
		number = formatCardNumber(n);
		if (!expiry) expiry = '12 / 34';
		if (!cvc) cvc = '123';
		showCards = false;
	}
</script>

<fieldset class="card">
	<legend>Card information</legend>
	<div class="row">
		<input
			class="input mono num"
			inputmode="numeric"
			autocomplete="cc-number"
			placeholder="1234 1234 1234 1234"
			aria-label="Card number"
			aria-invalid={!!errors.number}
			value={number}
			oninput={(e) => (number = formatCardNumber(e.currentTarget.value))}
		/>
		{#if brand}<span class="brand mono">{brand}</span>{/if}
	</div>
	<div class="row split">
		<input
			class="input mono"
			inputmode="numeric"
			autocomplete="cc-exp"
			placeholder="MM / YY"
			aria-label="Expiration date"
			aria-invalid={!!errors.expiry}
			value={expiry}
			oninput={(e) => (expiry = formatExpiry(e.currentTarget.value))}
		/>
		<input
			class="input mono"
			inputmode="numeric"
			autocomplete="cc-csc"
			placeholder="CVC"
			maxlength="4"
			aria-label="CVC"
			aria-invalid={!!errors.cvc}
			bind:value={cvc}
		/>
	</div>
	{#each [errors.number, errors.expiry, errors.cvc].filter(Boolean) as msg (msg)}
		<p class="error">{msg}</p>
	{/each}
	{#if hint && !errors.number}<p class="hint muted">{hint}</p>{/if}
	<button type="button" class="link muted" onclick={() => (showCards = !showCards)}
		>{showCards ? 'Hide' : 'Show'} Stripe test cards</button
	>
	{#if showCards}
		<table class="data cards">
			<tbody>
				{#each TEST_CARDS as c (c.number)}
					<tr class="clickable" onclick={() => fill(c.number)}>
						<td class="mono">{formatCardNumber(c.number)}</td>
						<td>{c.description}</td>
					</tr>
				{/each}
			</tbody>
		</table>
		<p class="muted">Any future expiry date and any 3-digit CVC work.</p>
	{/if}
</fieldset>

<style>
	.card {
		border: none;
		padding: 0;
		margin: 0;
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	legend {
		font-size: var(--text-xs);
		color: var(--ink-2);
		margin-bottom: 4px;
	}
	.row {
		position: relative;
		display: flex;
		gap: 6px;
	}
	.row .input {
		width: 100%;
		height: 32px;
	}
	.split .input {
		flex: 1;
	}
	.brand {
		position: absolute;
		right: 8px;
		top: 8px;
		font-size: var(--text-xs);
		color: var(--ink-2);
		text-transform: uppercase;
	}
	.input[aria-invalid='true'] {
		border-color: var(--block);
	}
	.error {
		color: var(--block);
		font-size: var(--text-xs);
	}
	.link {
		background: none;
		border: none;
		padding: 0;
		text-align: left;
		text-decoration: underline;
		text-decoration-color: var(--rule);
		cursor: pointer;
	}
	.cards {
		margin-top: 4px;
	}
</style>
