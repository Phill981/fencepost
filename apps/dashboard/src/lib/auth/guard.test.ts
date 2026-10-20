import { describe, expect, it } from 'vitest';
import type { Me } from '../api/auth';
import { decideGuard, mfaDue, mfaLocked, needsCompany, needsOnboarding } from './guard';

const ME: Me = {
	id: 'usr_1',
	email: 'a@example.com',
	orgs: [{ id: 'org_1', name: 'Acme', role: 'owner', sites: 1 }]
};
const on = { controlConfigured: true };

describe('decideGuard', () => {
	it('never renders product screens without a control plane', () => {
		expect(decideGuard({ controlConfigured: false, me: null, path: '/overview' })).toEqual({
			kind: 'unavailable',
			reason: 'not-configured'
		});
	});

	it('shows "unavailable" instead of guessing when the session check fails', () => {
		expect(decideGuard({ ...on, me: 'error', path: '/overview' })).toEqual({
			kind: 'unavailable',
			reason: 'unreachable'
		});
	});

	it('sends visitors without a session to login with next', () => {
		expect(decideGuard({ ...on, me: null, path: '/traffic?range=7d' })).toEqual({
			kind: 'redirect',
			to: '/login?next=%2Ftraffic%3Frange%3D7d'
		});
		for (const path of ['/overview', '/bots', '/settings', '/billing', '/portfolio']) {
			expect(decideGuard({ ...on, me: null, path }).kind).toBe('redirect');
		}
	});

	it('never builds an off-origin next', () => {
		expect(decideGuard({ ...on, me: null, path: '//evil.example' })).toEqual({
			kind: 'redirect',
			to: '/login'
		});
	});

	it('keeps a new account on sign-up step 2 until its company exists', () => {
		const fresh: Me = { ...ME, orgs: [], needs_company: true };
		expect(decideGuard({ ...on, me: fresh, path: '/overview' })).toEqual({
			kind: 'redirect',
			to: '/signup/company'
		});
		expect(needsCompany(fresh)).toBe(true);
		expect(needsCompany(ME)).toBe(false);
	});

	it('sends a user without any site to onboarding', () => {
		const me: Me = { ...ME, orgs: [{ id: 'org_1', name: 'Acme', role: 'owner', sites: 0 }] };
		expect(decideGuard({ ...on, me, path: '/overview' })).toEqual({
			kind: 'redirect',
			to: '/onboarding'
		});
	});

	it('renders for a signed-in user with a site', () => {
		expect(decideGuard({ ...on, me: ME, path: '/bots' })).toEqual({
			kind: 'render',
			mode: 'session'
		});
	});
});

describe('needsOnboarding', () => {
	it('is true until one org has a site', () => {
		expect(needsOnboarding(ME)).toBe(false);
		expect(
			needsOnboarding({ ...ME, orgs: [{ id: 'o', name: 'x', role: 'owner', sites: 0 }] })
		).toBe(true);
	});
});

describe('org-wide two-factor', () => {
	const base = { id: 'u', email: 'a@b.c', orgs: [] } as Me;

	it('locks only an account without two-factor past the deadline', () => {
		expect(mfaLocked({ ...base, mfa_restricted: true })).toBe(true);
		expect(mfaLocked({ ...base, mfa_restricted: true, mfa_enabled: true })).toBe(false);
		expect(mfaLocked({ ...base, mfa_restricted: false })).toBe(false);
		expect(mfaLocked(null)).toBe(false);
	});

	it('shows the deadline during the grace period only', () => {
		const due = '2026-11-01T00:00:00Z';
		expect(mfaDue({ ...base, mfa_deadline: due })).toBe(due);
		expect(mfaDue({ ...base, mfa_deadline: due, mfa_restricted: true })).toBeNull();
		expect(mfaDue({ ...base, mfa_deadline: due, mfa_enabled: true })).toBeNull();
		expect(mfaDue(base)).toBeNull();
	});
});
