import { describe, expect, it } from 'vitest';
import type { AuthConfig, Me } from '../api/auth';
import { decideGuard, needsOnboarding } from './guard';

const CONFIG: AuthConfig = {
	open_dashboard: false,
	github: false,
	environment: 'dev',
	dev_links: true
};
const ME: Me = {
	id: 'usr_1',
	email: 'a@example.com',
	orgs: [{ id: 'org_1', name: 'Acme', role: 'owner', sites: 1 }]
};
const on = { controlConfigured: true, config: CONFIG };

describe('decideGuard', () => {
	it('renders the mock when no control plane is configured or reachable', () => {
		const mock = { kind: 'render', mode: 'mock' };
		expect(decideGuard({ controlConfigured: false, config: null, me: null, path: '/' })).toEqual(
			mock
		);
		expect(decideGuard({ controlConfigured: true, config: null, me: null, path: '/' })).toEqual(
			mock
		);
	});

	it('open lab mode needs no session', () => {
		const config = { ...CONFIG, open_dashboard: true };
		expect(decideGuard({ controlConfigured: true, config, me: null, path: '/bots' })).toEqual({
			kind: 'render',
			mode: 'open'
		});
	});

	it('sends visitors without a session to login with next', () => {
		expect(decideGuard({ ...on, me: null, path: '/traffic?range=7d' })).toEqual({
			kind: 'redirect',
			to: '/login?next=%2Ftraffic%3Frange%3D7d'
		});
	});

	it('never builds an off-origin next', () => {
		expect(decideGuard({ ...on, me: null, path: '//evil.example' })).toEqual({
			kind: 'redirect',
			to: '/login'
		});
	});

	it('sends a user without any site to onboarding', () => {
		const me: Me = { ...ME, orgs: [{ id: 'org_1', name: 'Acme', role: 'owner', sites: 0 }] };
		const onboarding = { kind: 'redirect', to: '/onboarding' };
		expect(decideGuard({ ...on, me, path: '/overview' })).toEqual(onboarding);
		expect(decideGuard({ ...on, me: { ...ME, orgs: [] }, path: '/' })).toEqual(onboarding);
	});

	it('renders for a signed-in user with a site', () => {
		expect(decideGuard({ ...on, me: ME, path: '/bots' })).toEqual({
			kind: 'render',
			mode: 'session'
		});
	});

	it('falls back to the mock when /auth/me fails for another reason', () => {
		expect(decideGuard({ ...on, me: 'error', path: '/bots' })).toEqual({
			kind: 'render',
			mode: 'mock'
		});
	});
});

describe('needsOnboarding', () => {
	it('is false as soon as any org has a site', () => {
		expect(
			needsOnboarding({
				...ME,
				orgs: [
					{ id: 'a', name: 'A', role: 'owner', sites: 0 },
					{ id: 'b', name: 'B', role: 'member', sites: 2 }
				]
			})
		).toBe(false);
	});
});
