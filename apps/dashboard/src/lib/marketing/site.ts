/**
 * The public origin of the marketing site, for canonical links, OpenGraph
 * tags and the sitemap of the prerendered pages. A constant rather than
 * `$env/dynamic/public` because those pages are rendered at build time, where
 * dynamic env is not available; change it here when the domain changes.
 */
export const SITE_ORIGIN = 'https://fencepost.dev';

export function absoluteUrl(path: string): string {
	return `${SITE_ORIGIN}${path.startsWith('/') ? path : `/${path}`}`;
}
