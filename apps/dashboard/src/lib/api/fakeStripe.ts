/**
 * The offline Stripe's hosted pages (/fake-stripe/checkout/:id, /fake-stripe/portal/:id).
 *
 * Only reachable while the control plane runs FakeStripe (no
 * FENCEPOST_STRIPE_SECRET_KEY) in dev/test; going live replaces these pages
 * with Stripe's own Checkout and Customer Portal. The control plane decides
 * every outcome (apps/control services/fake_stripe.py); the helpers here only
 * mirror its validation and VAT rule for instant feedback while typing.
 */
import type { MessageKey } from '$lib/i18n/catalogue';
import { t } from '$lib/i18n/translate';
import { countryName, fmtMoney } from '$lib/utils/format';
import { env } from '$env/dynamic/public';

const TIMEOUT_MS = 5000;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

/* ------------------------------------------------------------------ */
/* Test cards (https://docs.stripe.com/testing)                         */
/* ------------------------------------------------------------------ */

export type CardBehaviour =
	'succeeds' | 'authenticate' | 'decline' | 'insufficient_funds' | 'charge_fails';

export interface TestCard {
	number: string;
	brand: 'visa' | 'mastercard';
	behaviour: CardBehaviour;
	description: string;
}

/** The description follows the UI language (a getter). */
function card(
	number: string,
	brand: TestCard['brand'],
	behaviour: CardBehaviour,
	key: MessageKey
): TestCard {
	return {
		number,
		brand,
		behaviour,
		get description() {
			return t(key);
		}
	};
}

export const TEST_CARDS: TestCard[] = [
	card('4242424242424242', 'visa', 'succeeds', 'fs.card.succeeds'),
	card('4000002500003155', 'visa', 'authenticate', 'fs.card.authenticate'),
	card('4000000000000002', 'visa', 'decline', 'fs.card.decline'),
	card('4000000000009995', 'visa', 'insufficient_funds', 'fs.card.insufficient'),
	card('4000000000000341', 'visa', 'charge_fails', 'fs.card.chargeFails'),
	card('5555555555554444', 'mastercard', 'succeeds', 'fs.card.mastercard')
];

export function digits(s: string): string {
	return s.replace(/\D/g, '');
}

export function luhnValid(number: string): boolean {
	const d = digits(number);
	if (d.length < 12) return false;
	let sum = 0;
	for (let i = 0; i < d.length; i++) {
		let n = Number(d[d.length - 1 - i]);
		if (i % 2 === 1) {
			n *= 2;
			if (n > 9) n -= 9;
		}
		sum += n;
	}
	return sum % 10 === 0;
}

/** "4242424242424242" -> "4242 4242 4242 4242" (max 19 digits). */
export function formatCardNumber(input: string): string {
	return digits(input)
		.slice(0, 19)
		.replace(/(\d{4})(?=\d)/g, '$1 ');
}

export function cardBrand(number: string): 'visa' | 'mastercard' | 'amex' | null {
	const d = digits(number);
	if (/^4/.test(d)) return 'visa';
	if (/^(5[1-5]|2[2-7])/.test(d)) return 'mastercard';
	if (/^3[47]/.test(d)) return 'amex';
	return null;
}

export function testCard(number: string): TestCard | null {
	const d = digits(number);
	return TEST_CARDS.find((c) => c.number === d) ?? null;
}

/** "12/34", "1234", "12 / 2034" -> {month, year}; null when not a date. */
export function parseExpiry(input: string): { month: number; year: number } | null {
	const d = digits(input);
	if (d.length !== 4 && d.length !== 6) return null;
	const month = Number(d.slice(0, 2));
	const year = d.length === 4 ? 2000 + Number(d.slice(2)) : Number(d.slice(2));
	if (month < 1 || month > 12) return null;
	return { month, year };
}

/** "1" -> "1", "123" -> "12 / 3" while typing. */
export function formatExpiry(input: string): string {
	const d = digits(input).slice(0, 4);
	return d.length > 2 ? `${d.slice(0, 2)} / ${d.slice(2)}` : d;
}

export interface CardForm {
	number: string;
	expiry: string;
	cvc: string;
}

export type CardErrors = Partial<Record<keyof CardForm, string>>;

/** Client-side checks with Stripe's wording; the server re-checks everything. */
export function validateCard(form: CardForm, now: Date = new Date()): CardErrors {
	const errors: CardErrors = {};
	const number = digits(form.number);
	if (!number) errors.number = t('fs.numIncomplete');
	else if (!luhnValid(number)) errors.number = t('fs.numIncorrect');
	const exp = parseExpiry(form.expiry);
	if (!exp) errors.expiry = t('fs.expIncomplete');
	else if (
		exp.year < now.getUTCFullYear() ||
		(exp.year === now.getUTCFullYear() && exp.month < now.getUTCMonth() + 1)
	)
		errors.expiry = t('fs.expPast');
	if (!/^\d{3,4}$/.test(form.cvc.trim())) errors.cvc = t('fs.cvcIncomplete');
	return errors;
}

/** Hint under the number field: what this test card will do, or the test-mode rule. */
export function cardHint(number: string): string | null {
	const d = digits(number);
	if (d.length < 16) return null;
	const found = testCard(d);
	if (found) return t('fs.testCard', { description: found.description.toLowerCase() });
	return luhnValid(d) ? t('fs.notTestCard') : t('fs.numIncorrect');
}

export function cardPayload(form: CardForm) {
	const exp = parseExpiry(form.expiry);
	return {
		number: digits(form.number),
		exp_month: exp?.month ?? '',
		exp_year: exp?.year ?? '',
		cvc: form.cvc.trim()
	};
}

/* ------------------------------------------------------------------ */
/* VAT estimate — mirrors apps/control services/plans.py tax_treatment  */
/* ------------------------------------------------------------------ */

export const SELLER_COUNTRY = 'AT';
export const EU_COUNTRIES = new Set(
	'AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK'.split(' ')
);

export const COUNTRIES: { code: string; name: string }[] = [
	['AT', 'Austria'],
	['BE', 'Belgium'],
	['BG', 'Bulgaria'],
	['HR', 'Croatia'],
	['CY', 'Cyprus'],
	['CZ', 'Czechia'],
	['DK', 'Denmark'],
	['EE', 'Estonia'],
	['FI', 'Finland'],
	['FR', 'France'],
	['DE', 'Germany'],
	['GR', 'Greece'],
	['HU', 'Hungary'],
	['IE', 'Ireland'],
	['IT', 'Italy'],
	['LV', 'Latvia'],
	['LT', 'Lithuania'],
	['LU', 'Luxembourg'],
	['MT', 'Malta'],
	['NL', 'Netherlands'],
	['PL', 'Poland'],
	['PT', 'Portugal'],
	['RO', 'Romania'],
	['SK', 'Slovakia'],
	['SI', 'Slovenia'],
	['ES', 'Spain'],
	['SE', 'Sweden'],
	['NO', 'Norway'],
	['CH', 'Switzerland'],
	['GB', 'United Kingdom'],
	['US', 'United States'],
	['CA', 'Canada'],
	['AU', 'Australia']
].map(([code, name]) => ({
	code,
	get name() {
		return countryName(code, name);
	}
}));

export function normalizeVatId(vatId: string): string {
	return vatId.replace(/[\s.-]/g, '').toUpperCase();
}

export function vatIdValid(country: string, vatId: string): boolean {
	const v = normalizeVatId(vatId);
	const prefix = country.toUpperCase() === 'GR' ? 'EL' : country.toUpperCase();
	return /^[A-Z]{2}[0-9A-Z]{2,13}$/.test(v) && v.startsWith(prefix);
}

export interface TaxTreatment {
	ratePct: number;
	label: string;
	reverseCharge: boolean;
}

export function taxTreatment(country: string, vatId = ''): TaxTreatment {
	const c = country.toUpperCase();
	const v = normalizeVatId(vatId);
	if (c === SELLER_COUNTRY) return { ratePct: 20, label: t('fs.taxAt'), reverseCharge: false };
	if (EU_COUNTRIES.has(c)) {
		if (v && vatIdValid(c, v))
			return {
				ratePct: 0,
				label: t('fs.taxReverse'),
				reverseCharge: true
			};
		return { ratePct: 20, label: t('fs.taxEu'), reverseCharge: false };
	}
	return {
		ratePct: 0,
		label: t('fs.taxNonEu'),
		reverseCharge: false
	};
}

/** VAT on a net amount, half up to the cent (same rounding as the control plane). */
export function taxCents(netCents: number, ratePct: number): number {
	const sign = netCents < 0 ? -1 : 1;
	return sign * Math.floor((Math.abs(netCents) * ratePct + 50) / 100);
}

export function checkoutTotals(netCents: number, country: string, vatId = '') {
	const tax = taxTreatment(country, vatId);
	const vat = taxCents(netCents, tax.ratePct);
	return { netCents, vatCents: vat, totalCents: netCents + vat, tax };
}

export function fmtEurCents(cents: number): string {
	const sign = cents < 0 ? '−' : '';
	return sign + fmtMoney(Math.abs(cents) / 100, 'EUR', { minimumFractionDigits: 2 });
}

/* ------------------------------------------------------------------ */
/* Hosted-page API                                                      */
/* ------------------------------------------------------------------ */

export class FakeStripeApiError extends Error {
	constructor(
		message: string,
		public code: string,
		public status: number,
		public param?: string,
		public declineCode?: string
	) {
		super(message);
	}
}

/** The gateway's Stripe-style error codes in the reader's language (English message otherwise). */
const GATEWAY_ERRORS: Record<string, MessageKey> = {
	incomplete_number: 'fs.numIncomplete',
	incorrect_number: 'fs.numIncorrect',
	invalid_expiry_month: 'fs.expIncomplete',
	invalid_expiry_year: 'fs.expPast',
	incomplete_cvc: 'fs.cvcIncomplete',
	payment_intent_authentication_failure: 'fs.err.authFailed',
	setup_intent_authentication_failure: 'fs.err.authFailed',
	checkout_session_inactive: 'fs.err.checkoutInactive',
	portal_session_expired: 'fs.err.portalExpired',
	no_subscription: 'fs.err.noSubscription',
	email_invalid: 'fs.err.emailInvalid',
	country_invalid: 'fs.err.countryInvalid',
	subscription_inactive: 'fs.err.subscriptionInactive',
	subscription_canceled: 'fs.err.subscriptionCanceled',
	invoice_not_open: 'fs.err.invoiceNotOpen',
	resource_missing: 'fs.err.missing'
};

export function gatewayErrorText(
	e: { code?: string; decline_code?: string; message?: string } | undefined
): string | null {
	if (!e?.code) return null;
	if (e.code === 'card_declined') {
		if (e.decline_code === 'insufficient_funds') return t('fs.err.insufficient');
		if (e.decline_code === 'test_mode_live_card') return t('fs.notTestCard');
		return t('fs.err.declined');
	}
	if (e.code === 'tax_id_invalid') {
		const country = /valid (\w+) VAT/.exec(e.message ?? '')?.[1] ?? '';
		return t('fs.err.taxIdInvalid', { country });
	}
	const key = GATEWAY_ERRORS[e.code];
	return key ? t(key) : null;
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
	const base = baseUrl();
	if (!base) throw new FakeStripeApiError(t('fs.err.noControl'), 'no_control', 0);
	let res: Response;
	try {
		res = await fetch(`${base}/fake-stripe/api${path}`, {
			method,
			signal: AbortSignal.timeout(TIMEOUT_MS),
			headers: { 'content-type': 'application/json', accept: 'application/json' },
			body: body === undefined ? undefined : JSON.stringify(body)
		});
	} catch {
		throw new FakeStripeApiError(t('fs.err.network'), 'network', 0);
	}
	const data = (await res.json().catch(() => ({}))) as {
		error?: { message?: string; code?: string; param?: string; decline_code?: string };
		detail?: string;
	};
	if (!res.ok) {
		const e = data.error;
		throw new FakeStripeApiError(
			gatewayErrorText(e) ??
				e?.message ??
				(typeof data.detail === 'string'
					? data.detail
					: t('fs.err.status', { status: String(res.status) })),
			e?.code ?? 'error',
			res.status,
			e?.param,
			e?.decline_code
		);
	}
	return data as T;
}

export interface CheckoutView {
	id: string;
	status: 'open' | 'complete' | 'expired';
	plan: string;
	planName: string;
	unitAmountCents: number;
	currency: string;
	includedDecisions: number;
	maxSites: number | null;
	email: string | null;
	country: string;
	vatId: string | null;
	successUrl: string;
	cancelUrl: string;
	requiresAction: boolean;
	expiresAt: string;
	testMode: true;
}

export type PayResult =
	| { status: 'complete'; redirectUrl: string }
	| { status: 'requires_action'; nextAction: 'three_d_secure' };

export interface CheckoutPayBody {
	email: string;
	name: string;
	country: string;
	vat_id: string;
	card: ReturnType<typeof cardPayload>;
}

export const getCheckout = (id: string) =>
	call<CheckoutView>('GET', `/checkout/${encodeURIComponent(id)}`);
export const payCheckout = (id: string, body: CheckoutPayBody) =>
	call<PayResult>('POST', `/checkout/${encodeURIComponent(id)}/pay`, body);
export const authenticateCheckout = (id: string, approve: boolean) =>
	call<PayResult>('POST', `/checkout/${encodeURIComponent(id)}/authenticate`, { approve });

export interface PortalInvoice {
	id: string;
	number: string;
	date: string | null;
	status: string;
	totalCents: number;
	amountDueCents: number;
	url: string | null;
	billingReason: string | null;
}

export interface PortalPlan {
	id: string;
	name: string;
	priceCents: number;
	includedDecisions: number;
	maxSites: number | null;
}

export interface PortalView {
	id: string;
	returnUrl: string;
	flow: {
		type: 'subscription_update_confirm';
		subscription_update_confirm: { subscription: string; plan: string };
	} | null;
	testMode: true;
	customer: {
		email: string | null;
		name: string | null;
		country: string | null;
		vatId: string | null;
		balanceCents: number;
	};
	tax: { ratePct: number; label: string; reverseCharge: boolean };
	paymentMethod: { brand: string; last4: string; exp_month: number; exp_year: number } | null;
	subscription: {
		id: string;
		plan: string;
		status: string;
		cancelAtPeriodEnd: boolean;
		currentPeriodEnd: string | null;
		unitAmountCents: number;
	} | null;
	invoices: PortalInvoice[];
	plans: PortalPlan[];
	requiresAction: boolean;
}

export interface PlanPreview {
	plan: string;
	current_plan: string;
	direction: 'upgrade' | 'downgrade' | 'none';
	credit_cents: number;
	charge_cents: number;
	net_cents: number;
	tax_rate_pct: number | null;
	tax_label: string;
	amount_due_now_cents: number;
	credit_to_balance_cents: number;
	next_invoice_cents: number;
	next_invoice_at: string | null;
	estimate: true;
}

const p = (id: string) => `/portal/${encodeURIComponent(id)}`;

export const getPortal = (id: string) => call<PortalView>('GET', p(id));
export const previewPlan = (id: string, plan: string) =>
	call<PlanPreview>('POST', `${p(id)}/preview`, { plan });
export const changePlan = (id: string, plan: string) =>
	call<unknown>('POST', `${p(id)}/plan`, { plan });
export const cancelAtPeriodEnd = (id: string) => call<unknown>('POST', `${p(id)}/cancel`);
export const resumeSubscription = (id: string) => call<unknown>('POST', `${p(id)}/resume`);
export const updateCard = (id: string, card: ReturnType<typeof cardPayload>) =>
	call<{ status: 'succeeded' | 'requires_action' }>('POST', `${p(id)}/payment-method`, { card });
export const authenticatePortal = (id: string, approve: boolean) =>
	call<{ status: 'succeeded' }>('POST', `${p(id)}/authenticate`, { approve });
export const payInvoice = (id: string, invoiceId: string) =>
	call<{ status: 'paid' }>('POST', `${p(id)}/invoices/${encodeURIComponent(invoiceId)}/pay`);
export const advancePeriod = (id: string) => call<unknown>('POST', `${p(id)}/test/advance-period`);
