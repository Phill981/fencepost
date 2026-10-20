/**
 * The public origin of the marketing site, for canonical links, OpenGraph
 * tags and the sitemap of the prerendered pages. Taken from `PUBLIC_SITE_URL`
 * at build time (prerendering has no `$env/dynamic/public`, see
 * vite.config.ts), else the production domain.
 */
export const DEFAULT_SITE_ORIGIN = 'https://fencepost.dev';

export function siteOrigin(raw: string | undefined): string {
	try {
		const url = new URL(raw ?? '');
		if (url.protocol === 'https:' || url.protocol === 'http:') return url.origin;
	} catch {
		/* unset or not a URL */
	}
	return DEFAULT_SITE_ORIGIN;
}

export const SITE_ORIGIN = siteOrigin(__FP_BUILD_HOSTS__.site);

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
