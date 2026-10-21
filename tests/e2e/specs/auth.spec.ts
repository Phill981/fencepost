import { expect, test, type Page } from '@playwright/test';
import { Api, csrfToken, expiredLinkToken, tokenOf } from '../support/api';
import { CONTROL, DASHBOARD } from '../support/env';

/** The dev-only button on the check-your-inbox screen opens the link on this origin. */
async function requestLinkInUi(page: Page, email: string) {
	await page.getByLabel('Work email').fill(email);
	await page.getByRole('button', { name: 'Email me a sign-in link' }).click();
	await expect(page.getByRole('heading', { name: 'Check your inbox' })).toBeVisible();
	await page.getByRole('link', { name: 'Open sign-in link' }).click();
}

test.describe('sign-in', () => {
	test('an existing account signs in and lands on next=', async ({ page, request }) => {
		const { email } = await new Api(request).account('login');

		await page.goto('/billing');
		await expect(page).toHaveURL(/\/login\?next=%2Fbilling$/);
		await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();

		await requestLinkInUi(page, email);
		await expect(page).toHaveURL(`${DASHBOARD}/billing`);
		await expect(page.getByRole('button', { name: new RegExp(email) })).toBeVisible();
	});

	for (const evil of ['//evil.example', 'https://evil.example/x', '/\\evil.example']) {
		test(`next=${evil} does not leave the origin`, async ({ page, request }) => {
			const { email } = await new Api(request).account('next');
			await page.goto(`/login?next=${encodeURIComponent(evil)}`);
			await requestLinkInUi(page, email);
			await expect(page).toHaveURL(`${DASHBOARD}/overview`);
		});
	}

	test('the control plane sanitises next= in the link itself', async ({ page, request }) => {
		const api = new Api(request);
		const { email } = await api.account('next-server');
		const link = await new Api(page.request).loginLink(email, '//evil.example/steal');
		await page.goto(`/login/verify?token=${encodeURIComponent(tokenOf(link))}`);
		await page.getByRole('button', { name: `Continue as ${email}` }).click();
		await expect(page).toHaveURL(`${DASHBOARD}/overview`);
	});

	test('a link this browser did not ask for asks first (login CSRF)', async ({ page, request }) => {
		// Someone else's link (here: requested through another client) must not
		// sign this browser in silently: the page names the account and waits.
		const { email } = await new Api(request).account('foreign-link');
		const link = await new Api(request).loginLink(email);
		await page.goto(`/login/verify?token=${encodeURIComponent(tokenOf(link))}`);
		await expect(page.getByRole('heading', { name: 'Sign in with this link?' })).toBeVisible();
		await expect(page.getByText(`This link signs you in as ${email}.`)).toBeVisible();
		expect((await page.request.get(`${CONTROL}/auth/me`)).status()).toBe(401);
		await page.getByRole('link', { name: 'Not me – back to sign-in' }).click();
		await expect(page).toHaveURL(`${DASHBOARD}/login`);
		expect((await page.request.get(`${CONTROL}/auth/me`)).status()).toBe(401);
		// The same link is still usable by its owner.
		await page.goto(`/login/verify?token=${encodeURIComponent(tokenOf(link))}`);
		await page.getByRole('button', { name: `Continue as ${email}` }).click();
		await expect(page).toHaveURL(`${DASHBOARD}/overview`);
	});

	test('a link works once; the second use shows the used state', async ({ browser, request }) => {
		const api = new Api(request);
		const { email } = await api.account('used');
		const link = await api.loginLink(email);
		const path = `/login/verify?token=${encodeURIComponent(tokenOf(link))}`;

		const first = await browser.newPage();
		await first.goto(path);
		await first.getByRole('button', { name: `Continue as ${email}` }).click();
		await expect(first).toHaveURL(`${DASHBOARD}/overview`);
		await first.close();

		const second = await browser.newPage();
		await second.goto(path);
		await expect(second.getByRole('heading', { name: 'This link was already used' })).toBeVisible();
		// The token is taken out of the address bar before anything else runs.
		await expect(second).toHaveURL(`${DASHBOARD}/login/verify`);
		await second.getByRole('link', { name: 'Send a new link' }).click();
		await expect(second).toHaveURL(`${DASHBOARD}/login`);
		await second.close();
	});

	test('an expired link shows the expired state', async ({ page, request }) => {
		const { email } = await new Api(request).account('expired');
		await page.goto(`/login/verify?token=${encodeURIComponent(expiredLinkToken(email))}`);
		await expect(page.getByRole('heading', { name: 'This link has expired' })).toBeVisible();
		await expect(page.getByRole('alert')).toContainText('Sign-in links work for 15 minutes');
	});

	test('a tampered link shows the invalid state', async ({ page }) => {
		await page.goto('/login/verify?token=not-a-real-token');
		await expect(page.getByRole('heading', { name: 'This link is not valid' })).toBeVisible();
	});
});

test.describe('session', () => {
	test('sign out ends the session server-side: the old cookie gets 401', async ({
		page,
		playwright
	}) => {
		const api = new Api(page.request);
		const { email } = await api.account('logout');
		const { cookies } = await page.context().storageState();
		expect(cookies.some((c) => c.name === 'fp_session')).toBe(true);

		await page.goto('/overview');
		await page.getByRole('button', { name: new RegExp(email) }).click();
		await page.getByRole('menuitem', { name: 'Sign out' }).click();
		await expect(page).toHaveURL(`${DASHBOARD}/login`);

		// A copy of the cookie taken before signing out no longer works.
		const copy = await playwright.request.newContext({ storageState: { cookies, origins: [] } });
		expect((await copy.get(`${CONTROL}/auth/me`)).status()).toBe(401);
		await copy.dispose();

		await page.goto('/settings');
		await expect(page).toHaveURL(/\/login\?next=%2Fsettings$/);
	});
});

test.describe('CSRF', () => {
	test('a cookie-authenticated mutation needs X-CSRF-Token and a trusted Origin', async ({
		page
	}) => {
		const api = new Api(page.request);
		await api.account('csrf');
		const token = await csrfToken(page.request);
		const body = { label: 'csrf probe' };

		const bare = await page.request.post(`${CONTROL}/api/v1/org/tokens`, { data: body });
		expect(bare.status()).toBe(403);
		expect(await bare.json()).toMatchObject({ code: 'csrf' });

		const wrong = await page.request.post(`${CONTROL}/api/v1/org/tokens`, {
			data: body,
			headers: { 'x-csrf-token': 'x'.repeat(token.length) }
		});
		expect(wrong.status()).toBe(403);

		const foreign = await page.request.post(`${CONTROL}/api/v1/org/tokens`, {
			data: body,
			headers: { 'x-csrf-token': token, origin: 'https://evil.example' }
		});
		expect(foreign.status()).toBe(403);

		const ok = await page.request.post(`${CONTROL}/api/v1/org/tokens`, {
			data: body,
			headers: { 'x-csrf-token': token, origin: DASHBOARD }
		});
		expect(ok.status()).toBe(201);
	});
});
