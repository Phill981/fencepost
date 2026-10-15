import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import { CSRF_HEADER, csrfHeaders, primeCsrfToken, setCsrfToken } from './csrf';
import { auth } from './auth';
import { api } from './index';

function stubFetch(impl: (url: string, init?: RequestInit) => Response) {
	const fn = vi.fn(async (url: string | URL | Request, init?: RequestInit) =>
		impl(String(url), init)
	);
	vi.stubGlobal('fetch', fn);
	return fn;
}

afterEach(() => {
	vi.unstubAllGlobals();
	envMock.PUBLIC_CONTROL_URL = '';
	setCsrfToken(null);
});

describe('csrfHeaders', () => {
	it('sends nothing for safe methods or without a token', () => {
		setCsrfToken('tok');
		expect(csrfHeaders('GET')).toEqual({});
		setCsrfToken(null);
		expect(csrfHeaders('POST')).toEqual({});
	});

	it('reads the readable cookie when the dashboard shares the origin', () => {
		vi.stubGlobal('document', { cookie: 'theme=dark; fp_csrf=abc123' });
		expect(csrfHeaders('DELETE')).toEqual({ [CSRF_HEADER]: 'abc123' });
	});

	it('primes the token from /auth/csrf with credentials', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example/';
		const fn = stubFetch(() => Response.json({ token: 'from-server' }));
		await primeCsrfToken();
		expect(fn.mock.calls[0][0]).toBe('https://cp.example/auth/csrf');
		expect(fn.mock.calls[0][1]?.credentials).toBe('include');
		expect(csrfHeaders('PUT')).toEqual({ [CSRF_HEADER]: 'from-server' });
	});

	it('auth calls remember the token from /auth/verify and send it on logout', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example';
		const fn = stubFetch((url) =>
			url.endsWith('/auth/verify')
				? Response.json({ ok: true, next: '/overview', created: false, csrf_token: 'v1' })
				: new Response(null, { status: 204 })
		);
		await auth.verify('tok');
		await auth.logout();
		const init = fn.mock.calls[1][1] as RequestInit;
		expect((init.headers as Record<string, string>)[CSRF_HEADER]).toBe('v1');
		expect(csrfHeaders('POST')).toEqual({}); // forgotten after logout
	});

	it('mutating api calls carry the token and the session cookie', async () => {
		envMock.PUBLIC_CONTROL_URL = 'https://cp.example';
		setCsrfToken('t1');
		const fn = stubFetch(() => Response.json({ siteKey: 'fp_live_x' }));
		await api.rotateSiteKey();
		const init = fn.mock.calls[0][1] as RequestInit;
		expect(init.credentials).toBe('include');
		expect((init.headers as Record<string, string>)[CSRF_HEADER]).toBe('t1');
	});
});
