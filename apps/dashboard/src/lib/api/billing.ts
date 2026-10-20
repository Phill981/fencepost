/**
 * Billing screen: data, purchase actions and the view logic behind them.
 *
 * Like `./region.ts`, the mock is served ONLY when no control plane is
 * configured (standalone demo, `demo: true`); on a real deployment a failed
 * load is an honest "unavailable" state and a failed action throws with the
 * server's reason. Checkout and "Manage billing" leave the dashboard for
 * Stripe's hosted pages (or the offline FakeStripe's under /fake-stripe/…),
 * which come back to /billing?status=success|cancelled|portal.
 */
import { intlTag } from '$lib/i18n/locale.svelte';
import { serverErrorText } from '$lib/i18n/server';
import { t } from '$lib/i18n/translate';
import { fmtMoney } from '$lib/utils/format';
import { env } from '$env/dynamic/public';
import { parsePlan } from '$lib/onboarding/plan';
import { OVERAGE_CENTS_PER_1M, PLAN_IDS, type PaidPlanId } from '$lib/plans';
import type { BillingInfo, PlanId, PlanOption } from '../types';
import { csrfHeaders } from './csrf';
import * as mock from './mock';
import { withSite } from './site';

const TIMEOUT_MS = 5000;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

export function hasControlPlane(): boolean {
	return baseUrl() !== '';
}

export const UNAVAILABLE = 'Billing could not be loaded. Try again in a moment.';

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
	const res = await fetch(`${baseUrl()}/api/v1${withSite(path)}`, {
		method,
		signal: AbortSignal.timeout(TIMEOUT_MS),
		credentials: 'include',
		headers: {
			'content-type': 'application/json',
			accept: 'application/json',
			...csrfHeaders(method)
		},
		body: body === undefined ? undefined : JSON.stringify(body)
	});
	if (!res.ok) {
		let detail = t('common.answered', { status: String(res.status) });
		try {
			const j = (await res.json()) as { detail?: unknown };
			if (typeof j.detail === 'string') detail = j.detail;
			detail = serverErrorText(j) ?? detail;
		} catch {
			/* keep the status message */
		}
		throw new Error(detail);
	}
	return (await res.json()) as T;
}

/** The billing view, or null when the control plane could not be reached. */
export async function fetchBilling(): Promise<BillingInfo | null> {
	if (!hasControlPlane()) return mock.getBilling();
	try {
		return await call<BillingInfo>('GET', '/billing');
	} catch {
		return null;
	}
}

/**
 * URL of a Checkout Session for `plan`. Throws Error(server reason).
 * `returnTo` is where Checkout's "← Back" lands: Billing (`?status=cancelled&plan=`)
 * or the onboarding wizard's plan step (`/onboarding?status=cancelled`).
 */
export async function startCheckout(
	plan: PaidPlanId,
	returnTo: 'billing' | 'onboarding' = 'billing'
): Promise<string> {
	return (await call<{ url: string }>('POST', '/billing/checkout', { plan, return_to: returnTo }))
		.url;
}

/** URL of a Customer Portal session; with `plan` it opens on confirming that change. */
export async function openPortal(plan?: PaidPlanId): Promise<string> {
	return (await call<{ url: string }>('POST', '/billing/portal', plan ? { plan } : {})).url;
}

export async function saveSpendCap(spendCapCents: number | null): Promise<number | null> {
	return (
		await call<{ spendCapCents: number | null }>('PUT', '/billing/spend-cap', { spendCapCents })
	).spendCapCents;
}

/* ------------------------------------------------------------------ */
/* View logic (unit-tested)                                             */
/* ------------------------------------------------------------------ */

const DAY = 86_400_000;
const PLAN_ORDER: readonly PlanId[] = PLAN_IDS;

export function fmtEur(cents: number, fraction = cents % 100 !== 0): string {
	return fmtMoney(cents / 100, 'EUR', {
		minimumFractionDigits: fraction ? 2 : 0,
		maximumFractionDigits: 2
	});
}

export function fmtDay(iso: string): string {
	return new Date(iso).toLocaleDateString(intlTag(), {
		day: 'numeric',
		month: 'short',
		year: 'numeric',
		timeZone: 'UTC'
	});
}

export function usagePct(b: Pick<BillingInfo, 'usedRequests' | 'includedRequests'>): number {
	if (b.includedRequests <= 0) return 0;
	return Math.round((b.usedRequests / b.includedRequests) * 100);
}

/**
 * Overage cost for a number of requests (decisions) over the included amount:
 * `per1mCents` per additional 1M, pro-rated and rounded up to the cent, the
 * same as services/plans.py overage_cost_cents.
 */
export function overageCents(
	used: number,
	included: number,
	per1mCents: number = OVERAGE_CENTS_PER_1M
): number {
	const over = used - included;
	return over > 0 ? Math.ceil((over * per1mCents) / 1_000_000) : 0;
}

/**
 * Month-end projection from the pace so far (linear, UTC month). An estimate
 * shown as such; the invoice counts what was actually used.
 */
export function projectMonth(b: BillingInfo, now: Date = new Date()) {
	const start = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1);
	const end = Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 1);
	const elapsed = Math.max((now.getTime() - start) / (end - start), 1 / 31);
	const projected = Math.round(b.usedRequests / elapsed);
	return {
		projectedRequests: projected,
		projectedOverageCents:
			b.planId === 'free'
				? 0
				: overageCents(projected, b.includedRequests, b.overagePer1mCents ?? OVERAGE_CENTS_PER_1M)
	};
}

/** "Trial ends in 9 days · 24 Oct 2026", from the real trial_ends_at. */
export function trialCountdown(trialEndsAt: string | null, now: Date = new Date()) {
	if (!trialEndsAt) return null;
	const ms = Date.parse(trialEndsAt) - now.getTime();
	if (ms <= 0) return { days: 0, ended: true, label: t('billing.trialEnded') };
	const days = Math.ceil(ms / DAY);
	const hours = Math.ceil(ms / 3_600_000);
	const when = fmtDay(trialEndsAt);
	const label =
		hours <= 24
			? t('billing.trialHours', { count: hours, when })
			: t('billing.trialDays', { count: days, when });
	return { days, ended: false, label };
}

export type BannerKind = 'success' | 'info' | 'warn' | 'block';
export interface Banner {
	kind: BannerKind;
	title: string;
	text: string;
}

/** Banners for the return from Checkout/portal (`status` query param) and the account state. */
export function banners(b: BillingInfo, status: string | null, now: Date = new Date()): Banner[] {
	const out: Banner[] = [];
	const sub = b.subscription;
	if (status === 'success') {
		out.push(
			sub && sub.status === 'active'
				? {
						kind: 'success',
						title: t('billing.paymentReceived'),
						text: t('billing.nowActive', { plan: b.plan })
					}
				: {
						kind: 'info',
						title: t('billing.paymentReceived'),
						text: t('billing.waitingStripe')
					}
		);
	} else if (status === 'cancelled') {
		out.push({
			kind: 'info',
			title: t('billing.checkoutCancelled'),
			text: t('billing.nothingCharged')
		});
	}
	if (b.graceUntil) {
		const until = Date.parse(b.graceUntil);
		out.push(
			until > now.getTime() && !b.sitesSuspended
				? {
						kind: 'warn',
						title: t('billing.paymentFailed'),
						text: t('billing.graceText', { date: fmtDay(b.graceUntil) })
					}
				: {
						kind: 'block',
						title: t('billing.sitesSuspended'),
						text: t('billing.graceOver')
					}
		);
	} else if (sub && (sub.status === 'past_due' || sub.status === 'unpaid')) {
		out.push({
			kind: 'warn',
			title: t('billing.paymentFailed'),
			text: t('billing.pastDue')
		});
	} else if (b.sitesSuspended) {
		out.push({
			kind: 'block',
			title: t('billing.sitesSuspended'),
			text: t('billing.someSuspended')
		});
	}
	if (sub?.cancelAtPeriodEnd && sub.currentPeriodEnd) {
		out.push({
			kind: 'info',
			title: t('billing.endsAtPeriod'),
			text: t('billing.endsAtPeriodText', { plan: b.plan, date: fmtDay(sub.currentPeriodEnd) })
		});
	}
	const trial = trialCountdown(b.trialEndsAt, now);
	if (!sub && trial && !trial.ended && trial.days <= 3) {
		out.push({
			kind: 'warn',
			title: t('billing.trialSoon'),
			text: t('billing.trialSoonText', { trial: trial.label, plan: b.plan })
		});
	}
	return out;
}

export interface PlanAction {
	label: string;
	kind: 'current' | 'checkout' | 'portal' | 'none';
	primary: boolean;
	disabled: boolean;
	reason: string | null;
}

export function planRank(id: PlanId): number {
	return PLAN_ORDER.indexOf(id);
}

/** What the button of a plan in the comparison does for this org and viewer. */
export function planAction(b: BillingInfo, plan: PlanOption): PlanAction {
	const sub = b.subscription;
	const live = sub !== null && sub.status !== 'canceled';
	const gate = (a: Omit<PlanAction, 'disabled' | 'reason'>): PlanAction =>
		a.kind === 'current' || a.kind === 'none' || b.canManage
			? { ...a, disabled: a.kind === 'current' || a.kind === 'none', reason: null }
			: { ...a, disabled: true, reason: b.manageReason };
	const up = planRank(plan.id) > planRank(b.planId);

	if (plan.id === 'free') {
		if (!live) {
			return b.planId === 'free'
				? gate({ label: t('billing.act.current'), kind: 'current', primary: false })
				: gate({ label: t('billing.act.afterTrial'), kind: 'none', primary: false });
		}
		return gate({ label: t('billing.act.cancel'), kind: 'portal', primary: false });
	}
	if (live) {
		if (plan.id === b.planId)
			return gate({ label: t('billing.act.current'), kind: 'current', primary: false });
		return gate({
			label: up ? t('billing.act.upgrade') : t('billing.act.downgrade'),
			kind: 'portal',
			primary: up
		});
	}
	// No subscription (trial or free): every paid plan goes through Checkout.
	if (plan.id === b.planId)
		return gate({
			label: t('billing.act.keep', { plan: plan.name }),
			kind: 'checkout',
			primary: true
		});
	return gate({
		label: up ? t('billing.act.upgrade') : t('billing.act.choose'),
		kind: 'checkout',
		primary: up
	});
}

/** The status query param, read once and stripped from the URL by the page. */
export function returnStatus(search: string): 'success' | 'cancelled' | 'portal' | null {
	const s = new URLSearchParams(search).get('status');
	return s === 'success' || s === 'cancelled' || s === 'portal' ? s : null;
}

/** The plan a cancelled Checkout came back with (`?status=cancelled&plan=`), kept selected. */
export function returnPlan(search: string): PlanId | null {
	return parsePlan(new URLSearchParams(search).get('plan'));
}

/** `/billing?checkout=<plan>`: the plan a pricing-page button asked to buy. */
export function requestedCheckout(search: string): PlanId | null {
	return parsePlan(new URLSearchParams(search).get('checkout'));
}

export interface CheckoutIntent {
	/** 'checkout' / 'portal' leave the page at once; 'none' shows the banner only. */
	kind: 'checkout' | 'portal' | 'none';
	plan: PlanId;
	banner: Banner | null;
}

/**
 * What `/billing?checkout=<plan>` does for this org and viewer: open the
 * checkout (owner, no subscription), the portal on that plan (already
 * subscribed: never a second checkout), or explain why nothing opens.
 */
export function checkoutIntent(b: BillingInfo, plan: PlanId): CheckoutIntent {
	const name = b.plans.find((p) => p.id === plan)?.name ?? plan;
	const sub = b.subscription;
	const live = sub !== null && sub.status !== 'canceled';
	const info = (text: string): CheckoutIntent => ({
		kind: 'none',
		plan,
		banner: { kind: 'info', title: t('billing.checkoutTitle', { plan: name }), text }
	});
	if (plan === 'free') return info(t('billing.checkoutFree'));
	if (!b.canManage) return info(b.manageReason ?? t('billing.checkoutOwnerOnly'));
	if (live) {
		if (plan === b.planId) return info(t('billing.checkoutAlready', { plan: name }));
		return { kind: 'portal', plan, banner: null };
	}
	return { kind: 'checkout', plan, banner: null };
}
