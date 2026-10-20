import { expect, test } from '@playwright/test';
import { Api, sdkCheckIn, uniqueEmail, uniqueName } from '../support/api';

test('the wizard starts at the site, prefilled from the company step, and finishes on the first event', async ({
	page
}) => {
	const api = new Api(page.request);
	const email = uniqueEmail('wizard');
	const domain = `shop-${Date.now()}.example.com`;
	await api.verify(await api.signupLink(email));
	await api.company(uniqueName('Wizard GmbH'), { website: `https://${domain}/` });
	await api.send('POST', '/auth/tour', { state: 'dismissed' });

	await page.goto('/overview');
	// Signed in with an org but no site yet: the shell sends the user to setup.
	await expect(page).toHaveURL(/\/onboarding$/);
	await expect(page.getByRole('heading', { name: 'Add your first site' })).toBeVisible();
	const progress = page.getByRole('navigation', { name: 'Sign-up progress' });
	await expect(progress.getByRole('listitem').filter({ hasText: 'Setup' })).toHaveAttribute(
		'aria-current',
		'step'
	);
	await expect(page.getByLabel('Domain')).toHaveValue(domain);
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
