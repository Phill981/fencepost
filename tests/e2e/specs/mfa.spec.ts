import { expect, test, type Page } from '@playwright/test';
import { Api } from '../support/api';
import { CONTROL, DASHBOARD } from '../support/env';
import { totp } from '../support/totp';

async function signInToCodeStep(page: Page, email: string) {
	await page.goto('/login?next=%2Fsettings');
	await page.getByLabel('Work email').fill(email);
	await page.getByRole('button', { name: 'Email me a sign-in link' }).click();
	await page.getByRole('link', { name: 'Open sign-in link' }).click();
	await expect(page.getByRole('heading', { name: 'Two-factor authentication' })).toBeVisible();
}

async function signOut(page: Page, email: string) {
	await page.getByRole('button', { name: new RegExp(email) }).click();
	await page.getByRole('menuitem', { name: 'Sign out' }).click();
	await expect(page).toHaveURL(`${DASHBOARD}/login`);
}

test('TOTP: sign-in stops at the code step; wrong code, right code, a recovery code once', async ({
	page,
	request
}) => {
	// Enrol through the API (the Settings screen has no enrolment UI yet).
	const api = new Api(request);
	const { email } = await api.account('mfa');
	const { secret } = await api.send<{ secret: string }>('POST', '/auth/mfa/enroll');
	const { recovery_codes } = await api.send<{ recovery_codes: string[] }>(
		'POST',
		'/auth/mfa/activate',
		{ code: totp(secret) }
	);
	expect(recovery_codes).toHaveLength(10);

	await signInToCodeStep(page, email);
	// The link alone made no session: only the short-lived fp_mfa challenge.
	expect((await page.request.get(`${CONTROL}/auth/me`)).status()).toBe(401);
	const code = page.getByLabel('Code');
	await code.fill('000000' === totp(secret) ? '111111' : '000000');
	await page.getByRole('button', { name: 'Sign in' }).click();
	await expect(page.getByRole('alert')).toHaveText(
		'That code did not work. Check your authenticator app and try again.'
	);

	// The activation code's time step is spent; use the next one.
	await code.fill(totp(secret, Date.now(), 1));
	await page.getByRole('button', { name: 'Sign in' }).click();
	await expect(page).toHaveURL(`${DASHBOARD}/settings`);
	await signOut(page, email);

	await signInToCodeStep(page, email);
	await page.getByLabel('Code').fill(recovery_codes[0]);
	await page.getByRole('button', { name: 'Sign in' }).click();
	await expect(page).toHaveURL(`${DASHBOARD}/settings`);
	await signOut(page, email);

	await signInToCodeStep(page, email);
	await page.getByLabel('Code').fill(recovery_codes[0]);
	await page.getByRole('button', { name: 'Sign in' }).click();
	await expect(page.getByRole('alert')).toHaveText(/That code did not work/);
	await expect(page).toHaveURL(`${DASHBOARD}/login/verify`);
});
