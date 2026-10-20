/**
 * The admin panel on its own host (admin.site.test), against a control plane
 * of its own (the `admin` project, playwright.config.ts): TOTP enrolment via
 * the API, admin sign-in on the admin host, a live KPI, a material privacy
 * change published with a broadcast, and a normal user asked to re-accept.
 */
import { expect, test, type Page } from '@playwright/test';
import { Api } from '../support/api';
import {
	ADMIN_APP,
	ADMIN_CONTROL_LOCAL,
	ADMIN_EMAIL,
	ADMIN_HOST,
	ADMIN_SITE
} from '../support/env';
import { emailsContaining } from '../support/outbox';
import { totp } from '../support/totp';

async function signInOnApp(page: Page, email: string) {
	await page.goto(`${ADMIN_APP}/login`);
	await page.getByLabel('Work email').fill(email);
	await page.getByRole('button', { name: 'Email me a sign-in link' }).click();
	await page.getByRole('link', { name: 'Open sign-in link' }).click();
	await expect(page).toHaveURL(`${ADMIN_APP}/overview`);
}

test('admin host: TOTP sign-in, a KPI, a material privacy change, re-acceptance', async ({
	page,
	browser,
	request
}) => {
	test.setTimeout(120_000);
	const api = new Api(request, ADMIN_CONTROL_LOCAL);
	await api.signUp('admin', { email: ADMIN_EMAIL });
	const { secret } = await api.send<{ secret: string }>('POST', '/auth/mfa/enroll');
	await api.send('POST', '/auth/mfa/activate', { code: totp(secret) });

	// A normal user who signed up before the change.
	const readerApi = new Api(await (await browser.newContext()).request, ADMIN_CONTROL_LOCAL);
	const reader = await readerApi.account('reader');

	// The admin host serves only /admin; the rest goes to its own host.
	await page.goto(`${ADMIN_HOST}/pricing`);
	await expect(page).toHaveURL(`${ADMIN_SITE}/pricing`);
	await page.goto(`${ADMIN_HOST}/`);
	await expect(page).toHaveURL(`${ADMIN_HOST}/admin/login?next=%2Fadmin`);

	// Sign in on the admin host: link, then the authenticator code.
	await page.getByLabel('Work email').fill(ADMIN_EMAIL);
	await page.getByRole('button', { name: 'Email me a sign-in link' }).click();
	await expect(page.getByRole('heading', { name: 'Check your inbox' })).toBeVisible();
	const link = page.getByRole('link', { name: 'Open sign-in link' });
	await expect(link).toHaveAttribute('href', new RegExp(`^${ADMIN_HOST}/admin/login/verify`));
	await link.click();
	await expect(page.getByRole('heading', { name: 'Two-factor authentication' })).toBeVisible();
	await page.getByLabel('Code').fill(totp(secret, Date.now(), 1));
	await page.getByRole('button', { name: 'Sign in' }).click();

	// A live KPI: at least the two accounts above.
	await expect(page).toHaveURL(`${ADMIN_HOST}/admin`);
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
	const users = page.locator('.tile', { hasText: /^Users/ }).locator('.value');
	await expect(users).toHaveText(/^\d+$/);
	expect(Number(await users.textContent())).toBeGreaterThanOrEqual(2);
	await page.getByRole('link', { name: 'Users', exact: true }).click();
	await expect(page.getByRole('link', { name: reader.email })).toBeVisible();

	// Publish a material privacy change, informing everybody.
	const marker = `E2E change ${Date.now()}`;
	await page.goto(`${ADMIN_HOST}/admin/legal/privacy`);
	const lead = page.getByLabel('Introduction');
	await expect(lead).not.toHaveValue('');
	await lead.fill(`${await lead.inputValue()} ${marker}.`);
	await page.getByRole('button', { name: /^Changes/ }).click();
	await expect(
		page.getByRole('region', { name: 'Changes against the published version' })
	).toContainText(marker);
	await page.getByLabel('Summary of changes (German)').fill(`Neu: ${marker}`);
	await page.getByLabel('Summary of changes (English)').fill(`New: ${marker}`);
	await page.getByLabel('Material change: users must accept it again').check();
	await expect(page.getByLabel('All users with a verified email address')).toBeChecked();
	await page.getByRole('button', { name: 'Publish', exact: true }).click();
	await expect(page.getByText(/Published as version [\d.-]+; \d+ emails queued\./)).toBeVisible();

	// The broadcast rows and the delivered mails.
	await page.getByRole('link', { name: 'Follow the delivery' }).click();
	await expect(page.getByRole('table', { name: 'Recipients' })).toContainText(reader.email);
	await expect
		.poll(
			async () => {
				await page.reload();
				return page.getByTestId('broadcast-status').textContent();
			},
			{ timeout: 30_000 }
		)
		.toBe('done');
	await expect
		.poll(() => emailsContaining([marker, '/legal/privacy?lang='], 'admin').length)
		.toBeGreaterThanOrEqual(2);

	// The website shows the published version.
	await page.goto(`${ADMIN_SITE}/legal/privacy?lang=de`); // the DE text was edited
	await expect(page.getByRole('main')).toContainText(marker);

	// The reader is asked to accept before using the app, once.
	const readerPage = await (await browser.newContext()).newPage();
	await signInOnApp(readerPage, reader.email);
	const dialog = readerPage.getByRole('dialog', { name: 'Our terms have changed' });
	await expect(dialog).toBeVisible();
	await expect(dialog).toContainText(`New: ${marker}`);
	await dialog.getByRole('button', { name: 'Accept and continue' }).click();
	await expect(dialog).toBeHidden();
	await readerPage.reload();
	await expect(readerPage.getByRole('heading', { level: 1 })).toBeVisible();
	await expect(dialog).toBeHidden();
});
