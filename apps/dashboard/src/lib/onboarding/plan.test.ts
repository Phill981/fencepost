import { describe, expect, it } from 'vitest';
import {
	billingHref,
	initialPlan,
	isPaid,
	parsePlan,
	planHref,
	planStepAction,
	signupHref,
	trialActive
} from './plan';

const NOW = new Date(Date.UTC(2026, 9, 16, 12));
const IN_TRIAL = '2026-10-29T12:00:00Z';
const OVER = '2026-10-01T12:00:00Z';

describe('plan links', () => {
	it('parses only the four plan ids', () => {
		expect(parsePlan('starter')).toBe('starter');
		expect(parsePlan('free')).toBe('free');
		expect(parsePlan('enterprise')).toBeNull();
		expect(parsePlan('')).toBeNull();
		expect(parsePlan(null)).toBeNull();
		expect(isPaid('growth')).toBe(true);
		expect(isPaid('free')).toBe(false);
		expect(isPaid(null)).toBe(false);
	});

	it('sends a visitor to sign-up with the plan, Free without one', () => {
		expect(signupHref('free')).toBe('/signup');
		expect(signupHref('starter')).toBe('/signup?plan=starter');
		expect(signupHref('growth')).toBe('/signup?plan=growth');
		expect(signupHref('agency')).toBe('/signup?plan=agency');
	});

	it('sends a signed-in user to Billing, paid plans with the checkout opened', () => {
		expect(billingHref('free')).toBe('/billing');
		expect(billingHref('agency')).toBe('/billing?checkout=agency');
		expect(planHref('starter', false)).toBe('/signup?plan=starter');
		expect(planHref('starter', true)).toBe('/billing?checkout=starter');
	});
});

describe('plan step', () => {
	const owner = { plan: 'growth', trial_ends_at: IN_TRIAL, subscribed: false, role: 'owner' };

	it('starts from the pricing-page choice, else the current plan', () => {
		expect(initialPlan({ plan: 'growth', intended_plan: 'starter' })).toBe('starter');
		expect(initialPlan({ plan: 'growth', intended_plan: null })).toBe('growth');
		expect(initialPlan({ plan: 'growth', intended_plan: 'enterprise' })).toBe('growth');
		expect(initialPlan({ plan: undefined })).toBe('free');
	});

	it('knows when the Growth trial is running', () => {
		expect(trialActive(owner, NOW)).toBe(true);
		expect(trialActive({ ...owner, trial_ends_at: OVER }, NOW)).toBe(false);
		expect(trialActive({ ...owner, trial_ends_at: null }, NOW)).toBe(false);
		expect(trialActive({ ...owner, subscribed: true }, NOW)).toBe(false);
		expect(trialActive({ ...owner, plan: 'starter' }, NOW)).toBe(false);
	});

	it('defers the Growth checkout to the end of the trial, charges Starter/Scale now', () => {
		expect(planStepAction(owner, 'growth', NOW)).toBe('trial');
		expect(planStepAction(owner, 'starter', NOW)).toBe('checkout');
		expect(planStepAction(owner, 'agency', NOW)).toBe('checkout');
		expect(planStepAction(owner, 'free', NOW)).toBe('free');
		// Trial over (or a second, non-trial org): Growth is paid like any other plan.
		expect(planStepAction({ ...owner, trial_ends_at: OVER }, 'growth', NOW)).toBe('checkout');
		expect(planStepAction({ ...owner, plan: 'free', trial_ends_at: null }, 'growth', NOW)).toBe(
			'checkout'
		);
	});

	it('never opens a second checkout for a subscribed org, and only for owners', () => {
		expect(planStepAction({ ...owner, subscribed: true }, 'agency', NOW)).toBe('portal');
		expect(planStepAction({ ...owner, subscribed: true }, 'free', NOW)).toBe('portal');
		expect(planStepAction({ ...owner, role: 'admin' }, 'agency', NOW)).toBe('not-owner');
		expect(planStepAction({ ...owner, role: 'member' }, 'free', NOW)).toBe('not-owner');
	});
});
