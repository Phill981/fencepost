/**
 * The website's language URLs, as apps/dashboard/src/lib/marketing/lang.ts
 * has them: the localized pages exist in English unprefixed and in German
 * under /de; legal, status, reports and the product keep one URL.
 */
const LOCALIZED = /^\/(?:$|[?#]|pricing|crawlers|agencies|bots\/|radar|gdpr|resources|docs)/;

export function inLang(path: string, lang: 'en' | 'de'): string {
	if (lang === 'en' || !LOCALIZED.test(path)) return path;
	return path === '/'
		? '/de'
		: path.startsWith('/?') || path.startsWith('/#')
			? `/de${path.slice(1)}`
			: `/de${path}`;
}
