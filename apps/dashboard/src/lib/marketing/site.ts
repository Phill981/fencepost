/**
 * The public origin of the marketing site, for canonical links, OpenGraph
 * tags and the sitemap of the prerendered pages. A constant rather than
 * `$env/dynamic/public` because those pages are rendered at build time, where
 * dynamic env is not available; change it here when the domain changes.
 */
export const SITE_ORIGIN = 'https://fencepost.dev';

/**
 * The agency channel (/agencies page, its nav and footer links, the agency
 * pitch on the landing page and in the guides). Built and tested, but not
 * public yet: flip to `true` to put it on the site. The Agency plan on the
 * pricing page is independent of this switch.
 */
export const SHOW_AGENCIES = false;

export function absoluteUrl(path: string): string {
	return `${SITE_ORIGIN}${path.startsWith('/') ? path : `/${path}`}`;
}
