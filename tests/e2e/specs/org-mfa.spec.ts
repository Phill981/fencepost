import { expect, test } from '@playwright/test';
import { Api, uniqueEmail } from '../support/api';
import { CONTROL } from '../support/env';
import { totp } from '../support/totp';

test('org requires two-factor: a member without it gets only the enrolment screen until done', async ({
	page,
	request
}) => {
	// The owner (own API context) has TOTP, adds a member and requires it at once.
	const owner = new Api(request);
	const { orgId, site } = await owner.account('orgmfa');
	const { secret } = await owner.send<{ secret: string }>('POST', '/auth/mfa/enroll');
	await owner.send('POST', '/auth/mfa/activate', { code: totp(secret) });
	const memberEmail = uniqueEmail('orgmfa-member');
	await owner.send('POST', `/api/v1/orgs/${orgId}/members`, {
		email: memberEmail,
		role: 'member'
	});
	await owner.send('PUT', `/api/v1/org/mfa-requirement?site=${site.id}`, {
		required: true,
		graceDays: 0
	});

	// The member signs in in the browser.
	const member = new Api(page.request);
	await member.verify(await member.loginLink(memberEmail));
	await member.send('POST', '/auth/tour', { state: 'dismissed' });
	expect((await page.request.get(`${CONTROL}/api/v1/sites`)).status()).toBe(403);

	await page.goto('/overview');
	const gate = page.getByTestId('mfa-required');
	await expect(
		gate.getByRole('heading', { level: 1, name: 'Set up two-factor authentication' })
	).toBeVisible();
	await expect(page.getByRole('navigation')).toHaveCount(0);

	const section = gate.getByTestId('mfa-section');
	await section.getByRole('button', { name: 'Set up two-factor authentication' }).click();
	const key = (await section.getByTestId('mfa-secret').textContent())?.trim() ?? '';
	await section.getByLabel('Six-digit code from the app').fill(totp(key));
	await section.getByRole('button', { name: 'Verify and turn on' }).click();
	await expect(section.getByTestId('mfa-recovery-codes').getByRole('listitem')).toHaveCount(10);
	await section.getByRole('button', { name: 'I have saved them' }).click();

	// Two-factor is on: the dashboard opens again and the API answers.
	await expect(page.getByTestId('mfa-required')).toHaveCount(0);
	await expect(page.getByRole('navigation').first()).toBeVisible();
	expect((await page.request.get(`${CONTROL}/api/v1/sites`)).status()).toBe(200);
});
