import { expect, test, type Page } from '@playwright/test';
import { Api } from '../support/api';
import { DASHBOARD } from '../support/env';

/** Console errors and uncaught exceptions while `run` executes. */
async function collectErrors(page: Page, run: () => Promise<void>): Promise<string[]> {
	const errors: string[] = [];
	const onConsole = (m: { type(): string; text(): string }) => {
		if (m.type() === 'error') errors.push(m.text());
	};
	const onError = (e: Error) => errors.push(e.message);
	page.on('console', onConsole);
	page.on('pageerror', onError);
	await run();
	page.off('console', onConsole);
	page.off('pageerror', onError);
	return errors;
}

const PAGES: [string, RegExp][] = [
	['/', /./],
	['/pricing', /pricing/i],
	['/crawlers', /bot directory/i],
	['/bots/gptbot', /GPTBot/],
	['/bots/google-extended', /Google-Extended/],
	['/radar', /Scraper Radar/],
	['/agencies', /Agency Engine/],
	['/gdpr', /DPO/],
	['/resources', /Guides/],
	['/resources/verify-ai-crawlers', /verify/i],
	['/resources/bot-free-analytics', /analytics/i],
	['/docs', /docs|documentation/i],
	// The legal pages follow the UI language (English here: locale en-US);
	// ?lang= still selects a version explicitly.
	['/legal/imprint', /imprint/i],
	['/legal/terms', /terms/i],
	['/legal/privacy', /privacy/i],
	['/legal/imprint?lang=de', /Impressum/],
	['/legal/terms?lang=de', /AGB|Allgemeine/],
	['/legal/privacy?lang=de', /Datenschutz/],
	['/status', /status/i]
];

for (const [path, heading] of PAGES) {
	test(`${path} renders without console errors`, async ({ page }) => {
		const errors = await collectErrors(page, async () => {
			await page.goto(path);
			await expect(page.getByRole('heading', { level: 1 }).first()).toHaveText(heading);
			await page.waitForLoadState('networkidle');
		});
		expect(errors).toEqual([]);
	});
}

test('every footer link opens a page on this origin without errors', async ({ page }) => {
	await page.goto('/');
	const footer = page.getByRole('contentinfo');
	await expect(footer.getByRole('navigation', { name: 'Legal' })).toBeVisible();
	const hrefs = await footer
		.getByRole('link')
		.evaluateAll((links) => links.map((a) => (a as HTMLAnchorElement).href));
	const internal = [...new Set(hrefs.map((h) => h.split('#')[0]))].filter((h) =>
		h.startsWith(DASHBOARD)
	);
	expect(internal.length).toBeGreaterThan(3);
	for (const href of internal) {
		const errors = await collectErrors(page, async () => {
			const res = await page.goto(href);
			expect(res?.status(), href).toBe(200);
			await expect(page.getByRole('heading', { level: 1 }).first(), href).toBeVisible();
			await page.waitForLoadState('networkidle');
		});
		// A link into the app lands on sign-in; the guard's /auth/me probe answers 401.
		const signIn = new URL(page.url()).pathname === '/login';
		expect(
			errors.filter((e) => !(signIn && e.includes('401'))),
			href
		).toEqual([]);
	}
});

test('the pricing call to action leads to sign-up', async ({ page }) => {
	await page.goto('/pricing');
	await page
		.getByRole('main')
		.getByRole('link', { name: /start|trial|sign up/i })
		.first()
		.click();
	await expect(page).toHaveURL(/\/(signup|login|overview)/);
});

test('a shared report opened from a link-preview hand-off drops ?view=1', async ({
	page,
	request
}) => {
	const api = new Api(request);
	const { site } = await api.account('report');
	const { token } = await api.send<{ token: string }>(
		'POST',
		`/api/v1/sites/${site.id}/report-share`,
		{ range: '7d', showName: true }
	);
	const errors = await collectErrors(page, async () => {
		await page.goto(`/r/${token}?view=1`);
		await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
		await expect(page).toHaveURL(`${DASHBOARD}/r/${token}`);
	});
	// Without ClickHouse the public report is honestly unavailable (503), never demo data.
	expect(errors.filter((e) => !e.includes('503'))).toEqual([]);
});
