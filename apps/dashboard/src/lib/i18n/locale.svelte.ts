/**
 * Current UI language. Order of precedence: an explicit choice stored in
 * localStorage, then the browser's languages, then English. The same key is
 * read by the pre-paint script in app.html so <html lang> is right before the
 * first render. Every storage access is guarded: private windows and blocked
 * site data must still render.
 */

export type Locale = 'en' | 'de';

export const LOCALES: Locale[] = ['en', 'de'];
export const LOCALE_KEY = 'fencepost-locale';

/** BCP 47 tags handed to Intl. Plain `de` (12.345,6 · 5. Jan. 2026) reads
 *  naturally across DACH; CLDR's de-AT groups thousands with spaces. */
export const INTL_TAG: Record<Locale, string> = { en: 'en-GB', de: 'de' };

/** Each language's own name, shown in the switch whatever the current locale. */
export const LOCALE_NAME: Record<Locale, string> = { en: 'English', de: 'Deutsch' };

export function isLocale(v: unknown): v is Locale {
	return v === 'en' || v === 'de';
}

/** Pure detection: stored choice > first supported browser language > en. */
export function detectLocale(stored: string | null, languages: readonly string[]): Locale {
	if (isLocale(stored)) return stored;
	for (const tag of languages) {
		const base = tag.toLowerCase().split('-')[0];
		if (isLocale(base)) return base;
	}
	return 'en';
}

function readStored(): string | null {
	try {
		return typeof localStorage !== 'undefined' ? localStorage.getItem(LOCALE_KEY) : null;
	} catch {
		return null;
	}
}

function browserLanguages(): readonly string[] {
	// Node (vitest) also has a navigator; only a real browser page counts.
	if (typeof window === 'undefined' || typeof navigator === 'undefined') return [];
	return navigator.languages?.length ? navigator.languages : [navigator.language];
}

function applyLang(l: Locale) {
	if (typeof document !== 'undefined') document.documentElement.lang = l;
}

export const i18n = $state<{ locale: Locale }>({
	locale: detectLocale(readStored(), browserLanguages())
});
applyLang(i18n.locale);

/** The language the visitor would get without a URL deciding it. */
export function preferredLocale(): Locale {
	return detectLocale(readStored(), browserLanguages());
}

// A language fixed by the page itself: the URL of a localized marketing page
// (/de/…) or a `?lang=` link. While it holds, a stored choice does not change
// what is shown.
let pinned: Locale | null = null;

export function pinnedLocale(): Locale | null {
	return pinned;
}

/** Store a choice. It shows at once unless the page has fixed its language. */
export function setLocale(l: Locale) {
	try {
		localStorage.setItem(LOCALE_KEY, l);
	} catch {
		/* storage unavailable: the choice lasts for this page view only */
	}
	if (pinned) return;
	i18n.locale = l;
	applyLang(l);
}

/** Show `l` for this page (a localized URL, a `?lang=` link), nothing stored. */
export function useLocaleForView(l: Locale) {
	pinned = l;
	i18n.locale = l;
	applyLang(l);
}

/** Leave a page that fixed its language: back to the stored or browser one. */
export function releaseViewLocale() {
	if (!pinned) return;
	pinned = null;
	i18n.locale = preferredLocale();
	applyLang(i18n.locale);
}

export function intlTag(): string {
	return INTL_TAG[i18n.locale];
}
