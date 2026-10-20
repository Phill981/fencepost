/**
 * The language leak sweep (support/leaks.ts) over every admin screen, in
 * German and English. Runs in the `admin` project (its own host and control
 * plane, playwright.config.ts) with an admin of its own.
 */
import { expect, test, type Page } from '@playwright/test';
import { Api } from '../support/api';
import { ADMIN_CONTROL_LOCAL, ADMIN_EMAIL_I18N, ADMIN_HOST } from '../support/env';
import { findLeaks, type Lang } from '../support/leaks';
import { totp } from '../support/totp';

const SCREENS = [
	'/admin',
	'/admin/funnel',
	'/admin/revenue',
	'/admin/usage',
	'/admin/system',
	'/admin/users',
	'/admin/orgs',
	'/admin/audit',
	'/admin/legal',
	'/admin/legal/privacy',
	'/admin/company',
	'/admin/broadcasts'
];

async function signIn(page: Page, secret: string) {
	await page.goto(`${ADMIN_HOST}/admin`);
	await expect(page).toHaveURL(/\/admin\/login/);
	await page.getByLabel('Work email').fill(ADMIN_EMAIL_I18N);
	await page.getByRole('button', { name: 'Email me a sign-in link' }).click();
	await page.getByRole('link', { name: 'Open sign-in link' }).click();
	await page.getByLabel('Code').fill(totp(secret, Date.now(), 1));
	await page.getByRole('button', { name: 'Sign in' }).click();
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
}

test('every admin screen in both languages', async ({ page, request }) => {
	test.setTimeout(180_000);
	const api = new Api(request, ADMIN_CONTROL_LOCAL);
	const me = await api.account('i18n-admin', { email: ADMIN_EMAIL_I18N });
	const { secret } = await api.send<{ secret: string }>('POST', '/auth/mfa/enroll');
	await api.send('POST', '/auth/mfa/activate', { code: totp(secret) });
	await signIn(page, secret);
	for (const lang of ['en', 'de'] as Lang[]) {
		await page.evaluate((lo) => localStorage.setItem('fencepost-locale', lo), lang);
		for (const path of [...SCREENS, `/admin/orgs/${me.orgId}`, `/admin/users/${me.userId}`]) {
			await test.step(`${path} · ${lang}`, async () => {
				await page.goto(`${ADMIN_HOST}${path}`);
				await page.waitForLoadState('networkidle');
				await expect(page.locator('html')).toHaveAttribute('lang', lang);
				expect.soft(await findLeaks(page, lang), `${path} (${lang})`).toEqual([]);
			});
		}
	}
});
