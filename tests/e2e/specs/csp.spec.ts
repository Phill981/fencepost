/**
 * Content Security Policy: every built page carries a script policy (a meta
 * tag with the hashes of its inline scripts, apps/dashboard/src/lib/csp.ts).
 * Key pages on all three hosts must load without a single
 * `securitypolicyviolation`. Runs in each project (playwright.config.ts):
 * chromium (one host), split (website + app host), admin (admin host).
 */
import { expect, test, type Page } from '@playwright/test';
import { Api } from '../support/api';
import {
	ADMIN_CONTROL_LOCAL,
	ADMIN_EMAIL_CSP,
	ADMIN_HOST,
	SPLIT_APP,
	SPLIT_CONTROL_LOCAL,
	SPLIT_SITE
} from '../support/env';
import { totp } from '../support/totp';

declare global {
	interface Window {
		__cspViolations?: string[];
	}
}

/** Records violations from the first byte on, in every page the test opens. */
async function watch(page: Page): Promise<string[]> {
	const console: string[] = [];
	await page.addInitScript(() => {
		window.__cspViolations = [];
		document.addEventListener('securitypolicyviolation', (e) => {
			window.__cspViolations!.push(
				`${e.violatedDirective} blocked ${e.blockedURI || 'inline'} (${e.sourceFile}:${e.lineNumber})`
			);
		});
	});
	page.on('console', (msg) => {
		if (/Content.Security.Policy/i.test(msg.text())) console.push(msg.text());
	});
	return console;
}

async function expectClean(page: Page, url: string, consoleCsp: string[]) {
	await page.goto(url);
	await page.waitForLoadState('networkidle');
	const policy = await page
		.locator('meta[http-equiv="content-security-policy"]')
		.getAttribute('content');
	expect(policy, `${url}: CSP meta`).toMatch(/script-src 'self' 'sha256-/);
	expect(policy).not.toContain("'unsafe-inline' 'sha256");
	const violations = await page.evaluate(() => window.__cspViolations ?? []);
	expect([...violations, ...consoleCsp], `${url}: CSP violations`).toEqual([]);
}

const WEBSITE = [
	'/',
	'/de',
	'/pricing',
	'/de/pricing',
	'/docs',
	'/docs/nextjs',
	'/legal/privacy',
	'/status',
	'/login',
	'/signup'
];
const PRODUCT = [
	'/overview',
	'/traffic?range=7d',
	'/bots',
	'/policies',
	'/install',
	'/settings',
	'/billing',
	'/alerts'
];

test('one host: website, sign-in and product screens', async ({ page }, info) => {
	test.skip(info.project.name !== 'chromium', 'chromium project only');
	test.setTimeout(120_000);
	const consoleCsp = await watch(page);
	for (const path of WEBSITE) await expectClean(page, path, consoleCsp);
	await new Api(page.request).account('csp');
	for (const path of PRODUCT) await expectClean(page, path, consoleCsp);
});

test('two hosts: website on site.test, product on app.site.test', async ({ page }, info) => {
	test.skip(info.project.name !== 'split', 'split project only');
	test.setTimeout(120_000);
	const consoleCsp = await watch(page);
	for (const path of ['/', '/de', '/pricing', '/docs']) {
		await expectClean(page, `${SPLIT_SITE}${path}`, consoleCsp);
	}
	await expectClean(page, `${SPLIT_APP}/login`, consoleCsp);
	const { email } = await new Api(page.request, SPLIT_CONTROL_LOCAL).account('csp-split');
	// The browser's session lives on control.site.test: sign in through the app host.
	await page.goto(`${SPLIT_APP}/login`);
	await page.getByLabel('Work email').fill(email);
	await page.getByRole('button', { name: 'Email me a sign-in link' }).click();
	await page.getByRole('link', { name: 'Open sign-in link' }).click();
	await expect(page).toHaveURL(new RegExp(`^${SPLIT_APP}/`));
	for (const path of ['/overview', '/settings', '/billing']) {
		await expectClean(page, `${SPLIT_APP}${path}`, consoleCsp);
	}
});

test('admin host: sign-in and the panel', async ({ page, request }, info) => {
	test.skip(info.project.name !== 'admin', 'admin project only');
	test.setTimeout(120_000);
	const consoleCsp = await watch(page);
	const api = new Api(request, ADMIN_CONTROL_LOCAL);
	await api.signUp('csp-admin', { email: ADMIN_EMAIL_CSP });
	const { secret } = await api.send<{ secret: string }>('POST', '/auth/mfa/enroll');
	await api.send('POST', '/auth/mfa/activate', { code: totp(secret) });

	await expectClean(page, `${ADMIN_HOST}/admin/login`, consoleCsp);
	await page.getByLabel('Work email').fill(ADMIN_EMAIL_CSP);
	await page.getByRole('button', { name: 'Email me a sign-in link' }).click();
	await page.getByRole('link', { name: 'Open sign-in link' }).click();
	await page.getByLabel('Code').fill(totp(secret, Date.now(), 1));
	await page.getByRole('button', { name: 'Sign in' }).click();
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
	for (const path of ['/admin', '/admin/users', '/admin/legal']) {
		await expectClean(page, `${ADMIN_HOST}${path}`, consoleCsp);
	}
});
