/**
 * The plan picked on the pricing page and what it leads to, end to end:
 *
 * - a visitor goes to `/signup?plan=<id>` (Free: `/signup`); the control
 *   plane stores the choice on the new org as `intended_plan`, so the sign-in
 *   link finishes in the wizard's plan step in whichever browser it is opened;
 * - a signed-in user goes to `/billing?checkout=<id>`, where the Billing
 *   screen opens that checkout at once (owner) or explains why not;
 * - the wizard's plan step decides between checkout, portal, "you're on the
 *   trial" and "nothing to pay" (`planStepAction`).
 *
 * Growth is the trial plan: a new org already runs it for 14 days without a
 * card, so its checkout is deferred to Billing (the trial-ending email and the
 * "Keep Growth" button) instead of being asked for during setup. Starter and
 * Agency are paid from day one. Plan ids come from `$lib/plans` (the control
 * plane's catalogue); a stored legacy `scale` reads as `agency`.
 */
import { PAID_PLANS, PLAN_IDS, TRIAL_PLAN, type PaidPlanId, type PlanId } from '$lib/plans';

export { PAID_PLANS, PLAN_IDS };

const LEGACY: Record<string, PlanId> = { scale: 'agency' };

/** A plan id from the server (possibly legacy), as a current id; unknown = Free. */
export function parsePlanId(raw: string | null | undefined): PlanId {
	return parsePlan(raw) ?? 'free';
}

/** The plan named in a query parameter, or null for anything else. */
export function parsePlan(raw: string | null | undefined): PlanId | null {
	const id = raw ? (LEGACY[raw] ?? raw) : raw;
	return id && (PLAN_IDS as readonly string[]).includes(id) ? (id as PlanId) : null;
}

export function isPaid(plan: PlanId | null): plan is PaidPlanId {
	return plan !== null && (PAID_PLANS as readonly string[]).includes(plan);
}

/** Where a pricing button sends a visitor. */
export function signupHref(plan: PlanId): string {
	return plan === 'free' ? '/signup' : `/signup?plan=${plan}`;
}

/** Where a pricing button sends someone who is already signed in. */
export function billingHref(plan: PlanId): string {
	return plan === 'free' ? '/billing' : `/billing?checkout=${plan}`;
}

export function planHref(plan: PlanId, signedIn: boolean): string {
	return signedIn ? billingHref(plan) : signupHref(plan);
}

/** What the wizard knows about the org from `/auth/me` (apps/control api/auth.py). */
export interface PlanOrg {
	/** Missing on an older control plane: treated as Free. */
	plan?: string;
	intended_plan?: string | null;
	trial_ends_at?: string | null;
	subscribed?: boolean;
	role: string;
}

export type PlanStepKind =
	/** Paid plan, no subscription yet: Checkout. */
	| 'checkout'
	/** The org already pays for a plan: changes go through the portal, never a second Checkout. */
	| 'portal'
	/** Growth while the Growth trial runs: nothing to pay now, upgrade any time. */
	| 'trial'
	/** Free: nothing to pay. */
	| 'free'
	/** Only an owner can buy; a member or admin finishes without a checkout. */
	| 'not-owner';

export function trialActive(
	org: Pick<PlanOrg, 'plan' | 'trial_ends_at' | 'subscribed'>,
	now: Date
) {
	return (
		parsePlan(org.plan) === TRIAL_PLAN &&
		!org.subscribed &&
		typeof org.trial_ends_at === 'string' &&
		Date.parse(org.trial_ends_at) > now.getTime()
	);
}

/** The plan the step shows first: the pricing-page choice, else the org's current plan. */
export function initialPlan(org: Pick<PlanOrg, 'plan' | 'intended_plan'>): PlanId {
	return parsePlan(org.intended_plan) ?? parsePlan(org.plan) ?? 'free';
}

export function planStepAction(org: PlanOrg, chosen: PlanId, now: Date = new Date()): PlanStepKind {
	if (org.role !== 'owner') return 'not-owner';
	if (org.subscribed) return 'portal';
	if (chosen === 'free') return 'free';
	if (chosen === TRIAL_PLAN && trialActive(org, now)) return 'trial';
	return 'checkout';
}
