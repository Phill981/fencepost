import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { Api, uniqueEmail } from '../support/api';
import { CONTROL, DASHBOARD } from '../support/env';
import { inLang } from '../support/lang';
import { linkFromEmail } from '../support/outbox';
import { radarFixture } from '../support/radar-fixture';

/**
 * WCAG 2.2 AA sweep with axe-core: every route of the dashboard and the
 * marketing site, light + dark, English + German. Product screens run signed
 * in against the real control plane (demo stats, no ClickHouse); invite,
 * public report and FakeStripe pages get real objects made through the API.
 *
 * The UI language is chosen the way a user does (the `fencepost-locale`
 * localStorage key), so the browser locale stays en-US like the other specs;
 * the website pages that have a German URL are opened under /de for German.
 */

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
const THEMES = ['light', 'dark'] as const;
const LOCALES = ['en', 'de'] as const;
type Theme = (typeof THEMES)[number];
type Locale = (typeof LOCALES)[number];

const PUBLIC_ROUTES = [
	'/',
	'/pricing',
	'/crawlers',
	'/bots/gptbot',
	'/bots/chatgpt-user',
	'/radar',
	'/gdpr',
	'/resources',
	'/resources/robots-txt-is-a-request',
	'/status',
	'/docs',
	'/docs/getting-started',
	'/docs/nextjs',
	'/docs/policies',
	'/docs/connectivity',
	'/legal/imprint',
	'/legal/terms',
	'/legal/privacy',
	'/login',
	'/signup',
	'/login/verify?token=not-a-real-token',
	'/unsubscribe?token=not-a-real-token',
	'/email-change?token=not-a-real-token'
];

const APP_ROUTES = [
	'/portfolio',
	'/overview',
	'/traffic',
	'/bots',
	'/policies',
	'/blocked',
	'/visibility',
	'/analytics-check',
	'/monetize',
	'/flagged',
	'/install',
	'/alerts',
	'/billing',
	'/settings',
	'/onboarding'
];

async function prepare(page: Page, theme: Theme, locale: Locale) {
	await page.addInitScript(
		([th, lo]) => {
			localStorage.setItem('fencepost-theme', th);
			localStorage.setItem('fencepost-locale', lo);
		},
		[theme, locale]
	);
	await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' });
}

async function settle(page: Page) {
	await page.waitForLoadState('networkidle');
	// Await blocks render a frame after their data lands.
	await page.waitForTimeout(250);
}

async function expectNoViolations(page: Page) {
	const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
	const summary = result.violations.map((v) => ({
		rule: v.id,
		impact: v.impact,
		help: v.help,
		nodes: v.nodes
			.slice(0, 6)
			.map(
				(n) => `${n.target.join(' ')} — ${[...n.any, ...n.all].map((c) => c.message).join(' / ')}`
			)
	}));
	expect(summary).toEqual([]);
}

async function check(page: Page, path: string, locale: Locale) {
	// A localized website page shows the language of its URL (/de/… German).
	await page.goto(inLang(path, locale));
	await settle(page);
	await expect(page.locator('html')).toHaveAttribute('lang', locale);
	await expectNoViolations(page);
}

for (const theme of THEMES) {
	for (const locale of LOCALES) {
		test.describe(`${theme} · ${locale}`, () => {
			for (const route of PUBLIC_ROUTES) {
				test(`public ${route}`, async ({ page }) => {
					await prepare(page, theme, locale);
					await check(page, route, locale);
				});
			}

			test('public /radar with a result', async ({ page }) => {
				await prepare(page, theme, locale);
				await page.route(`${CONTROL}/public/radar?*`, (route) =>
					route.fulfill({ json: radarFixture('example.com') })
				);
				await page.goto(inLang('/radar?d=example.com', locale));
				await expect(page.locator('#verdict-h')).toBeVisible();
				await settle(page);
				await expectNoViolations(page);
			});

			test('sign-up step 2 and its open states (signed in, no company yet)', async ({ page }) => {
				await prepare(page, theme, locale);
				const api = new Api(page.request);
				await api.verify(await api.signupLink(uniqueEmail('a11y-company')));
				await check(page, '/signup/company', locale);
				// Every inline error shown, the country list open, the VAT field in.
				await page
					.getByRole('button', { name: /Continue to setup|Weiter zur Einrichtung/ })
					.click();
				await page.getByRole('combobox').first().fill('a');
				await expect(page.getByRole('listbox')).toBeVisible();
				await expectNoViolations(page);
				await page.keyboard.press('Enter');
				await expectNoViolations(page);
			});

			test('sign-up step 1 errors and check-your-inbox', async ({ page }) => {
				await prepare(page, theme, locale);
				await page.goto('/signup');
				await settle(page);
				await page.locator('button[type="submit"]').click();
				await expectNoViolations(page);
				await page.locator('input[name="email"]').fill(uniqueEmail('a11y-inbox'));
				await page.locator('input[name="first_name"]').fill('A');
				await page.locator('input[name="last_name"]').fill('B');
				await page.locator('input[name="accept_terms"]').check();
				await page.locator('button[type="submit"]').click();
				await expect(page.getByTestId('dev-link')).toBeVisible();
				await expectNoViolations(page);
			});

			test('settings account area: open states (email change, delete flows, toast)', async ({
				page
			}) => {
				await prepare(page, theme, locale);
				const api = new Api(page.request);
				const { orgId } = await api.account('a11y-account');
				await api.send('POST', '/auth/email-change', { email: uniqueEmail('a11y-new') });
				await api.send('POST', `/api/v1/orgs/${orgId}/members`, {
					email: uniqueEmail('a11y-mate')
				});
				await check(page, '/settings', locale);
				// The delete flow with the last-owner transfer open, then a toast.
				const data = page.locator('#your-data');
				await data.getByRole('button').nth(1).click();
				await expect(data.locator('select')).toBeVisible();
				await page.locator('#em-new').fill('not-an-address');
				await page.locator('#em-new').blur();
				await page.locator('#language select').last().selectOption('UTC');
				await expect(page.locator('.toast')).toBeVisible();
				await settle(page);
				await expectNoViolations(page);
			});

			test('product screens (signed in)', async ({ page }) => {
				test.setTimeout(180_000);
				await prepare(page, theme, locale);
				await new Api(page.request).account('a11y');
				for (const route of APP_ROUTES) {
					await test.step(route, () => check(page, route, locale));
				}
			});
		});
	}
}

test('invite, public report, FakeStripe checkout and portal', async ({ browser }) => {
	test.setTimeout(180_000);
	const owner = await browser.newContext();
	const api = new Api(owner.request);
	const { site } = await api.account('a11y-flows');

	const invitee = uniqueEmail('a11y-invitee');
	await api.send('POST', `/api/v1/org/invites?site=${site.id}`, { email: invitee, role: 'member' });
	const invite = await linkFromEmail([invitee], /\/invite\/[A-Za-z0-9_-]+/);

	const share = await api.send<{ token?: string; url?: string }>(
		'POST',
		`/api/v1/sites/${site.id}/report-share`,
		{ range: '7d', showName: true }
	);
	const report = share.url ? new URL(share.url).pathname : `/r/${share.token}`;

	// Two Checkout sessions: one stays open (the form), one is paid so the
	// portal has a subscription to show.
	const open = await api.send<{ url: string }>('POST', `/api/v1/billing/checkout?site=${site.id}`, {
		plan: 'growth'
	});
	const paid = await api.send<{ url: string }>('POST', `/api/v1/billing/checkout?site=${site.id}`, {
		plan: 'starter'
	});
	const paidId = new URL(paid.url).pathname.split('/').pop();
	const pay = await owner.request.post(`${CONTROL}/fake-stripe/api/checkout/${paidId}/pay`, {
		data: {
			email: 'owner@e2e.fencepost.dev',
			name: 'A11y',
			country: 'AT',
			vat_id: '',
			card: { number: '4242424242424242', exp_month: 12, exp_year: 2034, cvc: '123' }
		}
	});
	expect(pay.ok(), await pay.text()).toBeTruthy();
	const portal = await api.send<{ url: string }>(
		'POST',
		`/api/v1/billing/portal?site=${site.id}`,
		{}
	);
	await owner.close();

	const paths = [invite, report, new URL(open.url).pathname, new URL(portal.url).pathname];
	for (const theme of THEMES) {
		for (const locale of LOCALES) {
			const ctx = await browser.newContext({ baseURL: DASHBOARD });
			const page = await ctx.newPage();
			await prepare(page, theme, locale);
			for (const path of paths) {
				await test.step(`${path} · ${theme} · ${locale}`, () => check(page, path, locale));
			}
			await ctx.close();
		}
	}
});

/* Interactive states a static sweep cannot reach, and the keyboard paths. */
test.describe('keyboard and open states', () => {
	test('skip link is the first tab stop and moves focus to main', async ({ page }) => {
		await prepare(page, 'light', 'en');
		await page.goto('/pricing');
		await settle(page);
		await page.keyboard.press('Tab');
		const skip = page.getByRole('link', { name: 'Skip to content' });
		await expect(skip).toBeFocused();
		await page.keyboard.press('Enter');
		await expect(page.locator('#main')).toBeFocused();
	});

	test('user menu: opens, passes axe, Escape closes and restores focus; language switch', async ({
		page
	}) => {
		// No init script here: the stored choice must survive a reload on its own.
		await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' });
		const { email } = await new Api(page.request).account('a11y-menu');
		await page.goto('/overview');
		await settle(page);
		const button = page.getByRole('button', { name: new RegExp(email) });
		await button.click();
		const menu = page.getByRole('menu', { name: 'Account menu' });
		await expect(menu).toBeVisible();
		await expectNoViolations(page);
		await page.keyboard.press('Escape');
		await expect(menu).toBeHidden();
		await expect(button).toBeFocused();

		await button.click();
		await page.getByRole('menuitemradio', { name: 'Deutsch' }).click();
		await expect(page.locator('html')).toHaveAttribute('lang', 'de');
		await expect(page.getByRole('heading', { name: 'Übersicht', level: 1 })).toBeVisible();
		await page.reload();
		await expect(page.getByRole('heading', { name: 'Übersicht', level: 1 })).toBeVisible();
	});

	test('traffic drawer: focus moves in, axe passes, Escape closes and restores focus', async ({
		page
	}) => {
		await prepare(page, 'light', 'de');
		await new Api(page.request).account('a11y-drawer');
		await page.goto('/traffic');
		await settle(page);
		const opener = page.getByRole('button', { name: /^Details zu / }).first();
		await opener.focus();
		await page.keyboard.press('Enter');
		const dialog = page.getByRole('dialog');
		await expect(dialog).toBeVisible();
		await expect(dialog.locator(':focus')).toHaveCount(1);
		await expectNoViolations(page);
		await page.keyboard.press('Escape');
		await expect(dialog).toBeHidden();
		await expect(opener).toBeFocused();
	});

	test('tour: first login opens it, axe passes on a spotlight step and the closing card, Escape restores focus', async ({
		page
	}) => {
		await prepare(page, 'dark', 'en');
		await new Api(page.request).account('a11y-tour', { tour: true });
		await page.goto('/overview');
		const dialog = page.getByRole('dialog', { name: 'Dashboard tour' });
		await expect(dialog).toBeVisible();
		await expect(dialog.getByRole('button', { name: 'Next' })).toBeFocused();
		await expectNoViolations(page);
		// Tab stays inside the card.
		await page.keyboard.press('Tab');
		await expect(dialog.locator(':focus')).toHaveCount(1);
		await page.keyboard.press('Escape');
		await expect(dialog).toBeHidden();

		// Replayed from the user menu: every step to the closing card, then
		// Escape ends it and focus goes back to the menu button.
		const button = page.getByRole('button', { name: 'Account menu' });
		await button.click();
		await page.getByRole('menuitem', { name: 'Replay tour' }).click();
		await expect(dialog).toBeVisible();
		await expect(dialog).toContainText('Step 1 of 10');
		for (let i = 0; i < 9; i++) {
			await dialog.getByRole('button', { name: 'Next' }).click();
			await expect(dialog).toContainText(`Step ${i + 2} of 10`);
		}
		await expect(dialog).toHaveAttribute('data-step', 'done');
		await expectNoViolations(page);
		await page.keyboard.press('Escape');
		await expect(dialog).toBeHidden();
		await expect(button).toBeFocused();
	});

	test('policy tabs work with the arrow keys', async ({ page }) => {
		await prepare(page, 'light', 'en');
		await new Api(page.request).account('a11y-tabs');
		await page.goto('/policies');
		await settle(page);
		const first = page.getByRole('tab', { name: 'Site defaults' });
		await first.focus();
		await page.keyboard.press('ArrowRight');
		await expect(page.getByRole('tab', { name: 'Route rules' })).toBeFocused();
		await expect(page.getByRole('tab', { name: 'Route rules' })).toHaveAttribute(
			'aria-selected',
			'true'
		);
		await expectNoViolations(page);
	});

	test('chart table views pass axe', async ({ page }) => {
		await prepare(page, 'dark', 'de');
		await new Api(page.request).account('a11y-charts');
		await page.goto('/overview');
		await settle(page);
		const toggles = page.getByRole('button', { name: 'Als Tabelle anzeigen' });
		while ((await toggles.count()) > 0) await toggles.first().click();
		await expectNoViolations(page);
	});

	test('the language suggestion on a page in the other language passes axe and dismisses', async ({
		page
	}) => {
		await prepare(page, 'dark', 'en');
		await page.goto('/de/pricing');
		await settle(page);
		await expect(page.locator('html')).toHaveAttribute('lang', 'de');
		const hint = page.getByRole('complementary', { name: 'Language suggestion' });
		await expect(hint).toBeVisible();
		await expect(hint).toHaveAttribute('lang', 'en');
		await expectNoViolations(page);
		await hint.getByRole('button', { name: 'Dismiss' }).click();
		await expect(hint).toBeHidden();
		await page.reload();
		await settle(page);
		await expect(hint).toBeHidden();
	});

	test('legal pages follow the UI language, ?lang= still wins', async ({ page }) => {
		await prepare(page, 'light', 'en');
		await page.goto('/legal/imprint');
		await expect(page.locator('main')).toHaveAttribute('lang', 'en');
		await page.goto('/legal/imprint?lang=de');
		await expect(page.locator('main')).toHaveAttribute('lang', 'de');
		await expect(page.locator('html')).toHaveAttribute('lang', 'de');
	});
});
