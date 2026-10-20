import { expect, test } from '@playwright/test';
import { CONTROL } from '../support/env';
import { emailsContaining } from '../support/outbox';
import { radarFixture } from '../support/radar-fixture';

// The agency channel is hidden (SHOW_AGENCIES = false in
// apps/dashboard/src/lib/marketing/site.ts); flip the skips when it goes public.
test('the header links to Radar and not (yet) to the agency page', async ({ page }) => {
	await page.goto('/');
	const nav = page.getByRole('navigation', { name: 'Site' });
	await nav.getByRole('link', { name: 'Radar' }).click();
	await expect(page).toHaveURL(/\/radar$/);
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('Scraper Radar');
	await expect(nav.getByRole('link', { name: 'For agencies' })).toHaveCount(0);
});

test('the hidden agency page renders the not-found page', async ({ page }) => {
	// A static SPA answers 200 for any path; the 404 comes from the route's load.
	await page.goto('/agencies');
	await expect(page.getByText('404').first()).toBeVisible();
	await expect(page.getByRole('heading', { name: 'The Agency Engine' })).toHaveCount(0);
});

test('directory pages are prerendered HTML with their own meta tags', async ({ request }) => {
	const res = await request.get('/bots/gptbot');
	expect(res.status()).toBe(200);
	const html = await res.text();
	// Present before any JavaScript runs: what a search engine or unfurler sees.
	expect(html).toContain('<meta property="og:title" content="GPTBot by OpenAI"');
	expect(html).toContain('<link rel="canonical" href="https://fencepost.dev/bots/gptbot"');
	expect(html).toMatch(/<h1[^>]*>.*GPTBot/s);
	const sitemap = await request.get('/sitemap.xml');
	expect(sitemap.status()).toBe(200);
	expect(await sitemap.text()).toContain('<loc>https://fencepost.dev/bots/claudebot</loc>');
});

test('the directory index links every family to its page', async ({ page }) => {
	await page.goto('/crawlers');
	await page.getByRole('link', { name: 'GPTBot', exact: true }).click();
	await expect(page).toHaveURL(/\/bots\/gptbot$/);
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('GPTBot');
	await expect(
		page.getByText('Rate-limit').or(page.getByText('Block', { exact: true }))
	).toBeVisible();
	await page.getByRole('link', { name: 'All crawler families' }).click();
	await expect(page).toHaveURL(/\/crawlers$/);
});

test('the German directory page is German under /de', async ({ page }) => {
	await page.goto('/de/bots/claudebot');
	await expect(page.locator('html')).toHaveAttribute('lang', 'de');
	await expect(
		page.getByRole('heading', { name: 'Was Fencepost standardmäßig mit ClaudeBot macht' })
	).toBeVisible();
	await expect(page).toHaveTitle(/KI-Crawler von Anthropic/);
});

test('the radar refuses what is not a public domain, via the real control plane', async ({
	page
}) => {
	const errors: string[] = [];
	page.on('pageerror', (e) => errors.push(e.message));
	await page.goto('/radar?d=127.0.0.1');
	await expect(page.getByRole('alert')).toContainText('does not look like a public domain name');
	await page.getByRole('textbox', { name: 'Domain' }).fill('localhost');
	await page.getByRole('button', { name: 'Scan' }).click();
	await expect(page.getByRole('alert')).toBeVisible();
	expect(errors).toEqual([]);
});

test('a radar result shows the verdict, the table and a shareable URL', async ({ page }) => {
	await page.route(`${CONTROL}/public/radar?*`, (route) =>
		route.fulfill({ json: radarFixture('example.com') })
	);
	await page.goto('/radar');
	await page.getByRole('textbox', { name: 'Domain' }).fill('example.com');
	await page.getByRole('button', { name: 'Scan' }).click();
	await expect(page.getByRole('heading', { name: 'Verdict for example.com' })).toBeVisible();
	await expect(page).toHaveURL(/\/radar\?d=example\.com$/);
	await expect(page.getByText('llms.txt missing')).toBeVisible();
	await expect(page.getByText(/AI crawlers not mentioned/)).toBeVisible();
	await page.getByRole('button', { name: /^blocked \(1\)$/ }).click();
	const rows = page.getByRole('region', { name: 'Every AI crawler family' }).locator('tbody tr');
	await expect(rows).toHaveCount(1);
	await expect(rows.first()).toContainText('GPTBot');
	// The shared link scans again on arrival.
	await page.goto('/radar?d=example.com');
	await expect(page.getByRole('heading', { name: 'Verdict for example.com' })).toBeVisible();
});

test.skip('the agency form is delivered through the console emailer', async ({ page }) => {
	const email = `lead-${Date.now()}@agency.example`;
	await page.goto('/agencies');
	await page.getByRole('link', { name: 'Join the agency waitlist' }).click();
	await page.getByLabel('Work email').fill(email);
	await page.getByLabel(/Agency name/).fill('Agentur Test GmbH');
	await page.getByLabel(/Client sites/).fill('14');
	await page.getByRole('button', { name: 'Send' }).click();
	await expect(page.getByRole('status')).toContainText('Your message reached us');
	await expect.poll(() => emailsContaining([email, 'Agentur Test GmbH']).length).toBe(1);
});

test('guides render in both languages', async ({ page }) => {
	await page.goto('/resources');
	await page.getByRole('link', { name: /robots\.txt is a request/ }).click();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText(
		'robots.txt is a request. Enforcement is a decision.'
	);
	await page.getByRole('contentinfo').getByRole('link', { name: 'Deutsch' }).click();
	await expect(page).toHaveURL(/\/de\/resources\/robots-txt-is-a-request$/);
	await expect(page.getByRole('heading', { level: 1 })).toHaveText(
		'robots.txt ist eine Bitte. Durchsetzung ist eine Entscheidung.'
	);
	// The switch stored the choice: the unprefixed page now only suggests German.
	expect(await page.evaluate(() => localStorage.getItem('fencepost-locale'))).toBe('de');
});
