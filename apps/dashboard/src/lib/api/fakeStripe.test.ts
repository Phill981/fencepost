import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import {
	FakeStripeApiError,
	TEST_CARDS,
	cardBrand,
	cardHint,
	cardPayload,
	checkoutTotals,
	fmtEurCents,
	formatCardNumber,
	formatExpiry,
	getCheckout,
	luhnValid,
	parseExpiry,
	payCheckout,
	taxCents,
	taxTreatment,
	testCard,
	validateCard
} from './fakeStripe';

afterEach(() => {
	envMock.PUBLIC_CONTROL_URL = '';
	vi.unstubAllGlobals();
});

const NOW = new Date(Date.UTC(2026, 9, 16));

describe('test cards', () => {
	it('covers the Stripe cards the flow documents', () => {
		const byNumber = Object.fromEntries(TEST_CARDS.map((c) => [c.number, c.behaviour]));
		expect(byNumber['4242424242424242']).toBe('succeeds');
		expect(byNumber['4000000000000002']).toBe('decline');
		expect(byNumber['4000002500003155']).toBe('authenticate');
		expect(byNumber['4000000000000341']).toBe('charge_fails');
		for (const c of TEST_CARDS) expect(luhnValid(c.number)).toBe(true);
	});

	it('recognises formatted numbers and explains what they do', () => {
		expect(testCard('4000 0025 0000 3155')?.behaviour).toBe('authenticate');
		expect(cardHint('4000 0025 0000 3155')).toContain('3-d secure');
		expect(cardHint('4000 0000 0000 0002')).toBe('Test card: declined.');
		expect(cardHint('4111 1111 1111 1111')).toContain('Not a Stripe test card');
		expect(cardHint('4242 4242 4242 4241')).toBe('Your card number is incorrect.');
		expect(cardHint('4242')).toBeNull();
	});

	it('formats like Stripe Elements', () => {
		expect(formatCardNumber('4242424242424242')).toBe('4242 4242 4242 4242');
		expect(formatCardNumber('4242-4242 42x')).toBe('4242 4242 42');
		expect(formatExpiry('1234')).toBe('12 / 34');
		expect(formatExpiry('1')).toBe('1');
		expect(cardBrand('5555 5555')).toBe('mastercard');
		expect(cardBrand('4000')).toBe('visa');
		expect(cardBrand('9999')).toBeNull();
	});

	it('parses expiry dates', () => {
		expect(parseExpiry('12 / 34')).toEqual({ month: 12, year: 2034 });
		expect(parseExpiry('01/2030')).toEqual({ month: 1, year: 2030 });
		expect(parseExpiry('13/30')).toBeNull();
		expect(parseExpiry('1/3')).toBeNull();
	});

	it('validates with Stripe wording', () => {
		const ok = { number: '4242 4242 4242 4242', expiry: '12 / 34', cvc: '123' };
		expect(validateCard(ok, NOW)).toEqual({});
		expect(validateCard({ ...ok, number: '' }, NOW).number).toBe('Your card number is incomplete.');
		expect(validateCard({ ...ok, number: '4242424242424241' }, NOW).number).toContain('incorrect');
		expect(validateCard({ ...ok, expiry: '09 / 26' }, NOW).expiry).toContain('in the past');
		expect(validateCard({ ...ok, expiry: '10 / 26' }, NOW)).toEqual({});
		expect(validateCard({ ...ok, cvc: '12' }, NOW).cvc).toContain('security code');
	});

	it('sends only digits and numeric dates to the gateway', () => {
		expect(cardPayload({ number: '4242 4242 4242 4242', expiry: '12 / 34', cvc: ' 123 ' })).toEqual(
			{
				number: '4242424242424242',
				exp_month: 12,
				exp_year: 2034,
				cvc: '123'
			}
		);
	});
});

describe('VAT estimate (mirrors services/plans.py)', () => {
	it('applies Austrian VAT, reverse charge and non-EU', () => {
		expect(taxTreatment('AT').ratePct).toBe(20);
		expect(taxTreatment('DE', 'DE123456789')).toMatchObject({ ratePct: 0, reverseCharge: true });
		expect(taxTreatment('DE', 'FR123456789').ratePct).toBe(20); // wrong prefix
		expect(taxTreatment('GR', 'EL123456789').reverseCharge).toBe(true);
		expect(taxTreatment('FR').label).toContain('estimate');
		expect(taxTreatment('US').ratePct).toBe(0);
	});

	it('rounds half up like the control plane', () => {
		expect(taxCents(7900, 20)).toBe(1580);
		expect(taxCents(5, 20)).toBe(1);
		expect(taxCents(-950, 20)).toBe(-190);
		expect(checkoutTotals(7900, 'AT')).toMatchObject({ vatCents: 1580, totalCents: 9480 });
		expect(checkoutTotals(7900, 'NL', 'NL123456789B01').totalCents).toBe(7900);
		expect(fmtEurCents(9480)).toBe('€94.80');
		expect(fmtEurCents(-950)).toBe('−€9.50');
	});
});

describe('hosted-page API', () => {
	it('refuses without a control plane', async () => {
		await expect(getCheckout('cs_1')).rejects.toBeInstanceOf(FakeStripeApiError);
	});

	it('surfaces Stripe-shaped card errors', async () => {
		envMock.PUBLIC_CONTROL_URL = 'http://control/';
		const fn = vi.fn(
			async () =>
				new Response(
					JSON.stringify({
						error: {
							type: 'card_error',
							code: 'card_declined',
							decline_code: 'generic_decline',
							message: 'Your card was declined.'
						}
					}),
					{ status: 402 }
				)
		);
		vi.stubGlobal('fetch', fn);
		const err = await payCheckout('cs_1', {
			email: 'a@b.co',
			name: '',
			country: 'AT',
			vat_id: '',
			card: cardPayload({ number: '4000000000000002', expiry: '12/34', cvc: '123' })
		}).catch((e: unknown) => e);
		expect(err).toBeInstanceOf(FakeStripeApiError);
		expect((err as FakeStripeApiError).declineCode).toBe('generic_decline');
		expect((err as FakeStripeApiError).message).toBe('Your card was declined.');
		expect(String((fn.mock.calls[0] as unknown[])[0])).toBe(
			'http://control/fake-stripe/api/checkout/cs_1/pay'
		);
	});
});
