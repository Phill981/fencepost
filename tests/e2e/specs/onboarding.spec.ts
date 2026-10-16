import { expect, test } from '@playwright/test';
import { sdkCheckIn, uniqueEmail, uniqueName } from '../support/api';

test('sign-up through the dev link lands in onboarding and finishes on the first event', async ({
	page
}) => {
	const email = uniqueEmail('signup');
	const org = uniqueName('Signup GmbH');
	const domain = `shop-${Date.now()}.example.com`;

	await page.goto('/signup');
	await page.getByLabel('Work email').fill(email);
	await page.getByLabel('Your name').fill('Erika Muster');
	await page.getByLabel('Organisation').fill(org);
	await page.getByRole('checkbox', { name: /terms of service/ }).check();
	await page.getByRole('button', { name: 'Email me a confirmation link' }).click();

	await expect(page.getByRole('heading', { name: 'Check your inbox' })).toBeVisible();
	await expect(page.getByText(email)).toBeVisible();
	await page.getByRole('link', { name: 'Open sign-in link' }).click();

	// Sign-up created the org, so the wizard starts at the site step.
	await expect(page).toHaveURL(/\/onboarding$/);
	await expect(page.getByRole('heading', { name: 'Add your first site' })).toBeVisible();
	await expect(page.getByRole('listitem').filter({ hasText: 'Organisation' })).toContainText(org);

	await page.getByLabel('Domain').fill(`https://${domain}/`);
	await expect(page.getByRole('radio', { name: /EU/ })).toBeChecked();
	await page.getByRole('button', { name: 'Create site' }).click();

	await expect(page.getByRole('heading', { name: 'Create an API key' })).toBeVisible();
	await page.getByRole('button', { name: 'Create key' }).click();
	const secret = (await page.getByTestId('key-secret').textContent())?.trim() ?? '';
	expect(secret).toMatch(/^fp_live_/);
	await expect(page.getByText('this is the only time the full key is shown')).toBeVisible();
	await page.getByRole('button', { name: 'I stored it, continue' }).click();

	await expect(page.getByRole('heading', { name: 'Install the SDK' })).toBeVisible();
	await expect(page.getByRole('tab', { name: 'Next.js' })).toHaveAttribute('aria-selected', 'true');

	// The key is shown once: a reload resumes the wizard without the secret.
	await page.reload();
	await expect(page.getByRole('heading', { name: 'Install the SDK' })).toBeVisible();
	await page.getByRole('button', { name: 'Back' }).click();
	await expect(page.getByTestId('key-secret')).toHaveCount(0);
	await expect(page.getByText('This site already has a key')).toBeVisible();
	await page.getByRole('button', { name: 'Continue', exact: true }).click();

	await page.getByRole('button', { name: 'I deployed it' }).click();
	await expect(page.getByRole('heading', { name: 'Waiting for the first event' })).toBeVisible();
	const waiting = page.getByRole('status');
	await expect(waiting).toContainText(domain);
	await expect(page.getByRole('button', { name: 'Skip for now' })).toBeVisible();

	await sdkCheckIn(page.request, secret, domain);
	await expect(waiting).toContainText('Your SDK reported in', { timeout: 15_000 });
	await page.getByRole('button', { name: 'Continue', exact: true }).click();

	// No plan was picked on the pricing page: the last step shows the Growth
	// trial the org already runs, with nothing to pay now.
	await expect(page.getByRole('heading', { name: 'Choose your plan' })).toBeVisible();
	await expect(page.getByRole('combobox', { name: 'Plan' })).toHaveValue('growth');
	await expect(page.getByTestId('plan-trial')).toContainText('14-day Growth trial');
	await expect(page.getByRole('button', { name: 'Continue to checkout' })).toHaveCount(0);
	await page.getByRole('button', { name: 'Open dashboard' }).click();
	await expect(page).toHaveURL(/\/overview$/);
});
