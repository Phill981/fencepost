import { expect, test, type Page } from '@playwright/test';
import { Api } from '../support/api';
import { DASHBOARD, LAB_DASHBOARD } from '../support/env';

/**
 * The first-login tour ($lib/tour): shown once per user after onboarding or,
 * for an existing account, on the next sign-in; finished or dismissed is
 * remembered on the account (`users.tour_completed_at`), replay is in the
 * user menu and never recorded; open lab mode never shows it.
 */

const dialog = (page: Page) => page.getByRole('dialog', { name: 'Dashboard tour' });

test('a new user is walked through every screen; done is remembered server-side', async ({
	page
}) => {
	test.setTimeout(120_000);
	const api = new Api(page.request);
	await api.account('tour-full', { tour: true });
	await page.goto('/overview');
	const card = dialog(page);
	await expect(card).toBeVisible();
	await expect(card).toContainText('Step 1 of 10');
	await expect(card).toHaveAttribute('data-step', 'site');
	await expect(card.getByRole('button', { name: 'Back' })).toBeDisabled();
	await expect(page.getByTestId('tour-scrim')).toBeVisible();

	// Each step names its page; the tour navigates there and waits for the target.
	const expected: [string, RegExp][] = [
		['tiles', /\/overview$/],
		['chart', /\/overview$/],
		['traffic', /\/traffic$/],
		['policies', /\/policies$/],
		['bots', /\/bots$/],
		['alerts', /\/alerts$/],
		['billing', /\/billing$/],
		['settings', /\/settings$/]
	];
	for (const [id, url] of expected) {
		await card.getByRole('button', { name: 'Next' }).click();
		await expect(card).toHaveAttribute('data-step', id);
		await expect(page).toHaveURL(url);
		await expect(card.getByRole('button', { name: 'Next' })).toBeFocused();
	}
	await expect(card).toContainText('Step 9 of 10');

	// Back works, Enter advances, the step survives a reload mid-tour.
	await card.getByRole('button', { name: 'Back' }).click();
	await expect(card).toHaveAttribute('data-step', 'billing');
	await expect(page).toHaveURL(/\/billing$/);
	await page.reload();
	await expect(dialog(page)).toHaveAttribute('data-step', 'billing');
	await page.keyboard.press('Enter');
	await expect(dialog(page)).toHaveAttribute('data-step', 'settings');

	// The closing card links to Install and the docs; Done is recorded.
	const done = page.waitForResponse((r) => r.url().endsWith('/auth/tour'));
	await dialog(page).getByRole('button', { name: 'Next' }).click();
	const last = dialog(page);
	await expect(last).toContainText('Step 10 of 10');
	await expect(last.getByRole('link', { name: 'Open Install' })).toHaveAttribute(
		'href',
		'/install'
	);
	await expect(last.getByRole('link', { name: /Read the docs/ })).toHaveAttribute(
		'href',
		'/docs/getting-started'
	);
	await last.getByRole('button', { name: 'Done' }).click();
	await expect(last).toBeHidden();
	expect((await done).ok()).toBe(true);

	// Not again: another browser profile (no cache) sees /auth/me's timestamp.
	const me = await api.me();
	expect((me as { tour_completed_at?: string | null }).tour_completed_at).toBeTruthy();
	await page.evaluate(() => {
		localStorage.clear();
		sessionStorage.clear();
	});
	await page.goto('/overview');
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
	await expect(dialog(page)).toHaveCount(0);
});

test('Escape dismisses it, which also counts as seen; a replay is not recorded', async ({
	page
}) => {
	const api = new Api(page.request);
	await api.account('tour-skip', { tour: true });
	await page.goto('/traffic');
	const card = dialog(page);
	await expect(card).toBeVisible();
	// Step 1 lives on Overview: the tour navigated there.
	await expect(page).toHaveURL(/\/overview$/);
	const dismissed = page.waitForResponse((r) => r.url().endsWith('/auth/tour'));
	await page.keyboard.press('Escape');
	await expect(card).toBeHidden();
	expect((await dismissed).ok()).toBe(true);
	await page.evaluate(() => localStorage.clear());
	await page.reload();
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
	await expect(card).toHaveCount(0);

	// Replay from the rail's help row, skip it: no second /auth/tour call.
	let calls = 0;
	page.on('request', (r) => {
		if (r.url().endsWith('/auth/tour')) calls++;
	});
	await page
		.getByRole('group', { name: 'Help' })
		.getByRole('button', { name: 'Replay tour' })
		.click();
	await expect(card).toBeVisible();
	await expect(card).toContainText('Step 1 of 10');
	await card.getByRole('button', { name: 'Skip tour' }).click();
	await expect(card).toBeHidden();
	expect(calls).toBe(0);
});

test('a Checkout return shows its banner first; the tour starts on the next page', async ({
	page
}) => {
	await new Api(page.request).account('tour-return', { tour: true });
	await page.goto('/billing?status=cancelled&plan=growth');
	await expect(page.getByRole('status').filter({ hasText: 'Checkout cancelled' })).toBeVisible();
	await expect(dialog(page)).toHaveCount(0);
	await page.getByRole('link', { name: 'Overview', exact: true }).click();
	await expect(page).toHaveURL(`${DASHBOARD}/overview`);
	await expect(dialog(page)).toBeVisible();
});

test('open lab mode never starts it on its own', async ({ browser }) => {
	const context = await browser.newContext({ baseURL: LAB_DASHBOARD });
	const page = await context.newPage();
	await page.goto('/overview');
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
	await page.waitForTimeout(500);
	await expect(dialog(page)).toHaveCount(0);
	await page
		.getByRole('group', { name: 'Help' })
		.getByRole('button', { name: 'Replay tour' })
		.click();
	await expect(dialog(page)).toBeVisible();
	await context.close();
});
