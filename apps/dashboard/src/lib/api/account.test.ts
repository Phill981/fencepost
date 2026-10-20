import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({
	PUBLIC_CONTROL_URL: 'http://control.test' as string | undefined
}));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import { ApiError } from './auth';
import { accountApi } from './account';

const json = (body: unknown, status = 200) =>
	new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

function calls(fetchFn: ReturnType<typeof vi.fn>) {
	return (fetchFn.mock.calls as unknown as [string, RequestInit][]).map(([url, init]) => ({
		url,
		method: init.method,
		body: init.body ? JSON.parse(String(init.body)) : undefined
	}));
}

afterEach(() => vi.unstubAllGlobals());

describe('account client', () => {
	it('saves single notification kinds and the master switch', async () => {
		const fetchFn = vi.fn(async () => json({ all_enabled: true, kinds: {}, groups: {} }));
		vi.stubGlobal('fetch', fetchFn);
		await accountApi.saveNotifications({ kinds: { spike: false } });
		await accountApi.saveNotifications({ all: false });
		expect(calls(fetchFn)).toEqual([
			{
				url: 'http://control.test/auth/notifications',
				method: 'PUT',
				body: { kinds: { spike: false } }
			},
			{ url: 'http://control.test/auth/notifications', method: 'PUT', body: { all: false } }
		]);
	});

	it('requests, cancels and confirms an email change', async () => {
		const fetchFn = vi.fn(async (_url: string, init: RequestInit) =>
			init.method === 'DELETE' ? new Response(null, { status: 204 }) : json({ ok: true })
		);
		vi.stubGlobal('fetch', fetchFn);
		await accountApi.requestEmailChange('new@example.org');
		await accountApi.cancelEmailChange();
		await accountApi.confirmEmailChange('tok');
		expect(
			calls(fetchFn).map((c) => `${c.method} ${c.url.replace('http://control.test', '')}`)
		).toEqual([
			'POST /auth/email-change',
			'DELETE /auth/email-change',
			'POST /auth/email-change/confirm'
		]);
		expect(calls(fetchFn)[2].body).toEqual({ token: 'tok' });
	});

	it('surfaces the coded refusal of a last-owner deletion', async () => {
		vi.stubGlobal(
			'fetch',
			vi.fn(async () =>
				json(
					{ detail: { code: 'last_owner', message: 'Make one of them an owner first.', orgs: [] } },
					409
				)
			)
		);
		const err = await accountApi.deleteAccount({ delete_owned_orgs: false }).catch((e) => e);
		expect(err).toBeInstanceOf(ApiError);
		expect([err.status, err.code]).toEqual([409, 'last_owner']);
	});

	it('keeps the language local when the control plane cannot store it yet', async () => {
		for (const status of [404, 405, 422]) {
			vi.stubGlobal(
				'fetch',
				vi.fn(async () => json({ detail: 'nope' }, status))
			);
			expect(await accountApi.saveLocale('de')).toBeNull();
		}
		const fetchFn = vi.fn(async () =>
			json({ id: 'usr_1', email: 'a@b.c', orgs: [], locale: 'de' })
		);
		vi.stubGlobal('fetch', fetchFn);
		expect((await accountApi.saveLocale('de'))?.locale).toBe('de');
		expect(calls(fetchFn)[0]).toEqual({
			url: 'http://control.test/auth/me',
			method: 'PATCH',
			body: { locale: 'de' }
		});
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => json({ detail: 'boom' }, 500))
		);
		await expect(accountApi.saveLocale('en')).rejects.toBeInstanceOf(ApiError);
	});
});
