import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { CONTROL_ORIGIN, mockControlPlane } from './fixtures';

/**
 * WCAG 2.2 AA sweep: every route, light + dark, English + German. The build
 * runs on the deterministic mock API; pages that need the control plane
 * (auth, invite, FakeStripe) get canned responses from ./fixtures.
 */

const ROUTES = [
	// marketing
	'/',
	'/pricing',
	'/crawlers',
	'/status',
	'/docs',
	'/docs/getting-started',
	'/docs/nextjs',
	'/legal/imprint',
	'/legal/terms',
	'/legal/privacy',
	'/r/demo-report-token',
	// product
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
	// auth + flows outside the shell
	'/login',
	'/signup',
	'/login/verify?token=expired-token',
	'/onboarding',
	'/invite/inv-token',
	'/fake-stripe/checkout/cs_test_1',
	'/fake-stripe/portal/bps_test_1'
];

const THEMES = ['light', 'dark'] as const;
const LOCALES = ['en', 'de'] as const;

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

async function prepare(page: Page, theme: string, locale: string) {
	await page.addInitScript(
		([th, lo]) => {
			try {
				localStorage.setItem('fencepost-theme', th);
				localStorage.setItem('fencepost-locale', lo);
			} catch {
				/* ignore */
			}
		},
		[theme, locale]
	);
	await page.emulateMedia({ reducedMotion: 'reduce', colorScheme: theme as 'light' | 'dark' });
	await mockControlPlane(page);
}

async function settle(page: Page) {
	await page.waitForLoadState('networkidle');
	// Await blocks and lazy panels render a frame after the data lands.
	await page.waitForTimeout(300);
}

function summarise(violations: Awaited<ReturnType<AxeBuilder['analyze']>>['violations']) {
	return violations.map((v) => ({
		rule: v.id,
		impact: v.impact,
		help: v.help,
		nodes: v.nodes
			.slice(0, 6)
			.map(
				(n) => `${n.target.join(' ')} — ${[...n.any, ...n.all].map((c) => c.message).join(' / ')}`
			)
	}));
}

for (const route of ROUTES) {
	for (const theme of THEMES) {
		for (const locale of LOCALES) {
			test(`${route} · ${theme} · ${locale}`, async ({ page }) => {
				await prepare(page, theme, locale);
				await page.goto(route);
				await settle(page);
				await expect(page.locator('html')).toHaveAttribute('lang', locale);
				const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
				expect(summarise(result.violations)).toEqual([]);
			});
		}
	}
}

/* Interactive states the static sweep cannot reach. */
test.describe('open states', () => {
	for (const locale of LOCALES) {
		test(`user menu · ${locale}`, async ({ page }) => {
			await prepare(page, 'light', locale);
			await page.goto('/overview');
			await settle(page);
			const button = page.locator('.who-btn');
			await button.click();
			await expect(page.locator('#user-menu')).toBeVisible();
			const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
			expect(summarise(result.violations)).toEqual([]);
			await page.keyboard.press('Escape');
			await expect(page.locator('#user-menu')).toBeHidden();
			await expect(button).toBeFocused();
		});

		test(`traffic drawer · ${locale}`, async ({ page }) => {
			await prepare(page, 'dark', locale);
			await page.goto('/traffic');
			await settle(page);
			await page.locator('table.data tbody tr').first().click();
			const dialog = page.getByRole('dialog');
			await expect(dialog).toBeVisible();
			await expect(dialog.locator(':focus')).toHaveCount(1);
			const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
			expect(summarise(result.violations)).toEqual([]);
			await page.keyboard.press('Escape');
			await expect(dialog).toBeHidden();
		});
	}

	test('chart table views', async ({ page }) => {
		await prepare(page, 'light', 'de');
		await page.goto('/overview');
		await settle(page);
		for (const btn of await page.getByRole('button', { name: 'Als Tabelle anzeigen' }).all()) {
			await btn.click();
		}
		const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
		expect(summarise(result.violations)).toEqual([]);
	});

	test('skip link is the first tab stop and moves focus to main', async ({ page }) => {
		await prepare(page, 'light', 'en');
		await page.goto('/overview');
		await settle(page);
		await page.keyboard.press('Tab');
		const skip = page.getByRole('link', { name: 'Skip to content' });
		await expect(skip).toBeFocused();
		await page.keyboard.press('Enter');
		await expect(page.locator('#main')).toBeFocused();
	});
});

export { CONTROL_ORIGIN };
