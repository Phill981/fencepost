import { describe, expect, it } from 'vitest';
import {
	CATALOG,
	COMMISSION_PCT,
	OVERAGE_CENTS_PER_1M,
	PAID_PLANS,
	PLAN_IDS,
	TRIAL_PLAN,
	catalogPlan,
	planAllows,
	planGateOf,
	requiredPlan,
	upgradeHref
} from './index';
import { parsePlan, parsePlanId } from '$lib/onboarding/plan';
import {
	comparisonFor,
	newFeatures,
	overageNoteFor,
	tiersFor,
	TIERS
} from '$lib/marketing/pricing';

describe('plan catalogue (generated from services/plans.py)', () => {
	it('has the four GTM tiers with their prices and volumes', () => {
		expect(PLAN_IDS).toEqual(['free', 'starter', 'growth', 'agency']);
		expect(PAID_PLANS).toEqual(['starter', 'growth', 'agency']);
		expect(CATALOG.plans.map((p) => p.price_eur)).toEqual([0, 29, 149, 399]);
		expect(CATALOG.plans.map((p) => p.included_requests)).toEqual([
			50_000, 500_000, 5_000_000, 15_000_000
		]);
		expect(catalogPlan('agency').price_from).toBe(true);
		expect(OVERAGE_CENTS_PER_1M).toBe(1_200);
		expect(COMMISSION_PCT).toBe(15);
		expect(TRIAL_PLAN).toBe('growth');
	});

	it('gates features by the lowest plan that has them', () => {
		expect(planAllows('free', 'enforce')).toBe(false);
		expect(planAllows('starter', 'enforce')).toBe(true);
		expect(planAllows('starter', 'alerts')).toBe(true);
		expect(planAllows('starter', 'pay_per_crawl')).toBe(false);
		expect(planAllows('growth', 'benchmarks')).toBe(true);
		expect(planAllows('growth', 'portfolio')).toBe(false);
		expect(planAllows('agency', 'white_label')).toBe(true);
		expect(requiredPlan('portfolio')).toBe('agency');
		for (const p of CATALOG.plans)
			for (const f of CATALOG.features) expect(p.features[f.key]).toBe(planAllows(p.id, f.key));
	});

	it('links upgrades to Billing, never a dead end', () => {
		expect(upgradeHref('starter')).toBe('/billing?checkout=starter');
		expect(upgradeHref('free')).toBe('/billing');
	});

	it('reads the 402 plan gate and ignores anything else', () => {
		const gate = {
			error: 'plan_required',
			feature: 'enforce',
			plan: 'free',
			required_plan: 'starter',
			message: 'm',
			upgrade_url: '/billing?checkout=starter'
		};
		expect(planGateOf(gate)).toEqual(gate);
		expect(planGateOf('Plan required')).toBeNull();
		expect(planGateOf({ error: 'other' })).toBeNull();
		expect(planGateOf(null)).toBeNull();
	});

	it('maps the legacy scale id to agency', () => {
		expect(parsePlan('scale')).toBe('agency');
		expect(parsePlanId('scale')).toBe('agency');
		expect(parsePlanId('enterprise')).toBe('free');
	});
});

describe('pricing data built from the catalogue', () => {
	it('lists prices per language, Agency as "from"', () => {
		expect(TIERS.map((t) => t.price)).toEqual(['€0', '€29', '€149', 'from €399']);
		expect(tiersFor('de').map((t) => t.price)).toEqual(['0 €', '29 €', '149 €', 'ab 399 €']);
		expect(TIERS.find((t) => t.highlight)?.id).toBe('growth');
	});

	it('describes Free as monitor-only and each paid tier by what it adds', () => {
		const [free, starter, growth, agency] = TIERS;
		expect(free.features).toContain('Monitor mode only (nothing is blocked)');
		expect(free.features).toContain('50,000 requests / month');
		expect(newFeatures('starter')).toEqual(['enforce', 'analytics_export', 'alerts']);
		expect(starter.features).toContain('GA4 / Plausible bot-filter exports');
		expect(growth.features).toContain('Pay-per-crawl (beta)');
		expect(agency.features).toContain('Unlimited sites');
		expect(agency.features).toContain('from 15M requests / month');
	});

	it('renders the comparison matrix with ✓ exactly where the server allows', () => {
		const rows = comparisonFor('en');
		const row = (label: string) => rows.find((r) => r.label === label)!.values;
		expect(row('Enforcement: block, limit, cache, tarpit')).toEqual(['—', '✓', '✓', '✓']);
		expect(row('Pay-per-crawl (beta)')).toEqual(['—', '—', '✓', '✓']);
		expect(row('White-label PDF / web reports')).toEqual(['—', '—', '—', '✓']);
		expect(row('Overage')).toEqual(['—', '€12 / 1M', '€12 / 1M', '€12 / 1M']);
		expect(row('Requests / month')).toEqual(['50,000', '500,000', '5M', 'from 15M']);
		expect(comparisonFor('de').find((r) => r.label === 'Anfragen / Monat')?.values).toEqual([
			'50.000',
			'500.000',
			'5 Mio.',
			'ab 15 Mio.'
		]);
	});

	it('states the overage as fail-open, never a cutoff', () => {
		expect(overageNoteFor('en')).toContain('€12 per additional 1M requests');
		expect(overageNoteFor('en')).toContain('never a cutoff');
		expect(overageNoteFor('de')).toContain('12 € je weitere 1 Mio. Anfragen');
	});
});
