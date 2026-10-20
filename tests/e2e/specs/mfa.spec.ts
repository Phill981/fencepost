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
	// Enrol through the API (the Settings UI has its own test below).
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

test('Settings: enrol with the QR/manual key, recovery codes shown once, turn it off', async ({
	page
}) => {
	const api = new Api(page.request);
	await api.account('mfa-ui');
	await page.goto('/settings');
	// The shell remounts the page once the site switcher picked its site; let it settle.
	await page.waitForLoadState('networkidle');
	const section = page.getByTestId('mfa-section');
	await expect(section.getByRole('heading', { name: 'Two-factor authentication' })).toBeVisible();
	await expect(section.getByText('Off', { exact: true })).toBeVisible();

	const enrolled = page.waitForResponse(
		(r) => r.url().endsWith('/auth/mfa/enroll') && r.request().method() === 'POST'
	);
	await section.getByRole('button', { name: 'Set up two-factor authentication' }).click();
	expect((await enrolled).ok()).toBe(true);
	await expect(
		section.getByRole('img', { name: 'QR code for your authenticator app' })
	).toBeVisible();
	const secret = (await section.getByTestId('mfa-secret').textContent())?.trim() ?? '';
	expect(secret).toMatch(/^[A-Z2-7]{16,}$/);

	const code = section.getByLabel('Six-digit code from the app');
	await expect(code).toBeFocused();
	await code.fill(totp(secret) === '000000' ? '111111' : '000000');
	await section.getByRole('button', { name: 'Verify and turn on' }).click();
	await expect(section.getByText(/That code did not work/)).toBeVisible();
	await code.fill(totp(secret));
	await section.getByRole('button', { name: 'Verify and turn on' }).click();

	const codes = section.getByTestId('mfa-recovery-codes').getByRole('listitem');
	await expect(codes).toHaveCount(10);
	const recovery = (await codes.first().textContent())?.trim() ?? '';
	await section.getByRole('button', { name: 'I have saved them' }).click();
	await expect(section.getByTestId('mfa-recovery-codes')).toHaveCount(0);
	await expect(section.getByText('On', { exact: true })).toBeVisible();
	await expect(section.getByText('10 recovery codes left')).toBeVisible();
	expect((await api.send<{ enabled: boolean }>('GET', '/auth/mfa')).enabled).toBe(true);

	// A recovery code turns it off (the TOTP code was just used).
	await section.getByRole('button', { name: 'Turn off' }).click();
	await section.getByLabel('Code or recovery code').fill(recovery);
	await section.getByRole('button', { name: 'Turn off two-factor authentication' }).click();
	await expect(section.getByText('Two-factor authentication is off.')).toBeVisible();
	expect((await api.send<{ enabled: boolean }>('GET', '/auth/mfa')).enabled).toBe(false);
});
