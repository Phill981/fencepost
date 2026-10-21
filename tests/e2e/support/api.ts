/**
 * Fast setup through the control plane's HTTP API, for scenarios whose UI path
 * is covered by another spec. Built on any APIRequestContext: with
 * `page.request` (or `context.request`) it shares the browser context's
 * cookies, so signing in here signs the page in too; with the `request`
 * fixture it is a separate client (another user, an old cookie).
 */
import { expect, request as playwrightRequest, type APIRequestContext } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { join } from 'node:path';
import { CONTROL, CONTROL_DIR, INTERNAL_TOKEN, REPO, RUN_DIR, SECRET_KEY } from './env';
import { linkFromEmail } from './outbox';

export function uniqueEmail(tag: string): string {
	return `${tag}-${randomBytes(5).toString('hex')}@e2e.fencepost.dev`;
}

export function uniqueName(tag: string): string {
	return `${tag} ${randomBytes(3).toString('hex')}`;
}

/** The session's CSRF token, from the readable fp_csrf cookie ('' when signed out). */
export async function csrfToken(request: APIRequestContext): Promise<string> {
	const { cookies } = await request.storageState();
	const cookie = cookies.find((c) => c.name === 'fp_csrf');
	return cookie ? decodeURIComponent(cookie.value) : '';
}

/** A sign-in link token for `email` that expired an hour ago (support/mint_expired_link.py). */
export function expiredLinkToken(email: string): string {
	return execFileSync(
		'uv',
		[
			'run',
			'--project',
			CONTROL_DIR,
			'python',
			join(REPO, 'tests/e2e/support/mint_expired_link.py'),
			SECRET_KEY,
			email
		],
		{ cwd: CONTROL_DIR, encoding: 'utf8' }
	).trim();
}

/**
 * Fire a spike alert at webhook destination `destId` on the main control
 * plane (support/fire_webhook_alert.py): it is queued like a real alert and
 * the running control plane's worker sends it. Returns the event id.
 */
export function fireWebhookAlert(destId: string): string {
	return execFileSync(
		'uv',
		[
			'run',
			'--project',
			CONTROL_DIR,
			'python',
			join(REPO, 'tests/e2e/support/fire_webhook_alert.py'),
			join(RUN_DIR, 'control.db'),
			SECRET_KEY,
			destId
		],
		{ cwd: CONTROL_DIR, encoding: 'utf8' }
	).trim();
}

export function tokenOf(devLink: string): string {
	const token = new URL(devLink).searchParams.get('token');
	if (!token) throw new Error(`no token in ${devLink}`);
	return token;
}

export class Api {
	/** `base`: another control plane than the default one (the two-host project). */
	constructor(
		readonly request: APIRequestContext,
		readonly base: string = CONTROL
	) {}

	async send<T = unknown>(method: string, path: string, data?: unknown): Promise<T> {
		const headers: Record<string, string> = {};
		if (method !== 'GET') headers['x-csrf-token'] = await csrfToken(this.request);
		const res = await this.request.fetch(`${this.base}${path}`, { method, data, headers });
		expect(res.ok(), `${method} ${path} -> ${res.status()} ${await res.text()}`).toBeTruthy();
		return (res.status() === 204 ? undefined : await res.json()) as T;
	}

	/** Sign-up step 1: a link that creates the account (no org yet) when opened. */
	async signupLink(email: string, next?: string, plan?: string): Promise<string> {
		const body = await this.send<{ dev_link?: string }>('POST', '/auth/signup', {
			email,
			first_name: 'E2E',
			last_name: 'User',
			accept_terms: true,
			next,
			...(plan ? { plan } : {})
		});
		expect(body.dev_link, 'dev_link (FENCEPOST_ENVIRONMENT=test)').toBeTruthy();
		return body.dev_link!;
	}

	async loginLink(email: string, next?: string): Promise<string> {
		const body = await this.send<{ dev_link?: string }>('POST', '/auth/magic-link', {
			email,
			next
		});
		return body.dev_link!;
	}

	async verify(link: string): Promise<{ mfa_required?: boolean; next: string }> {
		return this.send('POST', '/auth/verify', { token: tokenOf(link) });
	}

	async me(): Promise<{
		id: string;
		email: string;
		needs_company?: boolean;
		locale?: string | null;
		orgs: { id: string; name: string }[];
	}> {
		return this.send('GET', '/auth/me');
	}

	/** Sign-up step 2: the company (creates the org with the growth trial). */
	async company(org: string, extra: Record<string, unknown> = {}) {
		return this.send('POST', '/auth/signup/company', {
			company_name: org,
			website: 'e2e.example.com',
			country: 'AT',
			job_role: 'developer',
			company_size: '2-10',
			primary_goals: ['stop_ai_training'],
			...extra
		});
	}

	/**
	 * Sign up through both steps (user, then org with the growth trial),
	 * signed in afterwards. The
	 * first-login tour is marked as seen unless `tour: true`, so specs that are
	 * not about it find the screens without the overlay (tour.spec.ts opts in).
	 */
	async signUp(tag: string, opts: { org?: string; email?: string; tour?: boolean } = {}) {
		const email = opts.email ?? uniqueEmail(tag);
		const org = opts.org ?? uniqueName(`${tag} org`);
		await this.verify(await this.signupLink(email));
		// A known address (e.g. a seeded admin) only signs in: no second org.
		if ((await this.me()).needs_company) await this.company(org);
		if (!opts.tour) await this.send('POST', '/auth/tour', { state: 'dismissed' });
		const me = await this.me();
		return { email, org, orgId: me.orgs[0].id, userId: me.id };
	}

	async createSite(orgId: string, domain: string) {
		return this.send<{ id: string; name: string }>('POST', `/api/v1/orgs/${orgId}/sites`, {
			name: domain,
			domains: [domain],
			data_region: 'eu'
		});
	}

	async createKey(siteId: string) {
		return this.send<{ id: string; secret: string; prefix: string }>(
			'POST',
			`/api/v1/sites/${siteId}/keys`,
			{ type: 'live' }
		);
	}

	/**
	 * Invite `email` into the org and accept the invite as that person (a
	 * separate client): nobody joins an org without accepting. The person can
	 * sign in with a login link afterwards.
	 */
	async addMember(orgId: string, email: string, role = 'member') {
		await this.send('POST', `/api/v1/orgs/${orgId}/members`, { email, role });
		const link = await linkFromEmail([email], /\/invite\/fpi_[A-Za-z0-9_-]+/);
		const token = link.split('/invite/')[1];
		const context = await playwrightRequest.newContext();
		try {
			const invitee = new Api(context, this.base);
			await invitee.verify(await invitee.signupLink(email));
			await invitee.send('POST', `/api/v1/invites/${token}/accept`, { accept_terms: true });
		} finally {
			await context.dispose();
		}
	}

	/** A signed-up user with one site and key: the shape every app screen needs. */
	async account(tag: string, opts: { org?: string; email?: string; tour?: boolean } = {}) {
		const user = await this.signUp(tag, opts);
		const domain = `${tag.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${randomBytes(3).toString('hex')}.example.com`;
		const site = await this.createSite(user.orgId, domain);
		const key = await this.createKey(site.id);
		return { ...user, site, domain, key };
	}
}

/**
 * What decide does when an SDK fetches its license: the internal entitlements
 * call with the SDK's key. It stamps `api_keys.last_seen_at`, which
 * `/api/v1/sdk/status` (the onboarding "first event" check and the Install
 * screen's heartbeat) reads.
 */
export async function sdkCheckIn(request: APIRequestContext, secret: string, host?: string) {
	const res = await request.get(`${CONTROL}/internal/v1/entitlements`, {
		headers: { 'x-internal-token': INTERNAL_TOKEN, 'x-fencepost-key': secret },
		params: host ? { host } : undefined
	});
	expect(res.status()).toBe(200);
	return res.json();
}
