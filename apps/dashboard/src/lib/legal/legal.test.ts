import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { THEME_KEY } from '$lib/theme.svelte';
import { SITE_STORAGE_KEY } from '$lib/api/site';
import { ONBOARDING_STORAGE_KEY } from '$lib/onboarding/wizard';
import {
	COMPANY,
	LEGAL_PAGES,
	TEMPLATE_NOTICE,
	isPlaceholder,
	legalPage,
	parseLang
} from './index';
import { DEVICE_STORAGE } from './privacy';
import { TERMS_FACTS } from './terms';

const repo = resolve(__dirname, '../../../../..');
const read = (path: string) => readFileSync(resolve(repo, path), 'utf8');
const text = (slug: 'imprint' | 'terms' | 'privacy', lang: 'de' | 'en') =>
	JSON.stringify(legalPage(slug).docs[lang]);

describe('legal pages', () => {
	it('has imprint, terms and privacy in German and English with matching anchors', () => {
		expect(LEGAL_PAGES.map((p) => p.slug)).toEqual(['imprint', 'terms', 'privacy']);
		for (const page of LEGAL_PAGES) {
			const ids = (l: 'de' | 'en') => page.docs[l].sections.map((s) => s.id);
			expect(ids('de')).toEqual(ids('en'));
			expect(new Set(ids('de')).size).toBe(ids('de').length);
			expect(page.sources.length).toBeGreaterThan(0);
			for (const src of page.sources) expect(src.href).toMatch(/^https:\/\//);
		}
	});

	it('carries the template / not-legal-advice notice in both languages', () => {
		expect(TEMPLATE_NOTICE.de).toContain('keine Rechtsberatung');
		expect(TEMPLATE_NOTICE.de).toContain('österreichischen Rechtsanwalt');
		expect(TEMPLATE_NOTICE.en).toContain('not legal advice');
		expect(TEMPLATE_NOTICE.en).toContain('Austrian lawyer');
	});

	it('fills the Impressum from the one company object, placeholders still visible', () => {
		const de = text('imprint', 'de');
		for (const key of [
			'name',
			'legalForm',
			'street',
			'email',
			'phone',
			'registerNumber',
			'registerCourt',
			'vatId',
			'businessPurpose',
			'supervisoryAuthority',
			'chamber',
			'professionalRules'
		] as const) {
			expect(de).toContain(COMPANY[key]);
			expect(isPlaceholder(COMPANY[key])).toBe(true);
		}
		expect(de).toContain('§ 5 E-Commerce-Gesetz');
		expect(de).toContain('§ 14 Unternehmensgesetzbuch');
		expect(de).toContain('§ 25 Abs. 5 MedienG');
	});

	it('says the ODR platform is gone instead of linking to it', () => {
		for (const lang of ['de', 'en'] as const) {
			const t = text('imprint', lang);
			expect(t).toContain('2024/3228');
			expect(t).toMatch(/20\. Juli 2025|20 July 2025/);
			expect(t).not.toContain('ec.europa.eu/odr');
		}
	});

	it('terms match the billing behaviour in the control plane', () => {
		const config = read('apps/control/src/fencepost_control/config.py');
		expect(config).toContain(`trial_days: int = ${TERMS_FACTS.trialDays}`);
		expect(config).toContain(`grace_days: int = ${TERMS_FACTS.graceDays}`);
		const plans = read('apps/control/src/fencepost_control/services/plans.py');
		expect(plans).toContain('OVERAGE_CENTS_PER_1M = 1_200');
		expect(TERMS_FACTS.overageEur).toBe(12);
		expect(plans).toContain(`PAY_PER_CRAWL_COMMISSION_PCT = ${TERMS_FACTS.commissionPct}`);
		expect(plans).toContain(`TRIAL_PLAN = "${TERMS_FACTS.trialPlan.toLowerCase()}"`);
		const jobs = read('apps/control/src/fencepost_control/services/jobs.py');
		expect(jobs).toContain(`GRACE_DAYS = ${TERMS_FACTS.graceDays}`);
		const de = text('terms', 'de');
		expect(de).toContain(`Nachfrist von ${TERMS_FACTS.graceDays} Tagen`);
		expect(de).toContain('fail-open');
		expect(de).toContain('docs/legal/dpa-template.md');
		expect(de).toContain('österreichisches Recht');
		expect(de).toContain(COMPANY.venue);
		expect(text('terms', 'en')).toContain(`grace period of ${TERMS_FACTS.graceDays} days`);
		for (const lang of ['de', 'en'] as const) {
			const body = text('terms', lang);
			expect(body).toContain(`${TERMS_FACTS.commissionPct} %`);
			expect(body).toContain(lang === 'de' ? '1.000.000' : '1,000,000');
			expect(body).toMatch(/Agency\*\* (ab |from )?(€399|399 €)/);
			expect(body).not.toMatch(/Scale|100[.,]000/);
		}
	});

	it('privacy policy lists exactly the storage the product uses', () => {
		const config = read('apps/control/src/fencepost_control/config.py');
		expect(config).toContain(`session_cookie: str = "${DEVICE_STORAGE.sessionCookie}"`);
		expect(config).toContain(`session_max_age: int = 60 * 60 * 24 * ${DEVICE_STORAGE.sessionDays}`);
		expect(config).toContain(`magic_link_max_age: int = 60 * ${DEVICE_STORAGE.magicLinkMinutes}`);
		expect(config).toContain(
			`mfa_challenge_max_age: int = 60 * ${DEVICE_STORAGE.mfaCookieMinutes}`
		);
		expect(config).toContain(`return f"__Host-{self.session_cookie}" if self.secure_cookies`);
		expect(DEVICE_STORAGE.sessionCookieProd).toBe(`__Host-${DEVICE_STORAGE.sessionCookie}`);
		expect(config).toContain(
			`"${DEVICE_STORAGE.csrfCookieProd}" if self.secure_cookies else "${DEVICE_STORAGE.csrfCookie}"`
		);
		expect(config).toContain(
			`"__Host-${DEVICE_STORAGE.mfaCookie}" if self.secure_cookies else "${DEVICE_STORAGE.mfaCookie}"`
		);
		expect(DEVICE_STORAGE.theme).toBe(THEME_KEY);
		expect(DEVICE_STORAGE.site).toBe(SITE_STORAGE_KEY);
		expect(DEVICE_STORAGE.onboarding).toBe(ONBOARDING_STORAGE_KEY);
		const auth = read('apps/control/src/fencepost_control/api/auth.py');
		expect(auth).toContain(`NEXT_COOKIE = "${DEVICE_STORAGE.nextCookie}"`);
		expect(auth).toContain(`max_age=${DEVICE_STORAGE.nextCookieMinutes * 60}`);
		const flags = read('apps/dashboard/src/lib/flags.svelte.ts');
		expect(flags).toContain(`'${DEVICE_STORAGE.flags}'`);
		expect(flags).toContain(`'${DEVICE_STORAGE.flagDefs}'`);
		expect(read('apps/dashboard/src/lib/api/savedFilters.ts')).toContain(
			`'${DEVICE_STORAGE.savedViews}'`
		);
		for (const lang of ['de', 'en'] as const) {
			const t = text('privacy', lang);
			for (const name of Object.values(DEVICE_STORAGE)) expect(t).toContain(String(name));
			expect(t).toContain('§ 165');
			expect(t).toContain('Barichgasse 40–42');
			expect(t).toContain('Art. 77');
		}
	});

	it('no third-party trackers or remote fonts in the app shell', () => {
		const shell = read('apps/dashboard/src/app.html') + read('apps/dashboard/src/app.css');
		expect(shell).not.toMatch(/googletagmanager|google-analytics|plausible\.io|fonts\.googleapis/);
	});

	it('the marketing footer links every legal page', () => {
		const layout = read('apps/dashboard/src/routes/(marketing)/+layout.svelte');
		for (const p of LEGAL_PAGES) expect(layout).toContain(`href={localHref('/legal/${p.slug}')}`);
	});

	it('defaults to German', () => {
		expect(parseLang(null)).toBe('de');
		expect(parseLang('fr')).toBe('de');
		expect(parseLang('en')).toBe('en');
	});
});
