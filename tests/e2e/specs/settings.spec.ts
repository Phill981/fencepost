import { expect, test } from '@playwright/test';
import { Api, csrfToken, uniqueEmail } from '../support/api';
import { CONTROL, DASHBOARD } from '../support/env';
import { linkFromEmail } from '../support/outbox';

test('invite a member by email; they sign up from the link, accept, and get a new role', async ({
	page,
	browser
}) => {
	const owner = new Api(page.request);
	const { email, org } = await owner.account('owner');
	const invitee = uniqueEmail('invitee');

	await page.goto('/settings');
	const members = page.getByRole('region', { name: 'Members' });
	// Last-owner protection: the only owner can neither change role nor leave.
	await expect(members.getByLabel(`Role of ${email}`)).toBeDisabled();
	const leave = members.getByRole('row', { name: new RegExp(email) }).getByRole('button', {
		name: 'Leave'
	});
	await expect(leave).toBeDisabled();
	await expect(leave).toHaveAttribute('title', /only owner/);

	await members.getByLabel('Email to invite').fill(invitee);
	await members.getByLabel('Role for the invite').selectOption('admin');
	await members.getByRole('button', { name: 'Send invite' }).click();
	await expect(members.getByText(`Invite for ${invitee} created.`)).toBeVisible();
	await expect(members.getByRole('row', { name: new RegExp(invitee) })).toContainText('admin');

	// The console emailer saved the invite; its link is the only way in.
	const link = await linkFromEmail([invitee], new RegExp(`${DASHBOARD}/invite/[A-Za-z0-9_-]+`));

	const other = await browser.newContext();
	const guest = await other.newPage();
	await guest.goto(link);
	await expect(guest.getByRole('heading', { name: `Join ${org}` })).toBeVisible();
	await guest.getByRole('link', { name: 'Sign in to accept' }).click();
	await expect(guest.getByRole('heading', { name: 'Sign in' })).toBeVisible();
	await guest.getByRole('link', { name: 'Create an account' }).click();
	// Both forms label their field "Work email": wait for the sign-up form.
	await expect(guest.getByRole('heading', { name: 'Create your account' })).toBeVisible();
	await guest.getByLabel('Work email').fill(invitee);
	await guest.getByLabel('Your name').fill('Max Invitee');
	await guest.getByLabel('Organisation').fill('Invitee Own Org');
	await guest.getByRole('checkbox', { name: /terms of service/ }).check();
	await guest.getByRole('button', { name: 'Email me a confirmation link' }).click();
	await guest.getByRole('link', { name: 'Open sign-in link' }).click();
	await expect(guest).toHaveURL(link);
	await guest.getByRole('button', { name: 'Accept invite' }).click();
	await expect(guest.getByRole('heading', { name: `You joined ${org}` })).toBeVisible();
	await other.close();

	await page.reload();
	const row = members.getByRole('row', { name: new RegExp(invitee) });
	await expect(row.getByLabel(`Role of ${invitee}`)).toHaveValue('admin');
	await expect(members.getByText('No pending invites.')).toBeVisible();

	// The select saves on change; wait for the PATCH before reloading.
	const saved = page.waitForResponse(
		(r) => r.request().method() === 'PATCH' && r.url().includes('/api/v1/org/members/')
	);
	await row.getByLabel(`Role of ${invitee}`).selectOption('member');
	expect((await saved).ok()).toBe(true);
	await page.reload();
	await expect(members.getByLabel(`Role of ${invitee}`)).toHaveValue('member');

	// The server enforces the same rule the disabled control shows.
	const list = await owner.send<{ id: string; email: string }[]>('GET', '/api/v1/org/members');
	const self = list.find((m) => m.email === email)!;
	const demote = await page.request.patch(`${CONTROL}/api/v1/org/members/${self.id}`, {
		data: { role: 'admin' },
		headers: { 'x-csrf-token': await csrfToken(page.request) }
	});
	expect(demote.status()).toBe(409);
	expect((await demote.json()).detail).toContain('only owner');
});

test('a management token is shown once, works, and stops working when revoked', async ({
	page,
	playwright
}) => {
	await new Api(page.request).account('tokens');
	await page.goto('/settings');
	const tokens = page.getByRole('region', { name: 'Management API tokens' });
	await expect(tokens.getByText('No tokens yet.')).toBeVisible();

	await tokens.getByLabel('Token name').fill('terraform');
	await tokens.getByLabel('Token expiry').selectOption({ label: 'Expires in 30 days' });
	await tokens.getByRole('button', { name: 'Create token' }).click();
	const shown = tokens.getByRole('status');
	await expect(shown).toContainText('It is shown once and cannot be recovered.');
	const secret = (await shown.getByRole('code').textContent())?.trim() ?? '';
	expect(secret.length).toBeGreaterThan(20);
	await expect(tokens.getByRole('row', { name: /terraform/ })).toBeVisible();

	const bearer = await playwright.request.newContext({
		extraHTTPHeaders: { authorization: `Bearer ${secret}` }
	});
	expect((await bearer.get(`${CONTROL}/api/v1/org/members`)).status()).toBe(200);

	await shown.getByRole('button', { name: 'Done' }).click();
	await expect(tokens.getByText(secret)).toHaveCount(0);
	await page.reload();
	await expect(tokens.getByText(secret)).toHaveCount(0);

	await tokens
		.getByRole('row', { name: /terraform/ })
		.getByRole('button', { name: 'Revoke' })
		.click();
	await tokens.getByRole('button', { name: 'Revoke', exact: true }).last().click();
	await expect(tokens.getByText('No tokens yet.')).toBeVisible();
	expect((await bearer.get(`${CONTROL}/api/v1/org/members`)).status()).toBe(401);
	await bearer.dispose();
});

test('rename a site, then delete it after typing its name', async ({ page }) => {
	const { site } = await new Api(page.request).account('sites');
	await page.goto('/settings');
	const sites = page.getByRole('region', { name: 'Sites' });
	const row = sites.getByRole('row', { name: new RegExp(site.id) });

	await row.getByRole('button', { name: 'Rename' }).click();
	await row.getByLabel('Site name').fill('Renamed shop');
	await row.getByRole('button', { name: 'Save' }).click();
	await expect(row).toContainText('Renamed shop');
	await page.reload();
	await expect(row).toContainText('Renamed shop');
	await expect(page.getByLabel('Site', { exact: true })).toContainText('Renamed shop');

	await row.getByRole('button', { name: 'Delete…' }).click();
	const confirm = sites.getByLabel('Type the site name to confirm');
	const del = sites.getByRole('button', { name: 'Delete site' });
	await expect(del).toBeDisabled();
	await confirm.fill('Renamed sho');
	await expect(del).toBeDisabled();
	await confirm.fill('Renamed shop');
	await del.click();
	await expect(sites.getByText('No sites yet.')).toBeVisible();
});
