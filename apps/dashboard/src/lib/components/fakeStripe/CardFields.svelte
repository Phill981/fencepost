<script lang="ts">
	import {
		TEST_CARDS,
		cardBrand,
		cardHint,
		formatCardNumber,
		formatExpiry,
		type CardErrors
	} from '$lib/api/fakeStripe';
	import { t } from '$lib/i18n';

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
	<legend>{t('fs.cardInfo')}</legend>
	<div class="row">
		<input
			class="input mono num"
			inputmode="numeric"
			autocomplete="cc-number"
			placeholder="1234 1234 1234 1234"
			aria-label={t('fs.cardNumber')}
			aria-invalid={!!errors.number}
			aria-describedby={errors.number ? 'card-err-number' : hint ? 'card-hint' : undefined}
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
			placeholder={t('fs.expiryPlaceholder')}
			aria-label={t('fs.expiry')}
			aria-invalid={!!errors.expiry}
			aria-describedby={errors.expiry ? 'card-err-expiry' : undefined}
			value={expiry}
			oninput={(e) => (expiry = formatExpiry(e.currentTarget.value))}
		/>
		<input
			class="input mono"
			inputmode="numeric"
			autocomplete="cc-csc"
			placeholder="CVC"
			maxlength="4"
			aria-label={t('fs.cvc')}
			aria-invalid={!!errors.cvc}
			aria-describedby={errors.cvc ? 'card-err-cvc' : undefined}
			bind:value={cvc}
		/>
	</div>
	{#each [['number', errors.number], ['expiry', errors.expiry], ['cvc', errors.cvc]].filter(([, m]) => m) as [field, msg] (field)}
		<p class="error" id="card-err-{field}">{msg}</p>
	{/each}
	{#if hint && !errors.number}<p class="hint muted" id="card-hint">{hint}</p>{/if}
	<button
		type="button"
		class="link muted"
		aria-expanded={showCards}
		onclick={() => (showCards = !showCards)}
		>{showCards ? t('fs.hideCards') : t('fs.showCards')}</button
	>
	{#if showCards}
		<table class="data cards">
			<tbody>
				{#each TEST_CARDS as c (c.number)}
					<tr class="clickable" onclick={() => fill(c.number)}>
						<td class="mono">
							<button
								type="button"
								class="card-pick"
								aria-label={t('fs.useCard', { number: formatCardNumber(c.number) })}
								onclick={(e) => {
									e.stopPropagation();
									fill(c.number);
								}}>{formatCardNumber(c.number)}</button
							>
						</td>
						<td>{c.description}</td>
					</tr>
				{/each}
			</tbody>
		</table>
		<p class="muted">{t('fs.anyExpiry')}</p>
	{/if}
</fieldset>

<style>
	.card-pick {
		font: inherit;
		color: inherit;
		background: none;
		border: none;
		padding: 0;
		cursor: pointer;
	}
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
