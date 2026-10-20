/**
 * Language URLs of the marketing site. Every localized page exists twice:
 * English unprefixed (`/pricing`) and German under `/de` (`/de/pricing`), both
 * prerendered in their language. On these pages the URL decides the language;
 * a stored choice or the browser language only earns a suggestion banner.
 * Legal pages, the status page and public reports (/r/*) keep one URL and
 * follow the UI language. Pure apart from `localHref`/`siteLink`, which read
 * the current locale.
 */
import { siteHref } from '$lib/hosts';
import { i18n, type Locale } from '$lib/i18n';

/** Sections that have a German twin (the routes under `(marketing)/[[lang=lang]]`). */
export const LOCALIZED_SECTIONS = [
	'/agencies',
	'/bots',
	'/crawlers',
	'/docs',
	'/gdpr',
	'/pricing',
	'/radar',
	'/resources'
] as const;

/** The prefix of each language; English has none. */
export const LANG_PREFIX: Record<Locale, string> = { en: '', de: '/de' };

/** Prerender entries of a static localized page: the English and the German URL. */
export const LANG_ENTRIES = [{ lang: '' }, { lang: 'de' }];

/** `/de/pricing` → { de, '/pricing' }; `/de` → { de, '/' }; anything else is English. */
export function splitLang(pathname: string): { lang: Locale; path: string } {
	if (pathname === '/de' || pathname === '/de/') return { lang: 'de', path: '/' };
	if (pathname.startsWith('/de/')) return { lang: 'de', path: pathname.slice(3) };
	return { lang: 'en', path: pathname };
}

/** Whether an unprefixed path (no query or hash) has a German twin. */
export function isLocalized(path: string): boolean {
	const p = path.replace(/\/+$/, '') || '/';
	if (p === '/') return true;
	// `/bots` alone is the product's Bots screen; `/bots/<slug>` is the directory.
	if (p === '/bots') return false;
	return LOCALIZED_SECTIONS.some((s) => p === s || p.startsWith(s + '/'));
}

/**
 * The language a pathname shows when the URL decides it: `de` under /de,
 * `en` for an unprefixed localized page, null for every other page (the
 * product, legal, status, reports), which follow the UI language.
 */
export function urlLocale(pathname: string): Locale | null {
	const { lang, path } = splitLang(pathname);
	if (lang === 'de') return isLocalized(path) ? 'de' : null;
	return isLocalized(path) ? 'en' : null;
}

/**
 * A site path (query and hash allowed) in a language: `/pricing#faq` →
 * `/de/pricing#faq`, `/#how` → `/de#how`. Paths without a German twin and
 * anything not starting with a single `/` come back unchanged; an already
 * prefixed path is moved to the requested language.
 */
export function localizedPath(href: string, lang: Locale): string {
	if (!href.startsWith('/') || href.startsWith('//')) return href;
	const cut = href.search(/[?#]/);
	const pathname = cut < 0 ? href : href.slice(0, cut);
	const rest = cut < 0 ? '' : href.slice(cut);
	const { path } = splitLang(pathname);
	if (!isLocalized(path)) return href;
	const prefix = LANG_PREFIX[lang];
	if (!prefix) return path + rest;
	return (path === '/' ? prefix : prefix + path) + rest;
}

/** An internal marketing/docs/guide link in the current language. */
export function localHref(href: string): string {
	return localizedPath(href, i18n.locale);
}

/** `siteHref` in the current language, for links from the product to the website. */
export function siteLink(path: string): string {
	return siteHref(localizedPath(path, i18n.locale));
}

/** The same page in each language (for hreflang and the language switch). */
export function alternates(pathname: string): Record<Locale, string> {
	const { path } = splitLang(pathname);
	return { en: localizedPath(path, 'en'), de: localizedPath(path, 'de') };
}
