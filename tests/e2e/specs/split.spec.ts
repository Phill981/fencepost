/**
 * Website and product on two hosts: http://site.test (marketing) and
 * http://app.site.test (the product), control plane on control.site.test —
 * the production shape (fencepost.dev / app. / control.), one build.
 * Runs in the `split` project only (playwright.config.ts).
 */
import { expect, test, type Page } from '@playwright/test';
import { Api, uniqueEmail, uniqueName } from '../support/api';
import { fillAccountStep, fillCompanyStep } from '../support/signup';
import { SPLIT_APP, SPLIT_CONTROL, SPLIT_CONTROL_LOCAL, SPLIT_SITE } from '../support/env';

async function signIn(page: Page, email: string) {
	await page.getByLabel('Work email').fill(email);
	await page.getByRole('button', { name: 'Email me a sign-in link' }).click();
	await expect(page.getByRole('heading', { name: 'Check your inbox' })).toBeVisible();
	await page.getByRole('link', { name: 'Open sign-in link' }).click();
}

test('header "Sign in" and "Get started" lead to the app host', async ({ page }) => {
	await page.goto(`${SPLIT_SITE}/`);
	const banner = page.getByRole('banner');
	await expect(banner.getByRole('link', { name: /Open dashboard/ })).toHaveCount(0);
	const signUp = banner.getByRole('link', { name: /Get started/ });
	await expect(signUp).toHaveAttribute('href', `${SPLIT_APP}/signup`);
	const signIn = banner.getByRole('link', { name: 'Sign in', exact: true });
	await expect(signIn).toHaveAttribute('href', `${SPLIT_APP}/login`);
	await signIn.click();
	await expect(page).toHaveURL(`${SPLIT_APP}/login`);
	await expect(page.getByRole('heading', { name: 'Sign in', level: 1 })).toBeVisible();

	// German: Anmelden / Registrieren.
	await page.goto(`${SPLIT_SITE}/`);
	await page.evaluate(() => localStorage.setItem('fencepost-locale', 'de'));
	await page.reload();
	await expect(banner.getByRole('link', { name: 'Anmelden', exact: true })).toBeVisible();
	await expect(banner.getByRole('link', { name: /Registrieren/ })).toBeVisible();
});

test('two-step sign-up on the app host: the link continues at the company step', async ({
	page
}) => {
	await page.goto(`${SPLIT_APP}/signup`);
	await fillAccountStep(page, { email: uniqueEmail('split-signup') });
	await page.getByRole('link', { name: 'Open sign-in link' }).click();
	await expect(page).toHaveURL(new RegExp(`^${SPLIT_APP}/signup/company`));
	await fillCompanyStep(page, { company: uniqueName('Split Co'), website: 'split.example.com' });
	await expect(page).toHaveURL(`${SPLIT_APP}/onboarding`);
	await expect(page.getByLabel('Domain')).toHaveValue('split.example.com');
});

test('a pricing CTA opens sign-up on the app host with the plan', async ({ page }) => {
	await page.goto(`${SPLIT_SITE}/pricing`);
	await page
		.getByRole('main')
		.getByRole('article')
		.filter({ has: page.getByRole('heading', { name: 'Starter', exact: true }) })
		.getByRole('link', { name: 'Get started' })
		.click();
	await expect(page).toHaveURL(`${SPLIT_APP}/signup?plan=starter`);
	await expect(page.getByTestId('plan-note')).toContainText('Starter');
});

test('pages typed on the wrong host move to the right one', async ({ page }) => {
	await page.goto(`${SPLIT_SITE}/login?next=%2Fbilling#x`);
	await expect(page).toHaveURL(`${SPLIT_APP}/login?next=%2Fbilling#x`);

	await page.goto(`${SPLIT_APP}/pricing`);
	await expect(page).toHaveURL(`${SPLIT_SITE}/pricing`);
	await page.goto(`${SPLIT_APP}/docs/getting-started`);
	await expect(page).toHaveURL(`${SPLIT_SITE}/docs/getting-started`);
	// A prerendered marketing page too.
	await page.goto(`${SPLIT_APP}/crawlers`);
	await expect(page).toHaveURL(`${SPLIT_SITE}/crawlers`);
	await expect(page.getByRole('heading', { level: 1 })).toBeVisible();

	// Back does not return to the wrong host: the redirects left no history entry.
	await page.goBack();
	await expect(page).toHaveURL(`${SPLIT_SITE}/docs/getting-started`);
});

test('sign in on the app host, work there, sign out to the website', async ({ page, request }) => {
	const { email, orgId } = await new Api(request, SPLIT_CONTROL_LOCAL).account('split');

	// Typed on the website: the app host's guard asks for a session.
	await page.goto(`${SPLIT_SITE}/overview`);
	await expect(page).toHaveURL(`${SPLIT_APP}/login`);
	await signIn(page, email);
	await expect(page).toHaveURL(`${SPLIT_APP}/overview`);
	const menu = page.getByRole('button', { name: new RegExp(email) });
	await expect(menu).toBeVisible();

	// The session cookie belongs to the control plane's host, not to either page host.
	const cookies = await page.context().cookies();
	expect(cookies.find((c) => c.name === 'fp_session')?.domain).toBe('control.site.test');

	// Cross-origin (same-site) mutation from the app host: cookie + CSRF token + CORS.
	const renamed = await page.evaluate(
		async ({ control, org }) => {
			const me = await (await fetch(`${control}/auth/me`, { credentials: 'include' })).json();
			const res = await fetch(`${control}/api/v1/orgs/${org}`, {
				method: 'PATCH',
				credentials: 'include',
				headers: { 'content-type': 'application/json', 'x-csrf-token': me.csrf_token },
				body: JSON.stringify({ name: 'Split GmbH' })
			});
			return res.status;
		},
		{ control: SPLIT_CONTROL, org: orgId }
	);
	expect(renamed).toBe(200);

	// Typed on the website while signed in: straight to the screen.
	await page.goto(`${SPLIT_SITE}/traffic`);
	await expect(page).toHaveURL(`${SPLIT_APP}/traffic`);

	// The rail's docs link points at the website.
	await expect(page.getByRole('link', { name: /Docs/ }).first()).toHaveAttribute(
		'href',
		new RegExp(`^${SPLIT_SITE}/docs`)
	);

	await menu.click();
	await page.getByRole('menuitem', { name: 'Sign out' }).click();
	await expect(page).toHaveURL(`${SPLIT_SITE}/`);
});
