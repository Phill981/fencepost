import { readdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { Api, uniqueEmail } from '../support/api';
import { CONTROL, DASHBOARD, REPO } from '../support/env';
import { inLang } from '../support/lang';
import { findLeaks, type Lang } from '../support/leaks';
import { emailsContaining, linkFromEmail } from '../support/outbox';

/**
 * Language leak sweep: every route in German must show no English and no
 * untranslated catalogue key, and every route in English no German
 * (support/leaks.ts has the word lists and what is skipped). Product screens
 * run signed in against the real control plane, so server-sent texts
 * (errors, alert kinds, benchmark reasons) are part of the check.
 */

const DOCS = readdirSync(join(REPO, 'apps/dashboard/src/lib/docs/pages'))
	.filter((f) => f.endsWith('.ts'))
	.map((f) => `/docs/${f.replace(/\.ts$/, '')}`);

const PUBLIC = [
	'/',
	'/pricing',
	'/crawlers',
	'/agencies',
	'/bots/gptbot',
	'/bots/chatgpt-user',
	'/radar',
	'/gdpr',
	'/resources',
	'/resources/verify-ai-crawlers',
	'/resources/robots-txt-is-a-request',
	'/resources/bot-free-analytics',
	'/status',
	'/docs',
	...DOCS,
	'/legal/imprint',
	'/legal/terms',
	'/legal/privacy',
	'/login',
	'/signup',
	'/login/verify?token=not-a-real-token',
	'/unsubscribe?token=not-a-real-token'
];

const APP = [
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

const LANGS: Lang[] = ['en', 'de'];

async function prepare(page: Page, lang: Lang) {
	await page.addInitScript((lo) => localStorage.setItem('fencepost-locale', lo), lang);
	await page.emulateMedia({ reducedMotion: 'reduce' });
}

async function sweep(page: Page, path: string, lang: Lang) {
	// The website pages with a German URL are swept under /de/… in German.
	await page.goto(inLang(path, lang));
	await page.waitForLoadState('networkidle');
	await page.waitForTimeout(250);
	await expect(page.locator('html')).toHaveAttribute('lang', lang);
	const leaks = await findLeaks(page, lang);
	expect.soft(leaks, `${path} (${lang})`).toEqual([]);
}

for (const lang of LANGS) {
	test.describe(`language ${lang}`, () => {
		test('public pages', async ({ page }) => {
			test.setTimeout(240_000);
			await prepare(page, lang);
			for (const path of PUBLIC) await test.step(path, () => sweep(page, path, lang));
		});

		test('sign-up step 2 (signed in, no company yet)', async ({ page }) => {
			await prepare(page, lang);
			const api = new Api(page.request);
			await api.verify(await api.signupLink(uniqueEmail('i18n-company')));
			await sweep(page, '/signup/company', lang);
		});

		test('product screens (signed in)', async ({ page }) => {
			test.setTimeout(240_000);
			await prepare(page, lang);
			await new Api(page.request).account('i18n');
			for (const path of APP) await test.step(path, () => sweep(page, path, lang));
		});
	});
}

test('a German URL is German whatever language is stored, and the other way round', async ({
	page
}) => {
	test.setTimeout(120_000);
	await prepare(page, 'en');
	for (const path of [
		'/',
		'/pricing',
		'/bots/gptbot',
		'/resources/bot-free-analytics',
		'/docs/nextjs'
	]) {
		await test.step(`${inLang(path, 'de')} with English stored`, () =>
			sweep(page, inLang(path, 'de'), 'de'));
	}
	await page.addInitScript(() => localStorage.setItem('fencepost-locale', 'de'));
	for (const path of ['/', '/crawlers', '/docs/getting-started']) {
		await test.step(`${path} with German stored`, async () => {
			await page.goto(path);
			await page.waitForLoadState('networkidle');
			await expect(page.locator('html')).toHaveAttribute('lang', 'en');
			// Only a suggestion, never a redirect.
			await expect(page).toHaveURL(new RegExp(`${path.replace(/\//g, '\\/')}$`));
			const hint = page.getByRole('complementary', { name: 'Sprachvorschlag' });
			await expect(hint.getByRole('link', { name: /Auf Deutsch lesen/ })).toHaveAttribute(
				'href',
				inLang(path, 'de')
			);
			const leaks = await findLeaks(page, 'en');
			expect.soft(leaks, `${path} (en, German stored)`).toEqual([]);
		});
	}
});

test('invite, public report, FakeStripe checkout and portal in both languages', async ({
	browser
}) => {
	test.setTimeout(180_000);
	const owner = await browser.newContext();
	const api = new Api(owner.request);
	const { site } = await api.account('i18n-flows');
	const invitee = uniqueEmail('i18n-invitee');
	await api.send('POST', `/api/v1/org/invites?site=${site.id}`, { email: invitee, role: 'member' });
	const invite = await linkFromEmail([invitee], /\/invite\/[A-Za-z0-9_-]+/);
	const share = await api.send<{ token?: string; url?: string }>(
		'POST',
		`/api/v1/sites/${site.id}/report-share`,
		{ range: '7d', showName: true }
	);
	const report = share.url ? new URL(share.url).pathname : `/r/${share.token}`;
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
			name: 'I18n',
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
	for (const lang of LANGS) {
		const ctx = await browser.newContext({ baseURL: DASHBOARD });
		const page = await ctx.newPage();
		await prepare(page, lang);
		for (const path of paths) await test.step(`${path} · ${lang}`, () => sweep(page, path, lang));
		await ctx.close();
	}
});

test('refusals keep the English detail and add a code for the dashboard', async ({ page }) => {
	const { site } = await new Api(page.request).account('i18n-errors');
	const res = await page.request.get(`${CONTROL}/api/v1/alerts/events?site=${site.id}&kind=nope`);
	expect(res.status()).toBe(422);
	expect(await res.json()).toMatchObject({
		detail: "Unknown alert kind 'nope'",
		code: 'unknown_alert_kind',
		params: { kind: 'nope' }
	});
});

test('the language choice is kept on the account and wins at the next sign-in', async ({
	browser
}) => {
	const ctx = await browser.newContext();
	const page = await ctx.newPage();
	const api = new Api(page.request);
	const { email } = await api.account('i18n-choice');
	await page.goto('/overview');
	await page.getByRole('button', { name: new RegExp(email) }).click();
	await page.getByRole('menuitemradio', { name: 'Deutsch' }).click();
	await expect(page.locator('html')).toHaveAttribute('lang', 'de');
	await expect.poll(async () => (await api.me()).locale).toBe('de');
	await ctx.close();

	// A fresh browser (English, nothing stored) signs in: the account's German wins.
	const fresh = await browser.newContext();
	const second = await fresh.newPage();
	const again = new Api(second.request);
	await again.verify(await again.loginLink(email));
	await second.goto('/overview');
	await expect(second.locator('html')).toHaveAttribute('lang', 'de');
	await expect(second.getByRole('heading', { name: 'Übersicht', level: 1 })).toBeVisible();
	await fresh.close();

	// Every email to that user is German now, whatever language the request came in.
	const anon = await browser.newContext();
	await new Api(anon.request).send('POST', '/auth/magic-link', { email, locale: 'en' });
	await anon.close();
	await expect
		.poll(() => emailsContaining([email, 'Bei Fencepost anmelden']).length)
		.toBeGreaterThan(0);
	const mail = emailsContaining([email, 'Bei Fencepost anmelden']).at(-1)!;
	expect(mail).toContain('<html lang="de"');
	expect(mail).toContain('Impressum');
});
