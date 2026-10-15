import { expect, test } from '@playwright/test';
import { Api } from '../support/api';
import { linkFromEmail } from '../support/outbox';

let siteName = '';

test.beforeEach(async ({ page }) => {
	siteName = (await new Api(page.request).account('alerts')).site.name;
	await page.goto('/alerts');
	await expect(page.getByRole('heading', { name: 'Alerts', level: 1 })).toBeVisible();
});

test('create a rule, pause and resume it, delete it', async ({ page }) => {
	const rules = page.getByRole('region', { name: 'Rules' });
	await page.getByRole('button', { name: 'Add rule' }).click();
	const drawer = page.getByRole('dialog', { name: 'Add alert rule' });
	await drawer.getByLabel('Kind').selectOption({ label: 'Traffic spike' });
	await drawer.getByRole('button', { name: 'Add rule' }).click();
	await expect(drawer).toBeHidden();

	const row = rules.getByRole('row', { name: /Traffic spike/ });
	await expect(row).toBeVisible();
	await row.getByRole('checkbox', { name: 'Pause Traffic spike' }).uncheck();
	await expect(row.getByRole('checkbox', { name: 'Enable Traffic spike' })).not.toBeChecked();
	await page.reload();
	await expect(row.getByRole('checkbox', { name: 'Enable Traffic spike' })).not.toBeChecked();
	await row.getByRole('checkbox', { name: 'Enable Traffic spike' }).check();
	await expect(row.getByRole('checkbox', { name: 'Pause Traffic spike' })).toBeChecked();

	await row.getByRole('button', { name: 'Delete' }).click();
	await rules.getByRole('button', { name: 'Delete rule' }).click();
	await expect(rules.getByRole('row', { name: /Traffic spike/ })).toHaveCount(0);
	await page.reload();
	await expect(rules.getByRole('row', { name: /Traffic spike/ })).toHaveCount(0);
});

test('a Slack webhook on another host is refused', async ({ page }) => {
	const dests = page.getByRole('region', { name: 'Destinations' });
	await dests.getByLabel('Destination kind').selectOption('slack');
	await dests.getByLabel('Destination target').fill('https://hooks.evil.example/services/T0/B0/x');
	await dests.getByRole('button', { name: 'Add destination' }).click();
	await expect(dests.getByRole('alert')).toContainText('Slack destinations must be');
	await expect(dests.getByText('No destinations yet')).toBeVisible();
});

test('an email test send goes to the console emailer, not out', async ({ page }) => {
	const dests = page.getByRole('region', { name: 'Destinations' });
	const target = `oncall-${Date.now()}@e2e.fencepost.dev`;
	await expect(dests.getByText('alert and test emails are written to the')).toBeVisible();
	await dests.getByLabel('Destination target').fill(target);
	await dests.getByLabel('Destination label').fill('On call');
	await dests.getByRole('button', { name: 'Add destination' }).click();

	const row = dests.getByRole('row', { name: new RegExp(target) });
	await expect(row).toBeVisible();
	await row.getByRole('button', { name: /test/i }).click();
	await expect(
		dests.getByText(/^Test sent: Written to the control plane's console log/)
	).toBeVisible();
	// The console emailer kept the message in the outbox instead of sending it.
	await linkFromEmail([`Test alert from Fencepost for ${siteName}`], /this destination is set up/);
});
