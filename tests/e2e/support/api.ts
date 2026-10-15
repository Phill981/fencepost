/**
 * Fast setup through the control plane's HTTP API, for scenarios whose UI path
 * is covered by another spec. Calls go through `context.request`, which shares
 * the browser context's cookies: signing in here signs the page in too.
 */
import { expect, type APIRequestContext, type BrowserContext } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { CONTROL, INTERNAL_TOKEN } from './env';

export function uniqueEmail(tag: string): string {
	return `${tag}-${randomBytes(5).toString('hex')}@e2e.fencepost.dev`;
}

export function uniqueName(tag: string): string {
	return `${tag} ${randomBytes(3).toString('hex')}`;
}

/** The session's CSRF token, from the readable fp_csrf cookie. */
export async function csrfToken(context: BrowserContext): Promise<string> {
	const cookie = (await context.cookies(CONTROL)).find((c) => c.name === 'fp_csrf');
	if (!cookie) throw new Error('no fp_csrf cookie: not signed in');
	return decodeURIComponent(cookie.value);
}

export function tokenOf(devLink: string): string {
	const token = new URL(devLink).searchParams.get('token');
	if (!token) throw new Error(`no token in ${devLink}`);
	return token;
}

export class Api {
	constructor(readonly context: BrowserContext) {}

	get request(): APIRequestContext {
		return this.context.request;
	}

	async send<T = unknown>(method: string, path: string, data?: unknown): Promise<T> {
		const headers: Record<string, string> = {};
		if (method !== 'GET') headers['x-csrf-token'] = await csrfToken(this.context).catch(() => '');
		const res = await this.request.fetch(`${CONTROL}${path}`, { method, data, headers });
		expect(res.ok(), `${method} ${path} -> ${res.status()} ${await res.text()}`).toBeTruthy();
		return (res.status() === 204 ? undefined : await res.json()) as T;
	}

	/** A sign-in link for `email` (creates the account with org `org` when new). */
	async signupLink(email: string, org: string, name = 'E2E User', next?: string): Promise<string> {
		const body = await this.send<{ dev_link?: string }>('POST', '/auth/signup', {
			email,
			name,
			org_name: org,
			accept_terms: true,
			next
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

	async me(): Promise<{ id: string; email: string; orgs: { id: string; name: string }[] }> {
		return this.send('GET', '/auth/me');
	}

	/** Sign up (user + org with the growth trial), signed in afterwards. */
	async signUp(tag: string, opts: { org?: string; email?: string } = {}) {
		const email = opts.email ?? uniqueEmail(tag);
		const org = opts.org ?? uniqueName(`${tag} org`);
		await this.verify(await this.signupLink(email, org));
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

	/** A signed-up user with one site and key: the shape every app screen needs. */
	async account(tag: string, opts: { org?: string; email?: string } = {}) {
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
