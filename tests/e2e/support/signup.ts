/** The two sign-up steps through the UI, for specs that walk them. */
import { expect, type Page } from '@playwright/test';

export async function fillAccountStep(
	page: Page,
	opts: { email: string; first?: string; last?: string; newsletter?: boolean }
) {
	await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible();
	await page.getByLabel('Business email').fill(opts.email);
	await page.getByLabel('First name').fill(opts.first ?? 'Erika');
	await page.getByLabel('Last name').fill(opts.last ?? 'Muster');
	await page.getByRole('checkbox', { name: /terms of service/ }).check();
	if (opts.newsletter) await page.getByRole('checkbox', { name: /product updates/ }).check();
	await page.getByRole('button', { name: 'Continue', exact: true }).click();
	await expect(page.getByRole('heading', { name: 'Check your inbox' })).toBeVisible();
}

export async function chooseCountry(page: Page, search: string, name: string) {
	const box = page.getByRole('combobox', { name: 'Country' });
	await box.click();
	await box.fill(search);
	await page
		.getByRole('option', { name: new RegExp(`^\\S*\\s*${name}`) })
		.first()
		.click();
	await expect(box).toHaveValue(name);
}

export async function fillCompanyStep(
	page: Page,
	opts: { company: string; website: string; country?: [string, string]; vat?: string }
) {
	await expect(page.getByRole('heading', { name: 'Tell us about your company' })).toBeVisible();
	await page.getByLabel('Company name').fill(opts.company);
	await page.getByLabel('Website').fill(opts.website);
	const [search, name] = opts.country ?? ['austr', 'Austria'];
	await chooseCountry(page, search, name);
	if (opts.vat) await page.getByLabel(/VAT ID/).fill(opts.vat);
	await page.getByRole('radiogroup', { name: 'Your role' }).getByText('Developer').click();
	await page.getByRole('radiogroup', { name: 'Company size' }).getByText('2–10').click();
	await page.getByRole('button', { name: 'Continue to setup' }).click();
}
