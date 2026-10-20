/**
 * The admin panel on its own host (admin.site.test), against a control plane
 * of its own (the `admin` project, playwright.config.ts): TOTP enrolment via
 * the API, admin sign-in on the admin host, a live KPI, a material privacy
 * change published with a broadcast, and a normal user asked to re-accept.
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { Api } from '../support/api';
import {
	ADMIN_APP,
	ADMIN_CONTROL,
	ADMIN_CONTROL_LOCAL,
	ADMIN_EMAIL,
	ADMIN_EMAIL_2,
	ADMIN_EMAIL_NO_TOTP,
	ADMIN_HOST,
	ADMIN_SITE
} from '../support/env';
import { emailsContaining } from '../support/outbox';
import { totp } from '../support/totp';

/** The admin sign-in on the admin host: link, then the authenticator code. */
async function adminSignIn(page: Page, email: string, secret: string | null) {
	await page.goto(`${ADMIN_HOST}/admin`);
	await expect(page).toHaveURL(/\/admin\/login/);
	await page.getByLabel('Work email').fill(email);
	await page.getByRole('button', { name: 'Email me a sign-in link' }).click();
	await page.getByRole('link', { name: 'Open sign-in link' }).click();
	if (secret) {
		await page.getByLabel('Code').fill(totp(secret, Date.now(), 1));
		await page.getByRole('button', { name: 'Sign in' }).click();
	}
}

async function expectAccessible(page: Page) {
	await page.waitForLoadState('networkidle');
	const result = await new AxeBuilder({ page })
		.withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
		.analyze();
	expect(
		result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`)
	).toEqual([]);
}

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

test('an admin without two-factor is sent to enrol it first', async ({ page, request }) => {
	await new Api(request, ADMIN_CONTROL_LOCAL).signUp('fresh', { email: ADMIN_EMAIL_NO_TOTP });
	await adminSignIn(page, ADMIN_EMAIL_NO_TOTP, null);
	await expect(
		page.getByRole('heading', { name: 'Enrol two-factor authentication first' })
	).toBeVisible();
	await expect(page.getByRole('link', { name: 'Open Settings' })).toHaveAttribute(
		'href',
		`${ADMIN_APP}/settings#two-factor`
	);
	// The API refuses too, not only the screen.
	const res = await page.evaluate(async (base) => {
		const r = await fetch(`${base}/admin/v1/kpis/overview`, { credentials: 'include' });
		return { status: r.status, body: await r.json() };
	}, ADMIN_CONTROL);
	expect(res.status).toBe(403);
	expect(res.body.detail.code).toBe('mfa_not_enrolled');
});

test('every admin screen renders live data', async ({ page, request }) => {
	const api = new Api(request, ADMIN_CONTROL_LOCAL);
	const me = await api.account('second-admin', { email: ADMIN_EMAIL_2 });
	const { secret } = await api.send<{ secret: string }>('POST', '/auth/mfa/enroll');
	await api.send('POST', '/auth/mfa/activate', { code: totp(secret) });
	await adminSignIn(page, ADMIN_EMAIL_2, secret);
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();

	const screens: [string, string][] = [
		['Activation funnel', 'Activation funnel'],
		['Revenue', 'Revenue'],
		['Usage', 'Usage'],
		['System', 'System'],
		['Users', 'Users'],
		['Organisations', 'Organisations'],
		['Admin audit log', 'Admin audit log'],
		['Legal documents', 'Legal documents'],
		['Company profile', 'Company profile'],
		['Broadcasts', 'Broadcasts']
	];
	const nav = page.getByRole('navigation', { name: 'Admin navigation' });
	for (const [link, heading] of screens) {
		await nav.getByRole('link', { name: link, exact: true }).click();
		await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
		await expect(page.getByRole('status').filter({ hasText: 'Loading live data' })).toHaveCount(0);
		await expect(page.locator('main [role="alert"]')).toHaveCount(0);
		await expectAccessible(page);
	}

	// Detail pages, a table export and an audited action.
	await page.goto(`${ADMIN_HOST}/admin/orgs/${me.orgId}`);
	await expect(page.getByRole('heading', { name: me.org, level: 1 })).toBeVisible();
	await page.getByLabel('Extend the trial by days').fill('3');
	await page.getByRole('button', { name: 'Extend trial' }).click();
	await expect(page.getByRole('status').filter({ hasText: 'Done.' })).toBeVisible();
	await page.goto(`${ADMIN_HOST}/admin/users/${me.userId}`);
	await expect(page.getByRole('heading', { name: ADMIN_EMAIL_2, level: 1 })).toBeVisible();
	await page.goto(`${ADMIN_HOST}/admin/audit`);
	await expect(page.getByRole('table', { name: 'Admin audit log' })).toContainText(
		'org.extend_trial'
	);
	const download = page.waitForEvent('download');
	await page.getByRole('button', { name: 'Export CSV' }).click();
	expect((await download).suggestedFilename()).toBe('admin-audit.csv');
});
