/**
 * Which host a path belongs on when the website and the product are served
 * from two origins (`PUBLIC_SITE_URL`, e.g. https://fencepost.dev, and
 * `PUBLIC_APP_URL`, e.g. https://app.fencepost.dev). Pure: no env, no DOM.
 *
 * - `app`: the (app) group, the (auth) group, /invite and /fake-stripe
 * - `site`: the (marketing) group (landing, docs, pricing, legal, status,
 *   radar, the bot directory, guides, public reports /r/*) and the sitemap
 * - `any`: everything else (unknown paths render the 404 where they are)
 *
 * `/bots` is the product's Bots screen while `/bots/<slug>` is a directory
 * page, so it is matched exactly. `hosts.test.ts` checks this list against
 * the route folders, so a new screen cannot be forgotten here.
 */
export type Area = 'app' | 'site' | 'any';

export const ROUTE_RULES = {
	appExact: ['/bots'],
	app: [
		'/overview',
		'/traffic',
		'/policies',
		'/install',
		'/alerts',
		'/billing',
		'/settings',
		'/blocked',
		'/flagged',
		'/monetize',
		'/portfolio',
		'/visibility',
		'/analytics-check',
		'/login',
		'/signup',
		'/onboarding',
		'/invite',
		'/unsubscribe',
		'/fake-stripe'
	],
	siteExact: ['/', '/sitemap.xml'],
	site: [
		'/agencies',
		'/bots',
		'/crawlers',
		'/docs',
		'/gdpr',
		'/legal',
		'/pricing',
		'/r',
		'/radar',
		'/resources',
		'/status'
	]
} as const;

/** Where the app host's bare origin leads (the landing page lives on the site). */
export const APP_HOME = '/overview';

function under(path: string, sections: readonly string[]): boolean {
	return sections.some((s) => path === s || path.startsWith(s + '/'));
}

export function routeArea(pathname: string): Area {
	const path = pathname.replace(/\/+$/, '') || '/';
	if ((ROUTE_RULES.appExact as readonly string[]).includes(path) || under(path, ROUTE_RULES.app)) {
		return 'app';
	}
	if (
		(ROUTE_RULES.siteExact as readonly string[]).includes(path) ||
		under(path, ROUTE_RULES.site)
	) {
		return 'site';
	}
	return 'any';
}
