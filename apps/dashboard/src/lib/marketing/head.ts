/** The language-dependent head links of a marketing page (SeoHead, sitemap). Pure. */
import type { Locale } from '$lib/i18n';
import { localizedPath } from './lang';
import { ogImageUrl } from './og';
import { absoluteUrl } from './site';

export interface HeadLinks {
	canonical: string;
	/** en, de and x-default (= English), absolute. */
	alternates: { hreflang: 'en' | 'de' | 'x-default'; href: string }[];
	ogLocale: string;
	ogLocaleAlternate: string;
	image: string;
}

const OG_LOCALE: Record<Locale, string> = { en: 'en_GB', de: 'de_AT' };

/** Absolute en/de/x-default URLs of an unprefixed page path. */
export function hreflangs(path: string): HeadLinks['alternates'] {
	const en = absoluteUrl(localizedPath(path, 'en'));
	return [
		{ hreflang: 'en', href: en },
		{ hreflang: 'de', href: absoluteUrl(localizedPath(path, 'de')) },
		{ hreflang: 'x-default', href: en }
	];
}

export function headLinks(path: string, lang: Locale): HeadLinks {
	return {
		canonical: absoluteUrl(localizedPath(path, lang)),
		alternates: hreflangs(path),
		ogLocale: OG_LOCALE[lang],
		ogLocaleAlternate: OG_LOCALE[lang === 'de' ? 'en' : 'de'],
		image: ogImageUrl(path, lang)
	};
}
