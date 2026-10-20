/**
 * The selected org's plan and entitlements (`GET /api/v1/plan`).
 *
 * Unknown (no control plane, not loaded yet, or the call failed) means "do not
 * hint": the server stays the authority and answers a gated call with a 402
 * that the screen shows with the same upgrade link. In the standalone demo
 * (no control plane) every screen shows its demo data, so nothing is gated.
 */
import { call, hasControlPlane } from '$lib/api/request';
import { planAllows, requiredPlan, type FeatureKey, type PlanId } from './index';

export interface PlanView {
	planId: PlanId;
	plan: string;
	features: Record<FeatureKey, boolean>;
	trialPlan: PlanId;
	trialEndsAt: string | null;
	overagePer1mCents: number;
	commissionPct: number;
}

export const planState = $state({ view: null as PlanView | null, loaded: false });

let inflight: Promise<void> | null = null;

export function loadPlan(force = false): Promise<void> {
	if (!hasControlPlane()) {
		planState.loaded = true;
		return Promise.resolve();
	}
	if (inflight && !force) return inflight;
	inflight = call<PlanView>('GET', '/plan')
		.then((v) => {
			planState.view = v;
		})
		.catch(() => {
			planState.view = null;
		})
		.finally(() => {
			planState.loaded = true;
		});
	return inflight;
}

/** The plan the hint should name, or null when the feature is available (or unknown). */
export function lockedFor(feature: FeatureKey): PlanId | null {
	const v = planState.view;
	if (!v) return null;
	const allowed = v.features?.[feature] ?? planAllows(v.planId, feature);
	return allowed ? null : requiredPlan(feature);
}
