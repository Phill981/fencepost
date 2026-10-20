import { expect, test, type Page } from '@playwright/test';
import { Api } from '../support/api';
import { DASHBOARD } from '../support/env';

const CARDS = {
	ok: '4242 4242 4242 4242',
	declined: '4000 0000 0000 0002',
	threeDs: '4000 0025 0000 3155',
	failsLater: '4000 0000 0000 0341'
};

function plan(page: Page, name: string) {
	return page.getByRole('group', { name });
}

async function fillCard(page: Page, number: string) {
	await page.getByLabel('Card number').fill(number);
	await page.getByLabel('Expiration date').fill('12 / 34');
	await page.getByLabel('CVC').fill('123');
}

/** Billing screen → plan button → fake Checkout with `card`, up to pressing Subscribe. */
async function checkout(page: Page, planName: string, button: string, card: string) {
	await page.goto('/billing');
	await plan(page, planName).getByRole('button', { name: button }).click();
	await expect(page.getByRole('heading', { name: `Fencepost ${planName}` })).toBeVisible();
	await expect(page.getByText('test mode').first()).toBeVisible();
	await fillCard(page, card);
	await page.getByLabel('Cardholder name').fill('Erika Muster');
	await page.getByRole('button', { name: /^Subscribe/ }).click();
}

async function expectPaid(page: Page, planName: string) {
	await expect(page).toHaveURL(`${DASHBOARD}/billing`);
	await expect(page.getByRole('status').filter({ hasText: 'Payment received' })).toContainText(
		`${planName} is now active`
	);
	await expect(plan(page, planName)).toContainText('current');
	const invoices = page.getByRole('table');
	await expect(invoices.getByRole('row').filter({ hasText: 'paid' })).toHaveCount(1);
}

async function openPortal(page: Page) {
	await page.getByRole('button', { name: 'Manage billing' }).click();
	await expect(page.getByRole('heading', { name: 'Current plan' })).toBeVisible();
}

test.beforeEach(async ({ page }) => {
	await new Api(page.request).account('billing');
});

test('upgrade through Checkout with 4242: success banner, new plan, invoice', async ({ page }) => {
	await page.goto('/billing');
	await expect(page.getByRole('heading', { name: 'Billing', level: 1 })).toBeVisible();
	await expect(page.getByText('No invoices yet')).toBeVisible();
	await checkout(page, 'Agency', 'Upgrade', CARDS.ok);
	await expectPaid(page, 'Agency');
	// The return status is read once: a reload shows no banner.
	await page.reload();
	await expect(plan(page, 'Agency')).toContainText('current');
	await expect(page.getByText('Payment received')).toHaveCount(0);
});

test('a declined card (0002) shows the decline and charges nothing', async ({ page }) => {
	await checkout(page, 'Agency', 'Upgrade', CARDS.declined);
	await expect(page.getByRole('alert')).toContainText(/declined/i);
	await page.getByRole('link', { name: '← Back to Fencepost' }).click();
	await expect(page).toHaveURL(`${DASHBOARD}/billing`);
	await expect(page.getByRole('status').filter({ hasText: 'Checkout cancelled' })).toBeVisible();
	await expect(plan(page, 'Agency')).not.toContainText('current');
});

test('3-D Secure (3155) asks for confirmation, then pays', async ({ page }) => {
	await checkout(page, 'Starter', 'Choose', CARDS.threeDs);
	const dialog = page.getByRole('dialog', { name: 'Confirm this payment' });
	await expect(dialog).toBeVisible();
	await dialog.getByRole('button', { name: 'Complete authentication' }).click();
	await expectPaid(page, 'Starter');
});

test('portal: change plan, cancel at period end, resume', async ({ page }) => {
	await checkout(page, 'Agency', 'Upgrade', CARDS.ok);
	await expectPaid(page, 'Agency');
	await openPortal(page);

	await page.getByRole('button', { name: 'Change plan' }).click();
	await page.getByRole('button', { name: /^Starter/ }).click();
	await expect(page.getByText('Downgrade to Starter')).toBeVisible();
	await page.getByRole('button', { name: 'Confirm change' }).click();
	await expect(page.getByRole('status')).toHaveText('Plan changed to Starter.');

	await page.getByRole('button', { name: 'Cancel plan' }).click();
	await expect(page.getByRole('status')).toContainText('stays active until the end of the period');
	await page.getByRole('link', { name: '← Return to Fencepost' }).click();
	await expect(page).toHaveURL(new RegExp(`^${DASHBOARD}/billing`));
	await expect(plan(page, 'Starter')).toContainText('current');
	await expect(
		page.getByRole('status').filter({ hasText: 'Plan ends at period end' })
	).toBeVisible();

	await openPortal(page);
	await page.getByRole('button', { name: 'Resume plan' }).click();
	await expect(page.getByRole('status')).toHaveText('Your plan will renew as usual.');
	await page.getByRole('link', { name: '← Return to Fencepost' }).click();
	await expect(plan(page, 'Starter')).toContainText('current');
	await expect(page.getByText('Plan ends at period end')).toHaveCount(0);
});

test('failed renewal (0341): payment-failed banner until a 4242 card pays', async ({ page }) => {
	await checkout(page, 'Starter', 'Choose', CARDS.ok);
	await expectPaid(page, 'Starter');
	await openPortal(page);
	// 0341 attaches fine but every charge fails (Checkout would charge it at once).
	await page.getByRole('button', { name: 'Update card' }).click();
	await fillCard(page, CARDS.failsLater);
	await page.getByRole('button', { name: 'Save card' }).click();
	await expect(page.getByRole('status')).toContainText('Payment method updated');

	await page.getByRole('button', { name: 'Simulate renewal' }).click();
	await expect(page.getByRole('status')).toHaveText('Billing period advanced.');
	await expect(page.getByRole('row').filter({ hasText: 'open' })).toHaveCount(1);
	await page.getByRole('link', { name: '← Return to Fencepost' }).click();

	const failed = page.getByRole('status').filter({ hasText: 'Payment failed' });
	await expect(failed).toContainText('grace period');

	await openPortal(page);
	await page.getByRole('button', { name: 'Update card' }).click();
	await fillCard(page, CARDS.ok);
	await page.getByRole('button', { name: 'Save card' }).click();
	await expect(page.getByRole('status')).toContainText('Open invoices were retried');
	await expect(page.getByRole('row').filter({ hasText: 'open' })).toHaveCount(0);
	await page.getByRole('link', { name: '← Return to Fencepost' }).click();

	await expect(plan(page, 'Starter')).toContainText('current');
	await expect(page.getByText('Payment failed')).toHaveCount(0);
});
