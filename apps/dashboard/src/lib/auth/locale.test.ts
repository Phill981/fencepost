import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('$env/dynamic/public', () => ({ env: { PUBLIC_CONTROL_URL: 'http://control.test' } }));

import { i18n, setLocale } from '$lib/i18n/locale.svelte';
import { chooseLocale } from './locale';
import { session } from './session.svelte';

const json = (body: unknown) =>
	new Response(JSON.stringify(body), {
		status: 200,
		headers: { 'content-type': 'application/json' }
	});

afterEach(() => {
	session.me = null;
	setLocale('en');
	vi.unstubAllGlobals();
});

describe('chooseLocale', () => {
	it('signed out: applies the language and calls nothing', async () => {
		const fetchFn = vi.fn();
		vi.stubGlobal('fetch', fetchFn);
		await chooseLocale('de');
		expect(i18n.locale).toBe('de');
		expect(fetchFn).not.toHaveBeenCalled();
	});

	it('signed in: saves the choice on the account', async () => {
		session.me = { id: 'u1', email: 'a@example.com', orgs: [], locale: null };
		const fetchFn = vi.fn(async () =>
			json({ id: 'u1', email: 'a@example.com', orgs: [], locale: 'de' })
		);
		vi.stubGlobal('fetch', fetchFn);
		await chooseLocale('de');
		expect(i18n.locale).toBe('de');
		expect(fetchFn).toHaveBeenCalledOnce();
		expect(session.me?.locale).toBe('de');
		// Same language again: nothing to save.
		await chooseLocale('de');
		expect(fetchFn).toHaveBeenCalledOnce();
	});

	it('a failed save keeps the local choice', async () => {
		session.me = { id: 'u1', email: 'a@example.com', orgs: [], locale: 'en' };
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => {
				throw new TypeError('offline');
			})
		);
		await chooseLocale('de');
		expect(i18n.locale).toBe('de');
		expect(session.me?.locale).toBe('en');
	});
});
