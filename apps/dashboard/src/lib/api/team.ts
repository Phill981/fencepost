/**
 * Settings: the caller's role, members, invites, management tokens, org name,
 * sites and the audit log (`/api/v1/org/*`, apps/control api/dashboard_org.py).
 *
 * The permission helpers mirror apps/control services/team.py so the screen
 * can disable a control and say why; the server stays the authority and its
 * refusal text is what the screen shows when they disagree. With no control
 * plane configured (standalone demo) an in-memory store seeded from
 * `./mock.ts` applies the same rules.
 */
import { i18n } from '$lib/i18n/locale.svelte';
import { labelMap, t } from '$lib/i18n/translate';
import type { ApiToken, Member, MfaGraceDays, OrgSettings, Role } from '../types';
import * as mock from './mock';
import { ApiError, call, controlBase, hasControlPlane } from './request';

/* Types — mirror apps/control api/dashboard_org.py */

export interface Me {
	userId: string | null;
	email: string | null;
	role: Role;
	/** Open lab mode: no sign-in, owner rights. */
	open: boolean;
	orgId: string | null;
	orgName: string;
}

export type InviteStatus = 'pending' | 'expired' | 'revoked' | 'accepted';

export interface Invite {
	id: string;
	email: string;
	role: Role;
	invitedBy: string;
	createdAt: string;
	sentAt: string;
	expiresAt: string;
	status: InviteStatus;
}

export interface InvitePreview {
	orgName: string;
	email: string;
	role: Role;
	invitedBy: string;
	expiresAt: string;
	status: InviteStatus;
}

export interface OrgSite {
	id: string;
	name: string;
	domain: string;
	domains: string[];
	status: string;
	dataRegion: string;
	createdAt: string | null;
}

export interface AuditRow {
	id: string;
	at: string;
	actor: string;
	action: string;
	target: string;
	diff: Record<string, unknown>;
}

export interface AuditPage {
	rows: AuditRow[];
	total: number;
	limit: number;
	offset: number;
}

export interface MintedToken {
	token: ApiToken;
	/** Shown exactly once. */
	secret: string;
}

/* Permissions (mirror services/team.py) */

export const ROLES: Role[] = ['owner', 'admin', 'member'];
const RANK: Record<Role, number> = { member: 0, admin: 1, owner: 2 };

export const ROLE_HINT = labelMap<Role>({
	owner: 'team.hint.owner',
	admin: 'team.hint.admin',
	member: 'team.hint.member'
});

/** Role names in the UI language (stored values stay owner/admin/member). */
export const ROLE_LABEL = labelMap<Role>({
	owner: 'team.role.owner',
	admin: 'team.role.admin',
	member: 'team.role.member'
});

export type NeedsWhat =
	| 'changeRoles'
	| 'grantOwner'
	| 'removeMembers'
	| 'removeOwner'
	| 'changeAlerts'
	| 'inviteMembers'
	| 'manageMembers'
	| 'readAudit'
	| 'renameSites'
	| 'renameOrg'
	| 'tokens'
	| 'deleteSites'
	| 'resendOwner';

export function atLeast(role: Role, min: Role): boolean {
	return RANK[role] >= RANK[min];
}

/** The explanation shown next to a control the caller may not use. */
export function needs(min: Role, what: NeedsWhat): string {
	const action = t(`team.what.${what}`);
	return min === 'owner'
		? t('team.needsOwner', { what: action })
		: t('team.needsAdmin', { what: action });
}

export function ownerCount(members: Member[]): number {
	return members.filter((m) => m.role === 'owner').length;
}

/** Roles the caller may hand out in an invite. */
export function inviteRoles(role: Role): Role[] {
	if (role === 'owner') return ['member', 'admin', 'owner'];
	if (role === 'admin') return ['member', 'admin'];
	return [];
}

/** Why `actor` may not give `target` the role `next`, or null when allowed. */
export function roleChangeBlock(
	actor: Role,
	target: Member,
	next: Role,
	members: Member[]
): string | null {
	if (!atLeast(actor, 'admin')) return needs('admin', 'changeRoles');
	if (target.role === next) return null;
	if ((target.role === 'owner' || next === 'owner') && actor !== 'owner')
		return needs('owner', 'grantOwner');
	if (target.role === 'owner' && ownerCount(members) <= 1) return t('team.onlyOwnerRole');
	return null;
}

/** Why `actor` may not remove `target`, or null when allowed. */
export function removeBlock(actor: Role, target: Member, members: Member[]): string | null {
	if (!atLeast(actor, 'admin')) return needs('admin', 'removeMembers');
	if (target.role === 'owner') {
		if (actor !== 'owner') return needs('owner', 'removeOwner');
		if (ownerCount(members) <= 1) return t('team.onlyOwnerRemove');
	}
	return null;
}

/* Validation */

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function emailError(raw: string): string | null {
	const email = raw.trim();
	if (!email) return t('team.enterEmail');
	if (email.length > 320 || !EMAIL.test(email)) return t('team.validEmail');
	return null;
}

export function cleanName(raw: string): string {
	return raw.split(/\s+/).filter(Boolean).join(' ');
}

export function tokenLabelError(raw: string, existing: ApiToken[]): string | null {
	const label = cleanName(raw);
	if (!label) return t('team.tokenName');
	if (label.length > 200) return t('team.tokenLong');
	if (existing.some((x) => x.label === label)) return t('team.tokenExists', { label });
	return null;
}

export const EXPIRY_OPTIONS: { days: number | null; readonly label: string }[] = [
	{
		days: 30,
		get label() {
			return t('team.exp30');
		}
	},
	{
		days: 90,
		get label() {
			return t('team.exp90');
		}
	},
	{
		days: 365,
		get label() {
			return t('team.exp365');
		}
	},
	{
		days: null,
		get label() {
			return t('team.expNever');
		}
	}
];

/** YYYY-MM-DD the token would expire on, or null for "never". */
export function expiryDate(days: number | null, now: Date = new Date()): string | null {
	if (days === null) return null;
	return new Date(now.getTime() + days * 86_400_000).toISOString().slice(0, 10);
}

/** Typed confirmation for destructive actions: exact name, surrounding spaces ignored. */
export function confirmMatches(typed: string, name: string): boolean {
	return name !== '' && typed.trim() === name;
}

/** Sign-in link that returns to `next` (same-origin paths only; see ../auth/next). */
export { loginHref } from '../auth/next';

export function pageLabel(page: AuditPage): string {
	if (page.total === 0) return t('team.noEntries');
	const first = page.offset + 1;
	const last = Math.min(page.offset + page.rows.length, page.total);
	return t('team.pageOf', { first, last, total: page.total });
}

function shortValue(v: unknown): string {
	if (v === null || v === undefined) return '—';
	if (typeof v === 'string') return v.length > 40 ? v.slice(0, 39) + '…' : v;
	if (typeof v === 'number' || typeof v === 'boolean') return String(v);
	if (Array.isArray(v)) return `[${v.length}]`;
	return '{…}';
}

/** One line for an audit diff: `name: A → B · via: dashboard`. */
export function summarizeDiff(diff: Record<string, unknown>): string {
	return Object.entries(diff)
		.map(([k, v]) => {
			if (v && typeof v === 'object' && !Array.isArray(v) && 'from' in v && 'to' in v) {
				const change = v as { from: unknown; to: unknown };
				return `${k}: ${shortValue(change.from)} → ${shortValue(change.to)}`;
			}
			return `${k}: ${shortValue(v)}`;
		})
		.join(' · ');
}

/* Demo store (standalone dashboard only) */

interface DemoState {
	members: Member[];
	invites: Invite[];
	tokens: ApiToken[];
	org: OrgSettings;
	sites: OrgSite[];
	audit: AuditRow[];
}

let demo: DemoState = freshDemo();

function freshDemo(): DemoState {
	return {
		members: mock.getMembers(),
		invites: [],
		tokens: mock.getApiTokens(),
		org: mock.getOrgSettings(),
		sites: mock.getSites().map((s) => ({
			...s,
			domains: [s.domain],
			status: 'active',
			dataRegion: 'eu',
			createdAt: null
		})),
		audit: []
	};
}

export function resetDemo(): void {
	demo = freshDemo();
}

const DEMO_ROLE: Role = 'owner';

/** The demo answers 409 (like the control plane) when the last owner is touched. */
function lastOwner(m: Member): boolean {
	return m.role === 'owner' && ownerCount(demo.members) <= 1;
}

function refuse(reason: string | null, status = 403): void {
	if (reason) throw new ApiError(reason, status);
}

function demoId(prefix: string): string {
	return `${prefix}_demo_${Math.random().toString(36).slice(2, 10)}`;
}

function log(action: string, target: string, diff: Record<string, unknown> = {}): void {
	demo.audit.unshift({
		id: demoId('aud'),
		at: new Date().toISOString(),
		actor: 'demo',
		action,
		target,
		diff
	});
}

function findMember(id: string): Member {
	const m = demo.members.find((x) => x.id === id);
	if (!m) throw new ApiError('Member not found', 404);
	return m;
}

const local = {
	me: (): Me => ({
		userId: 'u_1',
		email: 'you@example.com',
		role: DEMO_ROLE,
		open: true,
		orgId: 'org_demo',
		orgName: demo.org.orgName
	}),
	changeRole(id: string, role: Role): Member {
		const m = findMember(id);
		const reason = roleChangeBlock(DEMO_ROLE, m, role, demo.members);
		refuse(reason, lastOwner(m) ? 409 : 403);
		if (m.role !== role) log('member.role_changed', m.email, { from: m.role, to: role });
		m.role = role;
		return { ...m };
	},
	removeMember(id: string): void {
		const m = findMember(id);
		const reason = removeBlock(DEMO_ROLE, m, demo.members);
		refuse(reason, lastOwner(m) ? 409 : 403);
		demo.members = demo.members.filter((x) => x.id !== id);
		log('member.removed', m.email);
	},
	invite(email: string, role: Role): Invite {
		refuse(emailError(email), 422);
		const addr = email.trim().toLowerCase();
		if (demo.members.some((m) => m.email === addr))
			throw new ApiError(`${addr} is already a member.`, 409);
		if (demo.invites.some((i) => i.email === addr))
			throw new ApiError(`${addr} already has a pending invite. Resend it instead.`, 409);
		const now = new Date();
		const invite: Invite = {
			id: demoId('inv'),
			email: addr,
			role,
			invitedBy: 'demo',
			createdAt: now.toISOString(),
			sentAt: now.toISOString(),
			expiresAt: new Date(now.getTime() + 7 * 86_400_000).toISOString(),
			status: 'pending'
		};
		demo.invites.unshift(invite);
		log('member.invited', addr, { role });
		return { ...invite };
	},
	resend(id: string): Invite {
		const invite = demo.invites.find((i) => i.id === id);
		if (!invite) throw new ApiError('Invite not found', 404);
		const now = new Date();
		invite.sentAt = now.toISOString();
		invite.expiresAt = new Date(now.getTime() + 7 * 86_400_000).toISOString();
		invite.status = 'pending';
		return { ...invite };
	},
	revoke(id: string): void {
		demo.invites = demo.invites.filter((i) => i.id !== id);
	},
	createToken(label: string, days: number | null): MintedToken {
		refuse(tokenLabelError(label, demo.tokens), 422);
		const rand = () => Math.random().toString(36).slice(2, 12);
		const secret = `fpm_${rand()}${rand()}${rand()}`;
		const token: ApiToken = {
			id: demoId('mgt'),
			label: cleanName(label),
			prefix: secret.slice(0, 12) + '…',
			createdAt: new Date().toISOString().slice(0, 10),
			lastUsed: null,
			expiresAt: expiryDate(days)
		};
		demo.tokens = [...demo.tokens, token];
		log('mgmt_token.created', token.label);
		return { token: { ...token }, secret };
	},
	revokeToken(id: string): void {
		demo.tokens = demo.tokens.filter((t) => t.id !== id);
	},
	setMfaRequirement(required: boolean, graceDays: MfaGraceDays): OrgSettings {
		const now = new Date();
		const due = new Date(now.getTime() + graceDays * 86_400_000);
		log(required ? 'org.mfa_required' : 'org.mfa_not_required', 'org_demo', { graceDays });
		demo.org = {
			...demo.org,
			mfaRequired: required,
			mfaGraceDays: required ? graceDays : 0,
			mfaRequiredAt: required ? now.toISOString() : null,
			mfaDeadline: required ? due.toISOString() : null
		};
		return { ...demo.org };
	},
	renameOrg(name: string): OrgSettings {
		const clean = cleanName(name);
		refuse(clean ? null : 'The organization needs a name.', 422);
		log('org.updated', 'org_demo', { name: { from: demo.org.orgName, to: clean } });
		demo.org = { ...demo.org, orgName: clean };
		return { ...demo.org };
	},
	renameSite(id: string, name: string): OrgSite {
		const site = demo.sites.find((s) => s.id === id);
		if (!site) throw new ApiError('Site not found', 404);
		const clean = cleanName(name);
		refuse(clean ? null : 'The site needs a name.', 422);
		site.name = clean;
		return { ...site };
	},
	deleteSite(id: string, confirm: string): void {
		const site = demo.sites.find((s) => s.id === id);
		if (!site) throw new ApiError('Site not found', 404);
		if (!confirmMatches(confirm, site.name))
			throw new ApiError(`Type the site name "${site.name}" to confirm.`, 422);
		demo.sites = demo.sites.filter((s) => s.id !== id);
		log('site.deleted', id, { name: site.name });
	},
	audit(limit: number, offset: number): AuditPage {
		return {
			rows: demo.audit.slice(offset, offset + limit),
			total: demo.audit.length,
			limit,
			offset
		};
	}
};

/* API */

const enc = encodeURIComponent;

export const teamApi = {
	me: async (): Promise<Me> => (hasControlPlane() ? call('GET', '/org/me') : local.me()),

	members: async (): Promise<Member[]> =>
		hasControlPlane() ? call('GET', '/org/members') : demo.members.map((m) => ({ ...m })),
	changeRole: async (id: string, role: Role): Promise<Member> =>
		hasControlPlane()
			? call('PATCH', `/org/members/${enc(id)}`, { role })
			: local.changeRole(id, role),
	removeMember: async (id: string): Promise<void> =>
		hasControlPlane() ? call('DELETE', `/org/members/${enc(id)}`) : local.removeMember(id),

	invites: async (): Promise<Invite[]> =>
		hasControlPlane() ? call('GET', '/org/invites') : demo.invites.map((i) => ({ ...i })),
	invite: async (email: string, role: Role): Promise<Invite> =>
		hasControlPlane()
			? call('POST', '/org/invites', { email: email.trim(), role, locale: i18n.locale })
			: local.invite(email, role),
	resendInvite: async (id: string): Promise<Invite> =>
		hasControlPlane()
			? call('POST', `/org/invites/${enc(id)}/resend`, { locale: i18n.locale })
			: local.resend(id),
	revokeInvite: async (id: string): Promise<void> =>
		hasControlPlane() ? call('DELETE', `/org/invites/${enc(id)}`) : local.revoke(id),

	tokens: async (): Promise<ApiToken[]> =>
		hasControlPlane() ? call('GET', '/org/tokens') : demo.tokens.map((t) => ({ ...t })),
	createToken: async (label: string, expiresInDays: number | null): Promise<MintedToken> =>
		hasControlPlane()
			? call('POST', '/org/tokens', { label: cleanName(label), expiresInDays })
			: local.createToken(label, expiresInDays),
	revokeToken: async (id: string): Promise<void> =>
		hasControlPlane() ? call('DELETE', `/org/tokens/${enc(id)}`) : local.revokeToken(id),

	org: async (): Promise<OrgSettings> =>
		hasControlPlane() ? call('GET', '/org/settings') : { ...demo.org },
	renameOrg: async (orgName: string): Promise<OrgSettings> =>
		hasControlPlane()
			? call('PATCH', '/org/settings', { orgName: cleanName(orgName) })
			: local.renameOrg(orgName),

	/** Owner-only; the owner needs two-factor on their own account first. */
	setMfaRequirement: async (required: boolean, graceDays: MfaGraceDays): Promise<OrgSettings> =>
		hasControlPlane()
			? call('PUT', '/org/mfa-requirement', { required, graceDays })
			: local.setMfaRequirement(required, graceDays),

	sites: async (): Promise<OrgSite[]> =>
		hasControlPlane() ? call('GET', '/org/sites') : demo.sites.map((s) => ({ ...s })),
	renameSite: async (id: string, name: string): Promise<OrgSite> =>
		hasControlPlane()
			? call('PATCH', `/org/sites/${enc(id)}`, { name: cleanName(name) })
			: local.renameSite(id, name),
	deleteSite: async (id: string, confirm: string): Promise<void> =>
		hasControlPlane()
			? call('DELETE', `/org/sites/${enc(id)}`, { confirm: confirm.trim() })
			: local.deleteSite(id, confirm),

	audit: async (limit: number, offset: number): Promise<AuditPage> =>
		hasControlPlane()
			? call('GET', `/org/audit?limit=${limit}&offset=${offset}`)
			: local.audit(limit, offset),

	/** The signed-in user's email, or null when there is no session (401). */
	signedInEmail: async (): Promise<string | null> => {
		let res: Response;
		try {
			res = await fetch(`${controlBase()}/auth/me`, {
				credentials: 'include',
				signal: AbortSignal.timeout(6000),
				headers: { accept: 'application/json' }
			});
		} catch {
			throw new ApiError('The control plane could not be reached. Try again in a moment.', 0);
		}
		if (res.status === 401) return null;
		if (!res.ok) throw new ApiError(`The control plane answered ${res.status}.`, res.status);
		return ((await res.json()) as { email?: string }).email || null;
	},

	/* Accepting an invite is not scoped to the selected site. */
	invitePreview: async (token: string): Promise<InvitePreview> =>
		call('GET', `/invites/${enc(token)}`, undefined, { site: false }),
	/** `acceptTerms`: the account has no consent on record yet (a sign-in link created it). */
	acceptInvite: async (
		token: string,
		acceptTerms = false
	): Promise<{ orgId: string; orgName: string; role: Role }> =>
		call(
			'POST',
			`/invites/${enc(token)}/accept`,
			acceptTerms ? { accept_terms: true } : undefined,
			{ site: false }
		)
};
