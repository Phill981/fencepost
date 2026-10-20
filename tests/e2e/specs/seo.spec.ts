import { expect, test } from '@playwright/test';

/**
 * What a crawler or link unfurler gets without running JavaScript: German
 * prerendered HTML under /de/…, per-language canonical + hreflang, the OG
 * image card, and the sitemap with both URLs (apps/dashboard README
 * "Marketing site: prerendered pages").
 */

const ORIGIN = 'https://fencepost.dev';

function attr(html: string, pattern: RegExp): string | undefined {
	return pattern.exec(html)?.[1];
}

test('German pages are German HTML before any script runs', async ({ request }) => {
	const cases = [
		{ path: '/de', title: /Der EU-native KI-Bot-Schutz/, text: 'Wissen, wer Sie crawlt.' },
		{ path: '/de/pricing', title: /Preise/, text: 'Tarife' },
		{ path: '/de/crawlers', title: /KI/, text: 'Das KI-Bot-Verzeichnis' },
		{
			path: '/de/bots/claudebot',
			title: /KI-Crawler von Anthropic/,
			text: 'Was Fencepost standardmäßig mit ClaudeBot macht'
		},
		{
			path: '/de/resources/robots-txt-is-a-request',
			title: /robots\.txt ist eine Bitte/,
			text: 'Durchsetzung ist eine Entscheidung'
		},
		{ path: '/de/docs/getting-started', title: /Erste Schritte/, text: 'Erste Schritte' }
	];
	for (const c of cases) {
		await test.step(c.path, async () => {
			const res = await request.get(c.path);
			expect(res.status()).toBe(200);
			const html = await res.text();
			expect(html).toContain('<html lang="de">');
			expect(attr(html, /<title>([^<]*)<\/title>/)).toMatch(c.title);
			expect(html).toContain(c.text);
			const en = c.path === '/de' ? '/' : c.path.slice(3);
			expect(html).toContain(`<link rel="canonical" href="${ORIGIN}${c.path}"`);
			expect(html).toContain(`<link rel="alternate" hreflang="en" href="${ORIGIN}${en}"`);
			expect(html).toContain(`<link rel="alternate" hreflang="de" href="${ORIGIN}${c.path}"`);
			expect(html).toContain(`<link rel="alternate" hreflang="x-default" href="${ORIGIN}${en}"`);
			expect(html).toContain('<meta property="og:locale" content="de_AT"');
			expect(html).toContain('<meta name="twitter:card" content="summary_large_image"');
			const image = attr(html, /<meta property="og:image" content="([^"]+)"/);
			expect(image).toMatch(new RegExp(`^${ORIGIN}/og/de/[a-z0-9-]+\\.png$`));
			expect(attr(html, /<meta name="twitter:image" content="([^"]+)"/)).toBe(image);
			// Internal links stay in German.
			expect(html).toContain('href="/de/pricing"');
		});
	}
});

test('English pages stay unprefixed and point at their German twin', async ({ request }) => {
	const html = await (await request.get('/pricing')).text();
	expect(html).toContain('<html lang="en">');
	expect(html).toContain(`<link rel="canonical" href="${ORIGIN}/pricing"`);
	expect(html).toContain(`<link rel="alternate" hreflang="de" href="${ORIGIN}/de/pricing"`);
	expect(html).toContain(`<meta property="og:image" content="${ORIGIN}/og/en/pricing.png"`);
	const home = await (await request.get('/')).text();
	expect(home).toContain('<html lang="en">');
	expect(home).toContain(`<link rel="alternate" hreflang="de" href="${ORIGIN}/de"`);
});

test('the OG cards are PNGs of 1200×630', async ({ request }) => {
	for (const path of [
		'/og/de/bots-claudebot.png',
		'/og/en/home.png',
		'/og/de/guide-bot-free-analytics.png'
	]) {
		const res = await request.get(path);
		expect(res.status(), path).toBe(200);
		const png = await res.body();
		expect(png.subarray(1, 4).toString('latin1')).toBe('PNG');
		expect(png.readUInt32BE(16)).toBe(1200);
		expect(png.readUInt32BE(20)).toBe(630);
	}
});

test('the sitemap lists both languages with alternates', async ({ request }) => {
	const xml = await (await request.get('/sitemap.xml')).text();
	expect(xml).toContain(`<loc>${ORIGIN}/de/bots/claudebot</loc>`);
	expect(xml).toContain(`<loc>${ORIGIN}/bots/claudebot</loc>`);
	expect(xml).toContain(
		`<xhtml:link rel="alternate" hreflang="de" href="${ORIGIN}/de/bots/claudebot"/>`
	);
	expect(xml).not.toContain('/de/agencies');
});

test.describe('without JavaScript', () => {
	test.use({ javaScriptEnabled: false });

	test('a German page reads German and its switch links to English', async ({ page }) => {
		await page.goto('/de/bots/gptbot');
		await expect(page.locator('html')).toHaveAttribute('lang', 'de');
		await expect(page.getByRole('heading', { level: 1 })).toHaveText('GPTBot');
		await expect(page.getByRole('link', { name: /Alle Crawler-Familien/ })).toHaveAttribute(
			'href',
			'/de/crawlers'
		);
		const sw = page.getByRole('contentinfo').getByRole('group', { name: 'Sprache' });
		await expect(sw.getByRole('link', { name: 'English' })).toHaveAttribute('href', '/bots/gptbot');
		await expect(sw.getByRole('link', { name: 'Deutsch' })).toHaveAttribute('aria-current', 'true');
	});
});

test('the language switch moves between the two URLs and is kept', async ({ page }) => {
	await page.goto('/pricing');
	await page.getByRole('contentinfo').getByRole('link', { name: 'Deutsch' }).click();
	await expect(page).toHaveURL(/\/de\/pricing$/);
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('Preise');
	await page
		.getByRole('navigation', { name: 'Website' })
		.getByRole('link', { name: 'Doku' })
		.click();
	await expect(page).toHaveURL(/\/de\/docs$/);
	await page.getByRole('banner').getByRole('link', { name: /EN/ }).click();
	await expect(page).toHaveURL(/\/docs$/);
	await expect(page.locator('html')).toHaveAttribute('lang', 'en');
	expect(await page.evaluate(() => localStorage.getItem('fencepost-locale'))).toBe('en');
});

test('the hidden agency page is hidden in German too', async ({ page }) => {
	await page.goto('/de/agencies');
	await expect(page.getByText('404').first()).toBeVisible();
	await expect(page.getByRole('heading', { name: 'Die Agency Engine' })).toHaveCount(0);
});
