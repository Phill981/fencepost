import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import type { Member } from '../types';
import { ApiError } from './request';
import { selectSite } from './site';
import {
	confirmMatches,
	emailError,
	expiryDate,
	inviteRoles,
	loginHref,
	pageLabel,
	removeBlock,
	resetDemo,
	roleChangeBlock,
	summarizeDiff,
	teamApi,
	tokenLabelError
} from './team';

const m = (id: string, role: Member['role']): Member => ({
	id,
	name: id,
	email: `${id}@x.dev`,
	role,
	you: false
});

const ONE_OWNER = [m('o', 'owner'), m('a', 'admin'), m('u', 'member')];
const TWO_OWNERS = [...ONE_OWNER, m('o2', 'owner')];

describe('role rules (mirror services/team.py)', () => {
	it('members can change nothing', () => {
		expect(roleChangeBlock('member', ONE_OWNER[2], 'admin', ONE_OWNER)).toMatch(
			/admins and owners/
		);
		expect(removeBlock('member', ONE_OWNER[2], ONE_OWNER)).toMatch(/admins and owners/);
		expect(inviteRoles('member')).toEqual([]);
	});

	it('admins manage member <-> admin but never owners', () => {
		expect(roleChangeBlock('admin', ONE_OWNER[2], 'admin', ONE_OWNER)).toBeNull();
		expect(roleChangeBlock('admin', ONE_OWNER[2], 'owner', ONE_OWNER)).toMatch(/Only owners/);
		expect(roleChangeBlock('admin', ONE_OWNER[0], 'admin', TWO_OWNERS)).toMatch(/Only owners/);
		expect(removeBlock('admin', ONE_OWNER[0], TWO_OWNERS)).toMatch(/Only owners/);
		expect(removeBlock('admin', ONE_OWNER[1], ONE_OWNER)).toBeNull();
		expect(inviteRoles('admin')).toEqual(['member', 'admin']);
		expect(inviteRoles('owner')).toContain('owner');
	});

	it('the last owner can be neither demoted nor removed', () => {
		expect(roleChangeBlock('owner', ONE_OWNER[0], 'admin', ONE_OWNER)).toMatch(/only owner/);
		expect(removeBlock('owner', ONE_OWNER[0], ONE_OWNER)).toMatch(/only owner/);
		expect(roleChangeBlock('owner', ONE_OWNER[0], 'admin', TWO_OWNERS)).toBeNull();
		expect(removeBlock('owner', ONE_OWNER[0], TWO_OWNERS)).toBeNull();
		expect(roleChangeBlock('owner', ONE_OWNER[0], 'owner', ONE_OWNER)).toBeNull(); // no-op
	});
});

describe('validation helpers', () => {
	it('checks emails', () => {
		expect(emailError('')).toMatch(/Enter an email/);
		expect(emailError('nope')).toMatch(/valid/);
		expect(emailError(' dana@acme.dev ')).toBeNull();
	});

	it('checks token labels incl. duplicates after whitespace cleanup', () => {
		const existing = [
			{ id: 't', label: 'ci deploy', prefix: '', createdAt: '', lastUsed: null, expiresAt: null }
		];
		expect(tokenLabelError('   ', existing)).toMatch(/name/);
		expect(tokenLabelError(' ci   deploy ', existing)).toMatch(/already exists/);
		expect(tokenLabelError('x'.repeat(201), existing)).toMatch(/200/);
		expect(tokenLabelError('terraform', existing)).toBeNull();
	});

	it('computes expiry dates', () => {
		const now = new Date('2026-10-16T10:00:00Z');
		expect(expiryDate(30, now)).toBe('2026-11-15');
		expect(expiryDate(365, now)).toBe('2027-10-16');
		expect(expiryDate(null, now)).toBeNull();
	});

	it('typed confirmation must match exactly', () => {
		expect(confirmMatches('acme-docs', 'acme-docs')).toBe(true);
		expect(confirmMatches('  acme-docs ', 'acme-docs')).toBe(true);
		expect(confirmMatches('Acme-docs', 'acme-docs')).toBe(false);
		expect(confirmMatches('', '')).toBe(false);
	});

	it('builds the login link for the accept page', () => {
		expect(loginHref('/invite/fpi_abc')).toBe('/login?next=%2Finvite%2Ffpi_abc');
	});

	it('labels audit pages and summarizes diffs', () => {
		expect(pageLabel({ rows: [], total: 0, limit: 25, offset: 0 })).toBe('No entries');
		const rows = Array.from({ length: 5 }, (_, i) => ({
			id: String(i),
			at: '',
			actor: '',
			action: '',
			target: '',
			diff: {}
		}));
		expect(pageLabel({ rows, total: 30, limit: 25, offset: 25 })).toBe('26–30 of 30');
		expect(summarizeDiff({ name: { from: 'A', to: 'B' }, via: 'dashboard', routes: [1, 2] })).toBe(
			'name: A → B · via: dashboard · routes: [2]'
		);
	});
});

describe('demo store (no control plane)', () => {
	beforeEach(() => {
		envMock.PUBLIC_CONTROL_URL = '';
		resetDemo();
	});

	it('applies the same rules as the server', async () => {
		const members = await teamApi.members();
		const owner = members.find((x) => x.role === 'owner')!;
		await expect(teamApi.removeMember(owner.id)).rejects.toThrow(/only owner/);
		const invite = await teamApi.invite('New@Acme.dev', 'admin');
		expect(invite.email).toBe('new@acme.dev');
		await expect(teamApi.invite('new@acme.dev', 'member')).rejects.toThrow(/pending/);
		const minted = await teamApi.createToken('deploy', 30);
		expect(minted.secret.startsWith('fpm_')).toBe(true);
		expect((await teamApi.tokens()).some((t) => t.label === 'deploy')).toBe(true);
		const page = await teamApi.audit(25, 0);
		expect(page.rows.map((r) => r.action)).toEqual(['mgmt_token.created', 'member.invited']);
	});

	it('site delete needs the typed name', async () => {
		const [site] = await teamApi.sites();
		await expect(teamApi.deleteSite(site.id, 'wrong')).rejects.toBeInstanceOf(ApiError);
		await teamApi.deleteSite(site.id, site.name);
		expect((await teamApi.sites()).some((s) => s.id === site.id)).toBe(false);
	});
});

describe('control plane calls', () => {
	beforeEach(() => {
		envMock.PUBLIC_CONTROL_URL = 'http://cp.test/';
		selectSite('site_1');
	});
	afterEach(() => {
		vi.unstubAllGlobals();
		selectSite(null);
		envMock.PUBLIC_CONTROL_URL = '';
	});

	it('sends the selected site and credentials, and surfaces the server reason', async () => {
		const fetchFn = vi.fn(
			async () =>
				new Response(JSON.stringify({ detail: "This is the organization's only owner." }), {
					status: 409
				})
		);
		vi.stubGlobal('fetch', fetchFn);
		await expect(teamApi.changeRole('usr_1', 'admin')).rejects.toThrow(/only owner/);
		const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit];
		expect(url).toBe('http://cp.test/api/v1/org/members/usr_1?site=site_1');
		expect(init.method).toBe('PATCH');
		expect(init.credentials).toBe('include');
		expect(JSON.parse(String(init.body))).toEqual({ role: 'admin' });
	});

	it('invite acceptance is not site-scoped; no session reads as signed out', async () => {
		const fetchFn = vi.fn(async (url: string) =>
			url.endsWith('/auth/me')
				? new Response('{"detail":"Not authenticated"}', { status: 401 })
				: new Response(JSON.stringify({ orgId: 'o', orgName: 'Acme', role: 'member' }))
		);
		vi.stubGlobal('fetch', fetchFn);
		expect(await teamApi.signedInEmail()).toBeNull();
		await teamApi.acceptInvite('fpi_x');
		expect(fetchFn.mock.calls[1][0]).toBe('http://cp.test/api/v1/invites/fpi_x/accept');
	});
});
