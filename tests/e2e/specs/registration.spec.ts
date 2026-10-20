import { expect, test } from '@playwright/test';
import { Api, uniqueEmail, uniqueName } from '../support/api';
import { CONTROL } from '../support/env';
import { chooseCountry, fillAccountStep, fillCompanyStep } from '../support/signup';

test('full registration: account → link → company → setup → plan', async ({ page }) => {
	test.setTimeout(90_000);
	const email = uniqueEmail('register');
	const company = uniqueName('Register GmbH');
	const domain = `reg-${Date.now()}.example.com`;

	await page.goto('/signup');
	const progress = page.getByRole('navigation', { name: 'Sign-up progress' });
	await expect(progress.getByRole('listitem').first()).toHaveAttribute('aria-current', 'step');

	// Inline validation before anything is sent.
	await page.getByRole('button', { name: 'Continue', exact: true }).click();
	await expect(page.getByText('Enter your email address.')).toBeVisible();
	await expect(
		page.getByText('Accept the terms and the privacy policy to continue.')
	).toBeVisible();
	await expect(page.getByLabel('Business email')).toBeFocused();
	await page.getByLabel('Business email').fill('someone@mailinator.com');
	await expect(page.getByText(/throwaway addresses are not accepted/)).toBeVisible();

	await fillAccountStep(page, { email, newsletter: true });
	await expect(page.getByText(email)).toBeVisible();
	// Nothing exists until the link is opened.
	expect((await page.request.get(`${CONTROL}/auth/me`)).status()).toBe(401);

	// Resend has a cooldown; the address can be changed.
	await expect(page.getByRole('button', { name: /Send again in \d+ s/ })).toBeDisabled();
	await page.getByRole('link', { name: 'Open sign-in link' }).click();

	// Step 2: the account exists now, its org does not.
	await expect(page).toHaveURL(/\/signup\/company/);
	await expect(progress.getByRole('listitem').nth(1)).toHaveAttribute('aria-current', 'step');
	await expect(page.getByText(`Signed in as ${email}`)).toBeVisible();

	// Server-side shape checks are mirrored inline: website, VAT format per country.
	await page.getByLabel('Website').fill('not a domain');
	await page.getByLabel('Website').blur();
	await expect(page.getByText('Enter a domain such as example.com.')).toBeVisible();
	await page.getByLabel('Website').fill(`https://www.${domain}/en`);
	await expect(page.getByText(`Will be added as www.${domain}`)).toBeVisible();

	await chooseCountry(page, 'germ', 'Germany');
	await expect(page.getByText('Data region: EU (Frankfurt)')).toBeVisible();
	const vat = page.getByLabel(/VAT ID/);
	await expect(vat).toHaveAttribute('placeholder', 'DE123456789');
	await vat.fill('DE12345');
	await vat.blur();
	await expect(page.getByText(/does not match the Germany VAT ID format/)).toBeVisible();
	await vat.fill('de 123 456 789');
	await expect(page.getByText('Format looks right: DE123456789')).toBeVisible();

	// Choosing the US moves the region and hides the VAT field.
	await chooseCountry(page, 'united st', 'United States');
	await expect(page.getByText('Data region: US')).toBeVisible();
	await expect(page.getByLabel(/VAT ID/)).toHaveCount(0);
	await chooseCountry(page, 'germ', 'Germany');
	await page.getByLabel(/VAT ID/).fill('DE123456789');

	await page.getByRole('button', { name: 'Continue to setup' }).click();
	await expect(page.getByText('Choose your role.')).toBeVisible();
	await page.getByLabel('Company name').fill(company);
	await page.getByRole('radiogroup', { name: 'Your role' }).getByText('CTO / tech lead').click();
	await page.getByRole('radiogroup', { name: 'Company size' }).getByText('11–50').click();
	await page
		.getByRole('group', { name: /What do you want to achieve/ })
		.getByText('Cut server costs')
		.click();
	await page.getByLabel(/How did you hear about us/).fill('A colleague');
	await page.getByRole('button', { name: 'Continue to setup' }).click();

	// Step 3: the setup wizard, the site prefilled from the website.
	await expect(page).toHaveURL(/\/onboarding$/);
	await expect(page.getByRole('heading', { name: 'Add your first site' })).toBeVisible();
	await expect(page.getByLabel('Domain')).toHaveValue(`www.${domain}`);
	await page.getByRole('button', { name: 'Create site' }).click();
	await page.getByRole('button', { name: 'Create key' }).click();
	await page.getByRole('button', { name: 'I stored it, continue' }).click();
	await page.getByRole('button', { name: 'I deployed it' }).click();
	await page.getByRole('button', { name: 'Skip for now' }).click();
	await expect(page.getByRole('heading', { name: 'Choose your plan' })).toBeVisible();
	await expect(page.getByTestId('plan-trial')).toContainText('14-day Growth trial');

	const me = await new Api(page.request).send<{
		first_name: string;
		marketing_opt_in: boolean;
		job_role: string;
		consent_missing: boolean;
		orgs: { country: string; vat_id: string; company_size: string; primary_goals: string[] }[];
	}>('GET', '/auth/me');
	expect(me).toMatchObject({
		first_name: 'Erika',
		marketing_opt_in: true,
		job_role: 'cto',
		consent_missing: false
	});
	expect(me.orgs[0]).toMatchObject({
		country: 'DE',
		vat_id: 'DE123456789',
		company_size: '11-50',
		primary_goals: ['cut_server_costs']
	});
});

test('check your inbox: wrong email? change it', async ({ page }) => {
	await page.goto('/signup');
	await fillAccountStep(page, { email: uniqueEmail('typo') });
	await page.getByRole('button', { name: 'Change it' }).click();
	await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible();
	await expect(page.getByLabel('First name')).toHaveValue('Erika');
	const fixed = uniqueEmail('fixed');
	await page.getByLabel('Business email').fill(fixed);
	await page.getByRole('button', { name: 'Continue', exact: true }).click();
	await expect(page.getByText(fixed)).toBeVisible();
});

test('the country select works from the keyboard and filters in German', async ({ page }) => {
	const api = new Api(page.request);
	await api.verify(await api.signupLink(uniqueEmail('kbd')));
	await page.goto('/signup/company');
	await page.evaluate(() => localStorage.setItem('fencepost-locale', 'de'));
	await page.reload();
	const box = page.getByRole('combobox', { name: 'Land' });
	await box.focus();
	await box.fill('oster');
	await expect(page.getByRole('option').first()).toContainText('Österreich');
	await page.keyboard.press('Enter');
	await expect(box).toHaveValue('Österreich');
	await expect(page.getByLabel(/UID-Nummer/)).toHaveAttribute('placeholder', 'ATU12345678');
	await box.focus();
	await page.keyboard.press('Escape');
	await expect(page.getByRole('listbox', { name: 'Land' })).toBeHidden();
});

test('an account without a company is kept on step 2', async ({ page }) => {
	const api = new Api(page.request);
	await api.verify(await api.signupLink(uniqueEmail('stuck')));
	for (const path of ['/overview', '/onboarding', '/settings']) {
		await page.goto(path);
		await expect(page).toHaveURL(/\/signup\/company$/);
	}
	await fillCompanyStep(page, { company: uniqueName('Stuck GmbH'), website: 'stuck.example.com' });
	await expect(page).toHaveURL(/\/onboarding$/);
});
