// Ad-hoc screenshots for reviewing the German UI (not part of CI):
//   node a11y/shoot.mjs <baseUrl> <outDir> <width> <theme> <locale> <route>...
import { chromium } from '@playwright/test';

const [base, out, width, theme, locale, ...routes] = process.argv.slice(2);
const browser = await chromium.launch();
const ctx = await browser.newContext({
	viewport: { width: Number(width), height: 900 },
	colorScheme: theme,
	reducedMotion: 'reduce'
});
await ctx.addInitScript(
	([th, lo]) => {
		localStorage.setItem('fencepost-theme', th);
		localStorage.setItem('fencepost-locale', lo);
	},
	[theme, locale]
);
const page = await ctx.newPage();
for (const r of routes) {
	await page.goto(base + r);
	await page.waitForLoadState('networkidle');
	await page.waitForTimeout(400);
	const name = (r.replace(/[^a-z0-9]+/gi, '_') || 'home') + `-${theme}-${locale}-${width}.png`;
	await page.screenshot({ path: `${out}/${name}`, fullPage: true });
	// Horizontal overflow check: anything wider than the viewport.
	const over = await page.evaluate(() => {
		const w = document.documentElement.clientWidth;
		const bad = [];
		for (const el of document.querySelectorAll('body *')) {
			const r = el.getBoundingClientRect();
			if (r.right > w + 1 && r.width > 0 && getComputedStyle(el).position !== 'fixed') {
				bad.push(
					`${el.tagName.toLowerCase()}.${[...el.classList].join('.')} ${Math.round(r.right)}`
				);
			}
		}
		return { scroll: document.documentElement.scrollWidth > w, bad: bad.slice(0, 8) };
	});
	console.log(name, over.scroll ? 'OVERFLOW' : 'ok', over.bad.join(' | '));
}
await browser.close();
