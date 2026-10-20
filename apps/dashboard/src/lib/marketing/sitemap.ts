/** The public, indexable pages of the marketing site, for sitemap.xml. */
import { PAGES } from '$lib/docs/content';
import { GUIDES } from '$lib/resources/guides';
import { DIRECTORY_SLUGS } from './directory';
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

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

export function sitemapXml(paths: string[] = sitemapPaths()): string {
	const urls = paths.map((p) => `  <url><loc>${esc(absoluteUrl(p))}</loc></url>`).join('\n');
	return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`;
}
