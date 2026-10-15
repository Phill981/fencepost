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
import { env } from '$env/dynamic/public';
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
		let detail = `control plane responded ${res.status}`;
		try {
			const j = (await res.json()) as { detail?: unknown };
			if (typeof j.detail === 'string') detail = j.detail;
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

/** URL of a Checkout Session for `plan`. Throws Error(server reason). */
export async function startCheckout(plan: PlanId): Promise<string> {
	return (await call<{ url: string }>('POST', '/billing/checkout', { plan })).url;
}

/** URL of a Customer Portal session; with `plan` it opens on confirming that change. */
export async function openPortal(plan?: PlanId): Promise<string> {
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
const PLAN_ORDER: PlanId[] = ['free', 'starter', 'growth', 'scale'];

export function fmtEur(cents: number, fraction = cents % 100 !== 0): string {
	return (
		'€' +
		(cents / 100).toLocaleString('en-US', {
			minimumFractionDigits: fraction ? 2 : 0,
			maximumFractionDigits: 2
		})
	);
}

export function fmtDay(iso: string): string {
	return new Date(iso).toLocaleDateString('en-GB', {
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

/** Overage cost for a number of decisions: €1 per started 100k over the included amount. */
export function overageCents(used: number, included: number, per100kCents = 100): number {
	const over = used - included;
	return over > 0 ? Math.ceil(over / 100_000) * per100kCents : 0;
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
		projectedOverageCents: overageCents(projected, b.includedRequests, b.overagePer100kCents)
	};
}

/** "Trial ends in 9 days · 24 Oct 2026", from the real trial_ends_at. */
export function trialCountdown(trialEndsAt: string | null, now: Date = new Date()) {
	if (!trialEndsAt) return null;
	const ms = Date.parse(trialEndsAt) - now.getTime();
	if (ms <= 0) return { days: 0, ended: true, label: 'Trial ended' };
	const days = Math.ceil(ms / DAY);
	const hours = Math.ceil(ms / 3_600_000);
	const when = fmtDay(trialEndsAt);
	const label =
		hours <= 24
			? `Trial ends in ${hours} hour${hours === 1 ? '' : 's'} · ${when}`
			: `Trial ends in ${days} days · ${when}`;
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
						title: 'Payment received',
						text: `${b.plan} is now active. A receipt is listed under Invoices.`
					}
				: {
						kind: 'info',
						title: 'Payment received',
						text: 'Waiting for Stripe to confirm the subscription. Refresh in a moment.'
					}
		);
	} else if (status === 'cancelled') {
		out.push({
			kind: 'info',
			title: 'Checkout cancelled',
			text: 'Nothing was charged and your plan is unchanged.'
		});
	}
	if (b.graceUntil) {
		const until = Date.parse(b.graceUntil);
		out.push(
			until > now.getTime() && !b.sitesSuspended
				? {
						kind: 'warn',
						title: 'Payment failed',
						text: `Your last payment did not go through. Update your card by ${fmtDay(b.graceUntil)} (grace period) or your sites stop being protected.`
					}
				: {
						kind: 'block',
						title: 'Sites suspended',
						text: 'The grace period after a failed payment is over. Pay the open invoice in Manage billing to resume protection.'
					}
		);
	} else if (sub && (sub.status === 'past_due' || sub.status === 'unpaid')) {
		out.push({
			kind: 'warn',
			title: 'Payment failed',
			text: 'Your last payment did not go through. Update your card in Manage billing.'
		});
	} else if (b.sitesSuspended) {
		out.push({
			kind: 'block',
			title: 'Sites suspended',
			text: 'At least one site is suspended (spend cap reached or payment missing).'
		});
	}
	if (sub?.cancelAtPeriodEnd && sub.currentPeriodEnd) {
		out.push({
			kind: 'info',
			title: 'Plan ends at period end',
			text: `${b.plan} stays active until ${fmtDay(sub.currentPeriodEnd)}, then the org moves to Free. Resume in Manage billing.`
		});
	}
	const trial = trialCountdown(b.trialEndsAt, now);
	if (!sub && trial && !trial.ended && trial.days <= 3) {
		out.push({
			kind: 'warn',
			title: 'Trial ending soon',
			text: `${trial.label}. Choose a plan to keep ${b.plan} features; otherwise the org moves to Free.`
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
				? gate({ label: 'Current plan', kind: 'current', primary: false })
				: gate({ label: 'After trial', kind: 'none', primary: false });
		}
		return gate({ label: 'Cancel plan', kind: 'portal', primary: false });
	}
	if (live) {
		if (plan.id === b.planId)
			return gate({ label: 'Current plan', kind: 'current', primary: false });
		return gate({ label: up ? 'Upgrade' : 'Downgrade', kind: 'portal', primary: up });
	}
	// No subscription (trial or free): every paid plan goes through Checkout.
	if (plan.id === b.planId)
		return gate({ label: `Keep ${plan.name}`, kind: 'checkout', primary: true });
	return gate({ label: up ? 'Upgrade' : 'Choose', kind: 'checkout', primary: up });
}

/** The status query param, read once and stripped from the URL by the page. */
export function returnStatus(search: string): 'success' | 'cancelled' | 'portal' | null {
	const s = new URLSearchParams(search).get('status');
	return s === 'success' || s === 'cancelled' || s === 'portal' ? s : null;
}
