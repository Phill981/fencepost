/**
 * The plan catalogue and feature matrix, as the control plane defines them.
 *
 * `catalog.json` is generated from apps/control `services/plans.py`
 * (`uv run python -m fencepost_control.services.plans > …/catalog.json`) and a
 * control-plane test fails when it drifts, so the pricing page (built without
 * a control plane) and the product screens show the same numbers. The live
 * gates are the server's: screens read the org's entitlements from
 * `/api/v1/plan` (`./store.svelte.ts`) and only render the answer.
 */
import raw from './catalog.json';

export type PlanId = 'free' | 'starter' | 'growth' | 'agency';
export type PaidPlanId = Exclude<PlanId, 'free'>;
export type FeatureKey =
	| 'enforce'
	| 'analytics_export'
	| 'alerts'
	| 'pay_per_crawl'
	| 'benchmarks'
	| 'portfolio'
	| 'white_label'
	| 'sla'
	| 'eu_compute';

export interface CatalogPlan {
	id: PlanId;
	name: string;
	price_eur: number;
	/** "from 399 €": the entry price of a negotiated tier. */
	price_from: boolean;
	max_sites: number | null;
	/** Classified requests (decisions) per month. */
	included_requests: number;
	audience: string;
	features: Record<FeatureKey, boolean>;
}

export interface CatalogFeature {
	key: FeatureKey;
	min_plan: PlanId;
	/** `note`: a promise in the copy (SLA, dedicated EU compute), nothing to enforce. */
	kind: 'feature' | 'note';
	label: string;
}

export interface Catalog {
	plans: CatalogPlan[];
	features: CatalogFeature[];
	paid_plans: PaidPlanId[];
	trial_plan: PlanId;
	trial_days: number;
	overage_cents_per_1m: number;
	commission_pct: number;
}

export const CATALOG = raw as Catalog;

export const PLAN_IDS: readonly PlanId[] = CATALOG.plans.map((p) => p.id);
export const PAID_PLANS: readonly PaidPlanId[] = CATALOG.paid_plans;
export const FEATURE_KEYS: readonly FeatureKey[] = CATALOG.features.map((f) => f.key);
export const TRIAL_PLAN: PlanId = CATALOG.trial_plan;
export const TRIAL_DAYS: number = CATALOG.trial_days;
export const OVERAGE_CENTS_PER_1M: number = CATALOG.overage_cents_per_1m;
export const COMMISSION_PCT: number = CATALOG.commission_pct;

export function catalogPlan(id: PlanId): CatalogPlan {
	return CATALOG.plans.find((p) => p.id === id)!;
}

/** The lowest plan that has `feature`. */
export function requiredPlan(feature: FeatureKey): PlanId {
	return CATALOG.features.find((f) => f.key === feature)!.min_plan;
}

export function planRank(id: PlanId): number {
	return PLAN_IDS.indexOf(id);
}

export function planAllows(plan: PlanId, feature: FeatureKey): boolean {
	return planRank(plan) >= planRank(requiredPlan(feature));
}

/** Where an upgrade hint leads: Billing, opening that plan's checkout. Never a dead end. */
export function upgradeHref(plan: PlanId): string {
	return plan === 'free' ? '/billing' : `/billing?checkout=${plan}`;
}

/** The 402 the control plane answers for a gated call (services/plans.py plan_required_detail). */
export interface PlanGate {
	error: 'plan_required';
	feature: FeatureKey;
	plan: PlanId;
	required_plan: PlanId;
	message: string;
	upgrade_url: string;
}

export function planGateOf(detail: unknown): PlanGate | null {
	if (!detail || typeof detail !== 'object') return null;
	const d = detail as Partial<PlanGate>;
	return d.error === 'plan_required' && typeof d.required_plan === 'string'
		? (d as PlanGate)
		: null;
}
