import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import type { BillingInfo, PlanOption } from '../types';
import {
	banners,
	checkoutIntent,
	fetchBilling,
	fmtEur,
	openPortal,
	overageCents,
	planAction,
	projectMonth,
	requestedCheckout,
	returnPlan,
	returnStatus,
	saveSpendCap,
	startCheckout,
	trialCountdown,
	usagePct
} from './billing';
import { getBilling } from './mock';
import { selectSite } from './site';

const NOW = new Date(Date.UTC(2026, 9, 16, 12));

function info(over: Partial<BillingInfo> = {}): BillingInfo {
	return {
		...getBilling(),
		demo: undefined,
		canManage: true,
		manageReason: null,
		hasBillingAccount: true,
		trialEndsAt: null,
		trialDaysLeft: 0,
		...over
	};
}

const PLANS = getBilling().plans;
const plan = (id: string) => PLANS.find((p) => p.id === id) as PlanOption;
const ACTIVE = {
	id: 'sub_1',
	status: 'active',
	currentPeriodEnd: '2026-11-16T12:00:00Z',
	cancelAtPeriodEnd: false
};

afterEach(() => {
	selectSite(null);
	envMock.PUBLIC_CONTROL_URL = '';
	vi.unstubAllGlobals();
});

describe('usage and overage', () => {
	it('computes the meter and overage blocks', () => {
		expect(usagePct({ usedRequests: 1_064_000, includedRequests: 5_000_000 })).toBe(21);
		// 12 € per additional 1M, pro-rated to the cent (services/plans.py overage_cost_cents)
		expect(overageCents(5_000_000, 5_000_000)).toBe(0);
		expect(overageCents(5_000_001, 5_000_000)).toBe(1);
		expect(overageCents(5_250_000, 5_000_000)).toBe(300);
		expect(overageCents(6_000_000, 5_000_000)).toBe(1_200);
		expect(overageCents(6_000_000, 5_000_000, 1_500)).toBe(1_500);
	});

	it('projects the month linearly as an estimate', () => {
		// 16 Oct noon = 15.5 / 31 of the month
		const p = projectMonth(info({ usedRequests: 15_500_000, includedRequests: 5_000_000 }), NOW);
		expect(p.projectedRequests).toBe(31_000_000);
		expect(p.projectedOverageCents).toBe(31_200); // 26M over × 12 €
		const free = projectMonth(
			info({ planId: 'free', usedRequests: 900_000, includedRequests: 50_000 }),
			NOW
		);
		expect(free.projectedOverageCents).toBe(0); // free is never billed, never cut off
	});

	it('formats euros', () => {
		expect(fmtEur(7900)).toBe('€79');
		expect(fmtEur(9480)).toBe('€94.80');
		expect(fmtEur(7900, true)).toBe('€79.00');
	});
});

describe('trial countdown', () => {
	it('counts down from the real trial_ends_at', () => {
		expect(trialCountdown(null, NOW)).toBeNull();
		const t = trialCountdown('2026-10-25T12:00:00Z', NOW);
		expect(t).toMatchObject({ days: 9, ended: false });
		expect(t?.label).toBe('Trial ends in 9 days · 25 Oct 2026');
		expect(trialCountdown('2026-10-16T17:00:00Z', NOW)?.label).toContain('5 hours');
		expect(trialCountdown('2026-10-01T00:00:00Z', NOW)).toMatchObject({ ended: true });
	});
});

describe('banners', () => {
	it('confirms a successful checkout once the subscription is active', () => {
		const b = banners(info({ subscription: ACTIVE }), 'success', NOW);
		expect(b[0]).toMatchObject({ kind: 'success', title: 'Payment received' });
		const waiting = banners(info(), 'success', NOW);
		expect(waiting[0].kind).toBe('info');
	});

	it('says nothing was charged after a cancelled checkout', () => {
		expect(banners(info(), 'cancelled', NOW)[0].text).toContain('Nothing was charged');
	});

	it('warns during grace and blocks once suspended', () => {
		const grace = banners(
			info({ graceUntil: '2026-10-20T00:00:00Z', subscription: { ...ACTIVE, status: 'past_due' } }),
			null,
			NOW
		);
		expect(grace).toHaveLength(1);
		expect(grace[0]).toMatchObject({ kind: 'warn', title: 'Payment failed' });
		expect(grace[0].text).toContain('20 Oct 2026');
		const over = banners(
			info({ graceUntil: '2026-10-10T00:00:00Z', sitesSuspended: true }),
			null,
			NOW
		);
		expect(over[0]).toMatchObject({ kind: 'block', title: 'Sites suspended' });
	});

	it('announces a scheduled cancellation and an ending trial', () => {
		const ending = banners(
			info({ subscription: { ...ACTIVE, cancelAtPeriodEnd: true } }),
			null,
			NOW
		);
		expect(ending[0].text).toContain('16 Nov 2026');
		const trial = banners(info({ trialEndsAt: '2026-10-18T12:00:00Z' }), null, NOW);
		expect(trial[0]).toMatchObject({ kind: 'warn', title: 'Trial ending soon' });
		expect(banners(info({ trialEndsAt: '2026-10-30T12:00:00Z' }), null, NOW)).toEqual([]);
	});
});

describe('plan actions', () => {
	it('sends a trial org through Checkout for every paid plan', () => {
		const trial = info({ planId: 'growth', trialEndsAt: '2026-10-25T12:00:00Z' });
		expect(planAction(trial, plan('growth'))).toMatchObject({
			kind: 'checkout',
			label: 'Keep Growth',
			disabled: false
		});
		expect(planAction(trial, plan('agency'))).toMatchObject({ kind: 'checkout', label: 'Upgrade' });
		expect(planAction(trial, plan('starter'))).toMatchObject({ kind: 'checkout', label: 'Choose' });
		expect(planAction(trial, plan('free')).kind).toBe('none');
	});

	it('routes plan changes of a subscriber through the portal', () => {
		const subbed = info({ planId: 'growth', subscription: ACTIVE });
		expect(planAction(subbed, plan('growth'))).toMatchObject({ kind: 'current', disabled: true });
		expect(planAction(subbed, plan('agency'))).toMatchObject({ kind: 'portal', label: 'Upgrade' });
		expect(planAction(subbed, plan('starter'))).toMatchObject({
			kind: 'portal',
			label: 'Downgrade'
		});
		expect(planAction(subbed, plan('free'))).toMatchObject({
			kind: 'portal',
			label: 'Cancel plan'
		});
	});

	it('disables purchase actions for non-owners with the reason', () => {
		const viewer = info({ canManage: false, manageReason: 'Only an org owner can…' });
		const a = planAction(viewer, plan('agency'));
		expect(a.disabled).toBe(true);
		expect(a.reason).toBe('Only an org owner can…');
	});

	it('reads the return status', () => {
		expect(returnStatus('?status=success&session_id=cs_1')).toBe('success');
		expect(returnStatus('?status=cancelled')).toBe('cancelled');
		expect(returnStatus('?status=evil')).toBeNull();
	});

	it('keeps the plan a cancelled Checkout came back with', () => {
		expect(returnPlan('?status=cancelled&plan=starter')).toBe('starter');
		expect(returnPlan('?status=cancelled&plan=enterprise')).toBeNull();
		expect(returnPlan('?status=cancelled')).toBeNull();
	});

	it('reads the plan a pricing-page button asked to buy', () => {
		expect(requestedCheckout('?checkout=growth')).toBe('growth');
		expect(requestedCheckout('?checkout=nope')).toBeNull();
		expect(requestedCheckout('')).toBeNull();
	});
});

describe('checkout intent (/billing?checkout=<plan>)', () => {
	it('opens the checkout for an owner without a subscription', () => {
		const trial = info({ planId: 'growth', trialEndsAt: '2026-10-25T12:00:00Z' });
		expect(checkoutIntent(trial, 'starter')).toEqual({
			kind: 'checkout',
			plan: 'starter',
			banner: null
		});
		// Growth during the Growth trial too: paying now keeps it after the trial.
		expect(checkoutIntent(trial, 'growth').kind).toBe('checkout');
	});

	it('sends a subscribed org to the portal instead of a second checkout', () => {
		const subbed = info({ planId: 'growth', subscription: ACTIVE });
		expect(checkoutIntent(subbed, 'agency')).toEqual({
			kind: 'portal',
			plan: 'agency',
			banner: null
		});
		const same = checkoutIntent(subbed, 'growth');
		expect(same.kind).toBe('none');
		expect(same.banner?.text).toContain('already on Growth');
	});

	it('explains instead of opening anything for Free and for non-owners', () => {
		expect(checkoutIntent(info(), 'free')).toMatchObject({
			kind: 'none',
			banner: { kind: 'info', title: 'Free checkout' }
		});
		const viewer = info({ canManage: false, manageReason: 'Only an org owner can…' });
		expect(checkoutIntent(viewer, 'agency')).toMatchObject({
			kind: 'none',
			banner: { text: 'Only an org owner can…' }
		});
	});
});

describe('control plane calls', () => {
	it('serves the flagged mock without a control plane', async () => {
		const b = await fetchBilling();
		expect(b?.demo).toBe(true);
		expect(b?.canManage).toBe(false);
	});

	it('returns null instead of mock data when the control plane fails', async () => {
		envMock.PUBLIC_CONTROL_URL = 'http://control';
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => new Response('{}', { status: 500 }))
		);
		expect(await fetchBilling()).toBeNull();
	});

	it('posts checkout/portal/spend-cap with the selected site and cookies', async () => {
		envMock.PUBLIC_CONTROL_URL = 'http://control';
		selectSite('site_1');
		const fn = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
			const u = String(url);
			if (u.includes('/checkout'))
				return Response.json({ url: 'http://dash/fake-stripe/checkout/cs_1' });
			if (u.includes('/portal'))
				return Response.json({ url: 'http://dash/fake-stripe/portal/bps_1' });
			return Response.json({ spendCapCents: JSON.parse(String(init?.body)).spendCapCents });
		});
		vi.stubGlobal('fetch', fn);
		expect(await startCheckout('starter')).toContain('/fake-stripe/checkout/cs_1');
		expect(await openPortal('agency')).toContain('/fake-stripe/portal/bps_1');
		expect(await saveSpendCap(5000)).toBe(5000);
		const [url, init] = fn.mock.calls[0] as [string, RequestInit];
		expect(url).toBe('http://control/api/v1/billing/checkout?site=site_1');
		expect(init.credentials).toBe('include');
		expect(JSON.parse(String(init.body))).toEqual({ plan: 'starter', return_to: 'billing' });
		expect(JSON.parse(String((fn.mock.calls[1] as [string, RequestInit])[1].body))).toEqual({
			plan: 'agency'
		});
		// From the onboarding wizard, Checkout's "← Back" returns to its plan step.
		await startCheckout('agency', 'onboarding');
		expect(JSON.parse(String((fn.mock.calls[3] as [string, RequestInit])[1].body))).toEqual({
			plan: 'agency',
			return_to: 'onboarding'
		});
	});

	it('throws the server reason when refused', async () => {
		envMock.PUBLIC_CONTROL_URL = 'http://control';
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => Response.json({ detail: 'Only an org owner can…' }, { status: 403 }))
		);
		await expect(startCheckout('growth')).rejects.toThrow('Only an org owner can…');
	});
});
