// Screenshots for the landing page's product tour (apps/dashboard/static/tour),
// taken from the running sim lab's "Demo Site" at 1440×900 in light and dark.
//
//   cd tests/e2e && FP_TOUR_EMAIL=<lab owner> node support/tour-shots.mjs [dashboard url] [out dir]
//
// Defaults: http://localhost:8080 and apps/dashboard/static/tour. Signs in as
// FP_TOUR_EMAIL — the lab org's owner, i.e. the first address of
// FENCEPOST_ADMIN_EMAILS in apps/control/.env when the lab seeded — through
// the dev-only sign-in link (lab without a Resend key), pins the Demo Site in
// the switcher and refuses to shoot a page that fell back to mock data. Each
// shot is cropped per screen and written as WebP (needs `cwebp` on PATH;
// without it the PNG is kept). Mind the control plane's magic-link limit
// (5 per e-mail per 15 minutes) when re-running.
import { chromium } from '@playwright/test';
import { spawnSync } from 'node:child_process';
import { mkdirSync, unlinkSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const BASE = process.argv[2] ?? 'http://localhost:8080';
const EMAIL = process.env.FP_TOUR_EMAIL;
if (!EMAIL) {
	console.error('Set FP_TOUR_EMAIL to the lab org owner (first of FENCEPOST_ADMIN_EMAILS).');
	process.exit(2);
}
const OUT =
	process.argv[3] ??
	resolve(fileURLToPath(import.meta.url), '../../../../apps/dashboard/static/tour');
mkdirSync(OUT, { recursive: true });

/** @typedef {{ id: string, path: string, height: number, top?: number, after?: (page: import('@playwright/test').Page) => Promise<void> }} Shot */

/** @type {Shot[]} */
const SHOTS = [
	{ id: 'overview', path: '/overview', height: 900 },
	{
		id: 'traffic',
		path: '/traffic',
		height: 900,
		after: async (page) => {
			const row = page.getByRole('button', { name: /^Details for /i }).first();
			await row.waitFor({ timeout: 10_000 });
			await row.click();
			await page.getByRole('dialog').waitFor();
			await page.waitForTimeout(500);
		}
	},
	{ id: 'policies', path: '/policies', height: 660 },
	{ id: 'bots', path: '/bots', height: 600 },
	{ id: 'visibility', path: '/visibility', height: 900 },
	{
		id: 'benchmarks',
		path: '/overview',
		height: 790,
		top: 16,
		after: async (page) => {
			const h = page.getByRole('heading', { name: /benchmark/i }).first();
			await h.waitFor({ timeout: 10_000 });
			await h.evaluate((el) => {
				(el.closest('section') ?? el).scrollIntoView({ block: 'start' });
				window.scrollBy(0, -24);
			});
			await page.waitForTimeout(600);
		}
	},
	{ id: 'monetize', path: '/monetize', height: 790 },
	{ id: 'portfolio', path: '/portfolio', height: 500 }
];

const SITE = 'select[aria-label="Site"]';

const browser = await chromium.launch();
const context = await browser.newContext({
	viewport: { width: 1440, height: 900 },
	deviceScaleFactor: 1,
	locale: 'en-US',
	timezoneId: 'Europe/Vienna',
	reducedMotion: 'reduce'
});
await context.addInitScript(() => localStorage.setItem('fencepost-locale', 'en'));
const page = await context.newPage();

await page.goto(`${BASE}/login`);
await page.getByLabel(/email/i).fill(EMAIL);
await page
	.getByRole('button', { name: /send|sign in|link/i })
	.first()
	.click();
await page.getByTestId('dev-link').click({ timeout: 15_000 });
await page.waitForURL(/\/(overview|portfolio|onboarding)/, { timeout: 20_000 });
await page.waitForFunction((s) => (document.querySelector(s)?.options.length ?? 0) > 0, SITE, {
	timeout: 20_000
});
const sites = await page.locator(SITE).evaluate((el) => [...el.options].map((o) => o.label));
const demo = sites.find((l) => /demo site/i.test(l));
if (!demo) throw new Error(`no Demo Site in the switcher (${sites.join(', ')})`);
await page.locator(SITE).selectOption({ label: demo });

const onDemoSite = () =>
	page
		.locator(SITE)
		.evaluate((el) => /demo site/i.test(el.options[el.selectedIndex]?.label ?? ''))
		.catch(() => false);

let total = 0;
for (const theme of ['light', 'dark']) {
	await page.emulateMedia({ colorScheme: theme });
	await page.evaluate((th) => localStorage.setItem('fencepost-theme', th), theme);
	for (const shot of SHOTS) {
		let live = false;
		// A throttled API makes the client fall back to mock data; wait it out.
		for (let attempt = 0; attempt < 4 && !live; attempt++) {
			await page.goto(`${BASE}${shot.path}`);
			await page.waitForLoadState('networkidle');
			await page.waitForTimeout(900);
			live = await onDemoSite();
			if (!live) await page.waitForTimeout(8000);
		}
		if (!live) throw new Error(`${shot.id}: no live Demo Site data`);
		if (shot.after) await shot.after(page);
		const png = join(OUT, `${shot.id}-${theme}.png`);
		await page.screenshot({
			path: png,
			clip: { x: 0, y: shot.top ?? 0, width: 1440, height: shot.height }
		});
		const webp = join(OUT, `${shot.id}-${theme}.webp`);
		const r = spawnSync('cwebp', ['-quiet', '-q', '78', '-m', '6', png, '-o', webp]);
		if (r.status === 0) unlinkSync(png);
		else console.warn(`cwebp missing or failed for ${shot.id}; PNG kept`);
		const size = r.status === 0 ? spawnSync('stat', ['-f', '%z', webp]).stdout : '';
		total += Number(size) || 0;
		console.log(
			`${shot.id} ${theme}: ${r.status === 0 ? `${Math.round(Number(size) / 1024)} KB` : 'png'}`
		);
		await page.waitForTimeout(1500);
	}
}
console.log(`total ${Math.round(total / 1024)} KB`);
await browser.close();
