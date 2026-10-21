import { expect, test, type Page } from '@playwright/test';
import { Api, uniqueEmail, uniqueName } from '../support/api';
import { DASHBOARD } from '../support/env';
import { fillAccountStep, fillCompanyStep } from '../support/signup';

const CARDS = { ok: '4242 4242 4242 4242', declined: '4000 0000 0000 0002' };

/** The pricing page's card for one plan. */
function tier(page: Page, name: string) {
	return page
		.getByRole('main')
		.getByRole('article')
		.filter({ has: page.getByRole('heading', { name, exact: true }) });
}

async function fillCard(page: Page, number: string) {
	await page.getByLabel('Card number').fill(number);
	await page.getByLabel('Expiration date').fill('12 / 34');
	await page.getByLabel('CVC').fill('123');
}

test('pricing → Starter → sign-up → wizard plan step → Checkout → Billing shows Starter', async ({
	page
}) => {
	test.setTimeout(90_000);
	const email = uniqueEmail('plan-starter');
	const org = uniqueName('Starter GmbH');

	// The button carries the plan into sign-up.
	await page.goto('/pricing');
	await tier(page, 'Starter').getByRole('link', { name: 'Get started' }).click();
	await expect(page).toHaveURL(/\/signup\?plan=starter$/);
	await expect(page.getByTestId('plan-note')).toContainText('Starter, €29/mo excl. VAT');

	await fillAccountStep(page, { email });

	// The intent lives in the link (server side), not in this tab's storage:
	// clear it before the link is opened, as another browser would have.
	await page.evaluate(() => localStorage.clear());
	await page.getByRole('link', { name: 'Open sign-in link' }).click();
	// Another browser did not ask for this link: it names the account first.
	await expect(page.getByRole('heading', { name: 'Create this account?' })).toBeVisible();
	await page.getByRole('button', { name: `Continue as ${email}` }).click();
	await expect(page).toHaveURL(/\/signup\/company\?plan=starter/);
	await fillCompanyStep(page, { company: org, website: `shop-${Date.now()}.example.com` });
	await expect(page).toHaveURL(/\/onboarding$/);
	await expect(page.getByRole('heading', { name: 'Add your first site' })).toBeVisible();

	await page.getByRole('button', { name: 'Create site' }).click();
	await page.getByRole('button', { name: 'Create key' }).click();
	await page.getByRole('button', { name: 'I stored it, continue' }).click();
	await page.getByRole('button', { name: 'I deployed it' }).click();
	await expect(page.getByRole('heading', { name: 'Waiting for the first event' })).toBeVisible();
	await page.getByRole('button', { name: 'Skip for now' }).click();

	// The plan step shows the pricing-page choice with price and VAT note.
	await expect(page.getByRole('heading', { name: 'Choose your plan' })).toBeVisible();
	await expect(
		page
			.getByRole('list', { name: 'Setup steps' })
			.getByRole('listitem')
			.filter({ hasText: 'Plan' })
	).toHaveAttribute('aria-current', 'step');
	const select = page.getByRole('combobox', { name: 'Plan' });
	await expect(select).toHaveValue('starter');
	const card = page.getByTestId('plan-card');
	await expect(card).toContainText('chosen on the pricing page');
	await expect(card).toContainText('€29/mo excl. VAT');
	await expect(page.getByRole('link', { name: /Compare plans/ })).toHaveAttribute(
		'href',
		'/pricing'
	);

	// Changing the plan is persisted on the org; the choice survives a reload.
	// The PATCH is awaited (armed before the change) so the reload sees it.
	const patched = () =>
		page.waitForResponse((r) => r.request().method() === 'PATCH' && r.url().includes('/orgs/'));
	let saved = patched();
	await select.selectOption('agency');
	expect((await saved).ok()).toBe(true);
	await expect(card).toContainText('from €399/mo excl. VAT');
	await page.reload();
	await expect(page.getByRole('heading', { name: 'Choose your plan' })).toBeVisible();
	await expect(select).toHaveValue('agency');
	saved = patched();
	await select.selectOption('starter');
	expect((await saved).ok()).toBe(true);

	// Checkout's "← Back" returns to the plan step, plan still selected.
	await page.getByRole('button', { name: 'Continue to checkout' }).click();
	await expect(page.getByRole('heading', { name: 'Fencepost Starter' })).toBeVisible();
	await page.getByRole('link', { name: '← Back to Fencepost' }).click();
	await expect(page).toHaveURL(`${DASHBOARD}/onboarding`);
	await expect(page.getByRole('heading', { name: 'Choose your plan' })).toBeVisible();
	await expect(page.getByRole('status')).toContainText('Checkout cancelled');
	await expect(select).toHaveValue('starter');

	// A declined card shows the error and the form stays for a retry.
	await page.getByRole('button', { name: 'Continue to checkout' }).click();
	await expect(page.getByRole('heading', { name: 'Fencepost Starter' })).toBeVisible();
	await expect(page.getByText('test mode').first()).toBeVisible();
	await fillCard(page, CARDS.declined);
	await page.getByLabel('Cardholder name').fill('Erika Muster');
	await page.getByRole('button', { name: /^Subscribe/ }).click();
	await expect(page.getByRole('alert')).toContainText(/declined/i);
	await fillCard(page, CARDS.ok);
	await page.getByRole('button', { name: /^Subscribe/ }).click();

	// Success lands on Billing: "you're on Starter", a link back, the invoice.
	await expect(page).toHaveURL(`${DASHBOARD}/billing`);
	const paid = page.getByRole('status').filter({ hasText: 'Payment received' });
	await expect(paid).toContainText('Starter is now active');
	await expect(paid.getByRole('link', { name: /Back to Overview/ })).toHaveAttribute(
		'href',
		'/overview'
	);
	await expect(page.getByRole('group', { name: 'Starter' })).toContainText('current');
	await expect(page.getByRole('table').getByRole('row').filter({ hasText: 'paid' })).toHaveCount(1);
	await paid.getByRole('link', { name: /Back to Overview/ }).click();
	await expect(page).toHaveURL(/\/overview$/);
});

test('a signed-in owner choosing Growth on the pricing page lands in its checkout', async ({
	page
}) => {
	await new Api(page.request).account('plan-growth');
	await page.goto('/pricing');
	// Once the session check answers, the labels are the signed-in ones.
	const button = tier(page, 'Growth').getByRole('link', { name: 'Choose Growth' });
	await expect(button).toHaveAttribute('href', '/billing?checkout=growth');
	await button.click();
	await expect(page.getByRole('heading', { name: 'Fencepost Growth' })).toBeVisible();
	await expect(page.getByText('test mode').first()).toBeVisible();

	// Cancelling returns to Billing with Growth still selected and a retry.
	await page.getByRole('link', { name: '← Back to Fencepost' }).click();
	await expect(page).toHaveURL(`${DASHBOARD}/billing`);
	const cancelled = page.getByRole('status').filter({ hasText: 'Checkout cancelled' });
	await expect(cancelled).toContainText('Growth is still selected');
	await cancelled.getByRole('button', { name: 'Try again' }).click();
	await expect(page.getByRole('heading', { name: 'Fencepost Growth' })).toBeVisible();
});

test('a member who picks a plan on the pricing page is told why no checkout opens', async ({
	page,
	browser
}) => {
	// Owner invites a member; the member signs in and follows a pricing button.
	const owner = new Api(page.request);
	const { orgId } = await owner.account('plan-owner');
	const memberEmail = uniqueEmail('plan-member');
	await owner.addMember(orgId, memberEmail);

	const context = await browser.newContext();
	const memberPage = await context.newPage();
	const member = new Api(memberPage.request);
	await member.verify(await member.loginLink(memberEmail));
	await memberPage.goto('/billing?checkout=agency');
	const note = memberPage.getByRole('status').filter({ hasText: 'Agency checkout' });
	await expect(note).toContainText(/owner/i);
	await expect(memberPage).toHaveURL(`${DASHBOARD}/billing`);
	await context.close();
});
