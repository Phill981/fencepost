import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({
	PUBLIC_CONTROL_URL: 'http://control.test' as string | undefined
}));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import { i18n, setLocale } from '$lib/i18n/locale.svelte';
import { ApiError, auth, parseDetail } from './auth';

const json = (body: unknown, status = 200) =>
	new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

afterEach(() => {
	envMock.PUBLIC_CONTROL_URL = 'http://control.test';
	vi.unstubAllGlobals();
});

describe('parseDetail', () => {
	it('reads string, coded and validation details', () => {
		expect(parseDetail(402, { detail: 'Upgrade' }).message).toBe('Upgrade');
		const coded = parseDetail(400, { detail: { code: 'used', message: 'Already used.' } });
		expect([coded.code, coded.message]).toEqual(['used', 'Already used.']);
		const v = parseDetail(422, { detail: [{ loc: ['body', 'email'], msg: 'not an email' }] });
		expect(v.message).toBe('email: not an email');
		expect(parseDetail(500, null).message).toBe('Request failed (500)');
	});
});

describe('auth client', () => {
	it('sends JSON POSTs with the session cookie', async () => {
		const fetchFn = vi.fn(async () => json({ sent: true }));
		vi.stubGlobal('fetch', fetchFn);
		await auth.requestLink('a@example.com', '/bots');
		const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit];
		expect(url).toBe('http://control.test/auth/magic-link');
		expect(init.method).toBe('POST');
		expect(init.credentials).toBe('include');
		expect(new Headers(init.headers).get('content-type')).toBe('application/json');
		expect(JSON.parse(String(init.body))).toEqual({
			email: 'a@example.com',
			next: '/bots',
			locale: i18n.locale
		});
	});

	it('sends the current language with sign-up and sign-in requests', async () => {
		const fetchFn = vi.fn(async () => json({ sent: true }));
		vi.stubGlobal('fetch', fetchFn);
		setLocale('de');
		await auth.requestLink('a@example.com', '/');
		await auth.signup({
			email: 'a@example.com',
			first_name: 'A',
			last_name: 'B',
			accept_terms: true,
			marketing_opt_in: false,
			next: '/'
		});
		const bodies = fetchFn.mock.calls.map((c) =>
			JSON.parse(String((c as unknown as [string, RequestInit])[1].body))
		);
		expect(bodies.map((b) => b.locale)).toEqual(['de', 'de']);
		setLocale('en');
	});

	it("me() switches to the account's language; null leaves the browser's", async () => {
		setLocale('en');
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => json({ id: 'u', email: 'a@example.com', orgs: [], locale: 'de' }))
		);
		await auth.me();
		expect(i18n.locale).toBe('de');
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => json({ id: 'u', email: 'a@example.com', orgs: [], locale: null }))
		);
		await auth.me();
		expect(i18n.locale).toBe('de');
		setLocale('en');
	});

	it('setLocale() patches /auth/me', async () => {
		const fetchFn = vi.fn(async () => json({ id: 'u', email: 'a', orgs: [], locale: 'de' }));
		vi.stubGlobal('fetch', fetchFn);
		const me = await auth.setLocale('de');
		const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit];
		expect([url, init.method, init.body]).toEqual([
			'http://control.test/auth/me',
			'PATCH',
			'{"locale":"de"}'
		]);
		expect(me.locale).toBe('de');
	});

	it('me() is null without a session and throws on other failures', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => json({ detail: 'Not authenticated' }, 401))
		);
		expect(await auth.me()).toBeNull();
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => json({ detail: 'boom' }, 500))
		);
		await expect(auth.me()).rejects.toBeInstanceOf(ApiError);
	});

	it('hasSession() probes the CSRF endpoint, which never answers 401', async () => {
		const fetchFn = vi.fn(async () => json({ token: null }));
		vi.stubGlobal('fetch', fetchFn);
		expect(await auth.hasSession()).toBe(false);
		expect((fetchFn.mock.calls[0] as unknown as [string])[0]).toBe('http://control.test/auth/csrf');
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => json({ token: 'tok' }))
		);
		expect(await auth.hasSession()).toBe(true);
	});

	it('surfaces link error codes from verify', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => json({ detail: { code: 'expired', message: 'Expired.' } }, 400))
		);
		await expect(auth.verify('t')).rejects.toMatchObject({ status: 400, code: 'expired' });
	});

	it('reports an unreachable control plane as status 0', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => {
				throw new TypeError('fetch failed');
			})
		);
		await expect(auth.config()).rejects.toMatchObject({ status: 0 });
	});

	it('builds the GitHub URL with an encoded next', () => {
		expect(auth.githubUrl('/traffic?range=7d')).toBe(
			'http://control.test/auth/github?next=%2Ftraffic%3Frange%3D7d'
		);
	});
});
