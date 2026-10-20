import { afterEach, describe, expect, it } from 'vitest';
import { i18n, releaseViewLocale, setLocale, useLocaleForView } from '$lib/i18n';
import {
	alternates,
	isLocalized,
	localHref,
	localizedPath,
	siteLink,
	splitLang,
	urlLocale
} from './lang';

afterEach(() => {
	releaseViewLocale();
	setLocale('en');
});

describe('splitLang / urlLocale', () => {
	it.each([
		['/', 'en', '/', 'en'],
		['/pricing', 'en', '/pricing', 'en'],
		['/de', 'de', '/', 'de'],
		['/de/', 'de', '/', 'de'],
		['/de/pricing', 'de', '/pricing', 'de'],
		['/de/bots/gptbot', 'de', '/bots/gptbot', 'de'],
		['/de/docs/getting-started', 'de', '/docs/getting-started', 'de'],
		// pages without a German twin follow the UI language
		['/legal/terms', 'en', '/legal/terms', null],
		['/status', 'en', '/status', null],
		['/r/tok', 'en', '/r/tok', null],
		['/overview', 'en', '/overview', null],
		['/bots', 'en', '/bots', null],
		['/de/legal/terms', 'de', '/legal/terms', null],
		['/dex', 'en', '/dex', null]
	])('%s', (pathname, lang, path, fixed) => {
		expect(splitLang(pathname)).toEqual({ lang, path });
		expect(urlLocale(pathname)).toBe(fixed);
	});

	it('knows the localized sections', () => {
		for (const p of [
			'/',
			'/crawlers',
			'/bots/gptbot',
			'/radar',
			'/gdpr',
			'/docs',
			'/resources/x'
		]) {
			expect([p, isLocalized(p)]).toEqual([p, true]);
		}
		for (const p of ['/bots', '/legal/imprint', '/status', '/overview', '/pricingx']) {
			expect([p, isLocalized(p)]).toEqual([p, false]);
		}
	});
});

describe('localizedPath', () => {
	it.each([
		['/', 'de', '/de'],
		['/#how', 'de', '/de#how'],
		['/pricing#faq', 'de', '/de/pricing#faq'],
		['/radar?d=example.com', 'de', '/de/radar?d=example.com'],
		['/docs/getting-started', 'de', '/de/docs/getting-started'],
		['/de/docs/nextjs#install', 'en', '/docs/nextjs#install'],
		['/de', 'en', '/'],
		['/pricing', 'en', '/pricing'],
		['/legal/terms', 'de', '/legal/terms'],
		['/status', 'de', '/status'],
		['/overview', 'de', '/overview'],
		['#waitlist', 'de', '#waitlist'],
		['https://example.com/docs', 'de', 'https://example.com/docs'],
		['//evil.example/docs', 'de', '//evil.example/docs'],
		['mailto:hi@example.com', 'de', 'mailto:hi@example.com']
	] as const)('%s in %s → %s', (href, lang, out) => {
		expect(localizedPath(href, lang)).toBe(out);
	});

	it('gives both URLs of a page', () => {
		expect(alternates('/de/bots/gptbot')).toEqual({ en: '/bots/gptbot', de: '/de/bots/gptbot' });
		expect(alternates('/')).toEqual({ en: '/', de: '/de' });
	});
});

describe('localHref / siteLink', () => {
	it('follows the current language', () => {
		expect(localHref('/docs')).toBe('/docs');
		useLocaleForView('de');
		expect(localHref('/docs')).toBe('/de/docs');
		expect(localHref('/legal/privacy')).toBe('/legal/privacy');
		expect(siteLink('/pricing')).toBe('/de/pricing');
	});
});

describe('the language a URL fixes', () => {
	it('wins over a stored choice until the page is left', () => {
		setLocale('en');
		useLocaleForView('de');
		expect(i18n.locale).toBe('de');
		// e.g. the account's language applied by /auth/me on a /de page: stored, not shown
		setLocale('en');
		expect(i18n.locale).toBe('de');
		releaseViewLocale();
		expect(i18n.locale).toBe('en');
	});
});
