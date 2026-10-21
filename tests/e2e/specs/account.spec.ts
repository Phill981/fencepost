import { expect, test, type Page } from '@playwright/test';
import { Api, uniqueEmail } from '../support/api';
import { CONTROL, DASHBOARD } from '../support/env';
import { emailsContaining, linkFromEmail } from '../support/outbox';

/** The app shell remounts the page once the site switcher picked its site; wait for that. */
async function open(page: Page, path: string) {
	await page.goto(path);
	await page.waitForLoadState('networkidle');
}

/**
 * Settings → your account: profile, email change (link from the console
 * outbox), sessions, notification preferences, language, delete account.
 */

test('profile: inline validation, unsaved state, saved and kept after a reload', async ({
	page
}) => {
	await new Api(page.request).account('profile');
	await open(page, '/settings');
	const profile = page.getByRole('region', { name: 'Profile' });
	await expect(profile.getByText('EU', { exact: true })).toBeVisible(); // initials avatar
	const save = profile.getByRole('button', { name: 'Save profile' });
	await expect(save).toBeDisabled();

	await expect(profile.getByLabel('First name')).toHaveValue('E2E');
	await profile.getByLabel('First name').fill('');
	await profile.getByLabel('Last name').focus();
	await expect(profile.getByText(/Enter your first name/i)).toBeVisible();
	await profile.getByLabel('First name').fill('Erika');
	await profile.getByLabel('Last name').fill('Mustermann');
	await profile.getByLabel(/How did you hear about us/).fill('A podcast');
	await expect(profile.getByText('Unsaved changes')).toBeVisible();
	await save.click();
	await expect(page.getByRole('status').filter({ hasText: 'Profile saved.' })).toBeVisible();
	await expect(profile.getByText('EM', { exact: true })).toBeVisible();
	await expect(save).toBeDisabled();

	await page.reload();
	await expect(profile.getByLabel('First name')).toHaveValue('Erika');
	await expect(profile.getByLabel(/How did you hear about us/)).toHaveValue('A podcast');
	// The first save also stored the browser's time zone.
	const me = await new Api(page.request).send<{ timezone: string | null }>('GET', '/auth/me');
	expect(me.timezone).toBeTruthy();
});

test('email change: link to the new address, switch, notice to the old one', async ({
	page,
	browser
}) => {
	const api = new Api(page.request);
	const { email } = await api.account('mailchange');
	const next = uniqueEmail('moved');
	await open(page, '/settings#email');
	const section = page.getByRole('region', { name: 'Email address' });
	await section.getByLabel('New email address').fill(email.toUpperCase());
	await section.getByRole('button', { name: 'Send confirmation link' }).click();
	await expect(section.getByText('That is already your email address.')).toBeVisible();

	await section.getByLabel('New email address').fill(next);
	await section.getByRole('button', { name: 'Send confirmation link' }).click();
	await expect(section.getByText(`Waiting for confirmation of ${next}.`)).toBeVisible();

	const link = await linkFromEmail([next], new RegExp(`${DASHBOARD}/email-change\\?token=[\\w-]+`));
	// Opened from the new mailbox in another browser, signed out.
	const other = await browser.newContext();
	const inbox = await other.newPage();
	await inbox.goto(link);
	await expect(
		inbox.getByRole('heading', { name: `Your email address is now ${next}` })
	).toBeVisible();
	await expect(inbox.getByRole('link', { name: 'Sign in' })).toBeVisible();
	await inbox.goto(link);
	await expect(
		inbox.getByRole('heading', { name: 'This confirmation link has already been used' })
	).toBeVisible();
	await other.close();

	expect(emailsContaining([email, next, 'was changed']).length).toBe(1);
	// The change ends every session of the old address, this one included.
	await page.reload();
	await expect(page).toHaveURL(/\/login/);
	await api.verify(await api.loginLink(next));
	await open(page, '/settings#email');
	await expect(section.getByText(next, { exact: true })).toBeVisible();
	await expect(section.getByText(/Waiting for confirmation/)).toHaveCount(0);
});

test('sessions: another browser shows up and is signed out from here', async ({
	page,
	browser
}) => {
	const api = new Api(page.request);
	const { email } = await api.account('sessions');
	const other = await browser.newContext();
	const second = new Api(other.request);
	await second.verify(await second.loginLink(email));
	expect((await other.request.get(`${CONTROL}/auth/me`)).ok()).toBe(true);

	await open(page, '/settings#sessions');
	const section = page.getByRole('region', { name: 'Active sessions' });
	await expect(section.getByRole('row')).toHaveCount(3); // header + 2
	await expect(section.getByRole('row', { name: /This session/ })).toContainText('127.0.0.0/24');
	await section.getByRole('button', { name: /^Sign out .*, last active/ }).click();
	await expect(page.getByRole('status').filter({ hasText: 'Session signed out.' })).toBeVisible();
	await expect(section.getByRole('row')).toHaveCount(2);
	expect((await other.request.get(`${CONTROL}/auth/me`)).status()).toBe(401);

	// Again, with "Sign out all other sessions".
	await second.verify(await second.loginLink(email));
	await page.reload();
	await expect(section.getByRole('row')).toHaveCount(3);
	await section.getByRole('button', { name: 'Sign out all other sessions' }).click();
	await section.getByRole('button', { name: 'Sign out all other sessions' }).last().click();
	await expect(
		page.getByRole('status').filter({ hasText: '1 other session signed out.' })
	).toBeVisible();
	expect((await other.request.get(`${CONTROL}/auth/me`)).status()).toBe(401);
	expect((await page.request.get(`${CONTROL}/auth/me`)).ok()).toBe(true);
	await other.close();
});

test('notification preferences: per kind, the master switch, unsubscribe offers them', async ({
	page
}) => {
	const api = new Api(page.request);
	await api.account('prefs');
	await open(page, '/settings#notifications');
	const section = page.getByRole('region', { name: 'Notifications' });
	const spike = section.getByRole('checkbox', { name: 'Traffic spike' });
	await expect(spike).toBeChecked();
	const saved = page.waitForResponse(
		(r) => r.url().endsWith('/auth/notifications') && r.request().method() === 'PUT'
	);
	await spike.uncheck();
	expect((await saved).ok()).toBe(true);
	await page.reload();
	await expect(spike).not.toBeChecked();
	let prefs = await api.send<{ all_enabled: boolean; kinds: Record<string, boolean> }>(
		'GET',
		'/auth/notifications'
	);
	expect(prefs.kinds).toMatchObject({ spike: false, weekly_digest: true });

	const allOff = page.waitForResponse(
		(r) => r.url().endsWith('/auth/notifications') && r.request().method() === 'PUT'
	);
	await section.getByRole('checkbox', { name: 'Notification emails' }).uncheck();
	expect((await allOff).ok()).toBe(true);
	await expect(
		section.getByRole('checkbox', { name: 'Weekly digest “Your week in bots”' })
	).toBeDisabled();
	prefs = await api.send('GET', '/auth/notifications');
	expect(prefs.all_enabled).toBe(false);
	await section.getByRole('checkbox', { name: 'Notification emails' }).check();
	await expect(
		section.getByRole('checkbox', { name: 'Weekly digest “Your week in bots”' })
	).toBeEnabled();

	// The unsubscribe page links back here for a signed-in user.
	await page.goto('/unsubscribe?token=not-a-real-token');
	await page.getByRole('link', { name: 'Manage notification settings' }).click();
	await expect(page).toHaveURL(`${DASHBOARD}/settings#notifications`);
	await expect(spike).not.toBeChecked();
});

test('language and region: German at once, time zone stored', async ({ page }) => {
	const api = new Api(page.request);
	await api.account('lang');
	await open(page, '/settings#language');
	const section = page.getByRole('region', { name: 'Language and region' });
	await section.getByLabel('Time zone').selectOption('Asia/Tokyo');
	await expect(page.getByRole('status').filter({ hasText: 'Time zone saved.' })).toBeVisible();
	expect((await api.send<{ timezone: string }>('GET', '/auth/me')).timezone).toBe('Asia/Tokyo');

	await section.getByLabel('Language (emails and app)').selectOption('de');
	await expect(page.locator('html')).toHaveAttribute('lang', 'de');
	await expect(page.getByRole('heading', { name: 'Einstellungen', level: 1 })).toBeVisible();
	await expect(page.getByRole('region', { name: 'Sprache und Region' })).toBeVisible();
	await page.reload();
	await expect(page.getByRole('heading', { name: 'Einstellungen', level: 1 })).toBeVisible();
});

test('delete account: an org with members needs a new owner; then it is gone', async ({ page }) => {
	const api = new Api(page.request);
	const { email, org, orgId } = await api.account('leaver');
	const mate = uniqueEmail('mate');
	await api.addMember(orgId, mate);

	await open(page, '/settings#your-data');
	const section = page.getByRole('region', { name: 'Your data' });
	const download = page.waitForEvent('download');
	await section.getByRole('button', { name: 'Download my data (JSON)' }).click();
	expect((await download).suggestedFilename()).toMatch(
		/^fencepost-account-\d{4}-\d{2}-\d{2}\.json$/
	);

	await section.getByRole('button', { name: 'Delete my account…' }).click();
	await expect(section.getByRole('alert')).toContainText('You are the only owner');
	await expect(
		section.getByRole('button', { name: 'Delete my account permanently' })
	).toBeDisabled();
	await section.getByLabel(`New owner of ${org}`).selectOption({ label: mate });
	await section.getByRole('button', { name: 'Make owner' }).click();
	await expect(
		page.getByRole('status').filter({ hasText: `${mate} is now an owner` })
	).toBeVisible();
	await expect(section.getByText('You leave these organizations')).toBeVisible();

	const del = section.getByRole('button', { name: 'Delete my account permanently' });
	await section.getByLabel('Type your email address to confirm').fill('wrong@example.com');
	await expect(del).toBeDisabled();
	await section.getByLabel('Type your email address to confirm').fill(email);
	await del.click();
	await expect(page).toHaveURL(`${DASHBOARD}/login?deleted=1`);
	await expect(page.getByText('Your account was deleted.')).toBeVisible();
	expect((await page.request.get(`${CONTROL}/auth/me`)).status()).toBe(401);
});

test('delete account: an org only I belong to goes with it after the tick', async ({ page }) => {
	const api = new Api(page.request);
	const { email, org, orgId } = await api.account('solo');
	await open(page, '/settings#your-data');
	const section = page.getByRole('region', { name: 'Your data' });
	await section.getByRole('button', { name: 'Delete my account…' }).click();
	await expect(section.getByText(`${org} · 1 member · 1 site`)).toBeVisible();
	await section.getByLabel('Type your email address to confirm').fill(email);
	const del = section.getByRole('button', { name: 'Delete my account permanently' });
	await expect(del).toBeDisabled();
	await section.getByLabel('Delete these organizations too').check();
	await del.click();
	await expect(page).toHaveURL(`${DASHBOARD}/login?deleted=1`);

	// The org is gone too: a fresh account cannot see it, and its link stopped working.
	const fresh = new Api(page.request);
	await fresh.verify(await fresh.loginLink(email));
	const me = await fresh.me();
	expect(me.needs_company).toBe(true);
	expect(me.orgs.map((o) => o.id)).not.toContain(orgId);
});
