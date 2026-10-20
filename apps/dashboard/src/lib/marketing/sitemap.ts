/** The public, indexable pages of the marketing site, for sitemap.xml. */
import { PAGES } from '$lib/docs/content';
import { GUIDES } from '$lib/resources/guides';
import { DIRECTORY_SLUGS } from './directory';
import { hreflangs } from './head';
import { isLocalized, localizedPath } from './lang';
import { SHOW_AGENCIES, absoluteUrl } from './site';

export const STATIC_PATHS = [
	'/',
	'/pricing',
	'/radar',
	'/crawlers',
	...(SHOW_AGENCIES ? ['/agencies'] : []),
	'/gdpr',
	'/resources',
	'/docs',
	'/status',
	'/legal/imprint',
	'/legal/terms',
	'/legal/privacy'
];

export function sitemapPaths(): string[] {
	return [
		...STATIC_PATHS,
		...DIRECTORY_SLUGS.map((s) => `/bots/${s}`),
		...GUIDES.map((g) => `/resources/${g.slug}`),
		...PAGES.map((p) => `/docs/${p.slug}`)
	];
}

/** Every sitemap URL: each localized page in both languages, the rest once. */
export function sitemapUrls(paths: string[] = sitemapPaths()): string[] {
	return paths.flatMap((p) =>
		isLocalized(p) ? [localizedPath(p, 'en'), localizedPath(p, 'de')] : [p]
	);
}

const esc = (s: string) =>
	s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function entry(path: string, alternateOf: string | null): string {
	const loc = `    <loc>${esc(absoluteUrl(path))}</loc>`;
	if (!alternateOf) return `  <url>\n${loc}\n  </url>`;
	const links = hreflangs(alternateOf).map(
		(a) => `    <xhtml:link rel="alternate" hreflang="${a.hreflang}" href="${esc(a.href)}"/>`
	);
	return `  <url>\n${[loc, ...links].join('\n')}\n  </url>`;
}

/**
 * The sitemap: a localized page is listed under both URLs, each with the
 * en/de/x-default alternates (Google's hreflang-in-sitemap format).
 */
export function sitemapXml(paths: string[] = sitemapPaths()): string {
	const urls = paths.flatMap((p) =>
		isLocalized(p)
			? [entry(localizedPath(p, 'en'), p), entry(localizedPath(p, 'de'), p)]
			: [entry(p, null)]
	);
	return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n${urls.join('\n')}\n</urlset>\n`;
}
