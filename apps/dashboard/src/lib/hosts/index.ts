/**
 * Website and product on two hosts. With both `PUBLIC_SITE_URL` and
 * `PUBLIC_APP_URL` set (and different), app routes belong on the app origin
 * and marketing routes on the site origin (`./routes.ts`); with either unset
 * everything stays on the one origin it is served from, exactly as before.
 *
 * Three layers, all fed by the same rules:
 * - `hostGuardScript` — an inline script in every HTML page (hooks.server.ts)
 *   that redirects before first paint, with the values of the build;
 * - `hostRedirect` — the root layout's load and `beforeNavigate`, with the
 *   runtime values (`$env/dynamic/public`, i.e. `/_app/env.js`);
 * - `appHref` / `siteHref` — links that obviously cross, made absolute so the
 *   browser never loads the wrong host first.
 */
import { building } from '$app/environment';
import { env } from '$env/dynamic/public';
import { APP_HOME, ROUTE_RULES, routeArea } from './routes';

export { APP_HOME, routeArea, type Area } from './routes';

export interface Hosts {
	/** Origin of the website (no trailing slash). */
	site: string;
	/** Origin of the product. */
	app: string;
}

function originOf(raw: string | undefined): string | null {
	if (!raw) return null;
	try {
		const url = new URL(raw);
		return url.protocol === 'https:' || url.protocol === 'http:' ? url.origin : null;
	} catch {
		return null;
	}
}

/** Both origins, or null for the single-origin setup. */
export function parseHosts(site: string | undefined, app: string | undefined): Hosts | null {
	const s = originOf(site);
	const a = originOf(app);
	return s && a && s !== a ? { site: s, app: a } : null;
}

/**
 * The configured hosts. Prerendering has no dynamic env, so the build reads
 * the values it was built with (vite.config.ts `__FP_BUILD_HOSTS__`).
 */
export function currentHosts(): Hosts | null {
	if (building) return parseHosts(__FP_BUILD_HOSTS__.site, __FP_BUILD_HOSTS__.app);
	return parseHosts(env.PUBLIC_SITE_URL, env.PUBLIC_APP_URL);
}

/**
 * Where `url` must go instead, or null when it is on the right host. Only
 * acts on the two configured origins (an IP, a preview host or a health check
 * is left alone); the app origin's bare `/` leads to the dashboard.
 */
export function hostRedirect(url: URL, hosts: Hosts | null = currentHosts()): string | null {
	if (!hosts || (url.origin !== hosts.site && url.origin !== hosts.app)) return null;
	const rest = url.search + url.hash;
	const area = routeArea(url.pathname);
	if (area === 'app' && url.origin !== hosts.app) return hosts.app + url.pathname + rest;
	if (area === 'site' && url.origin !== hosts.site) {
		if (url.pathname === '/') return hosts.app + APP_HOME + rest;
		return hosts.site + url.pathname + rest;
	}
	return null;
}

function join(origin: string | undefined, path: string): string {
	if (!origin) return path;
	return origin + (path.startsWith('/') ? path : `/${path}`);
}

/** A product path (`/overview`, `/signup?plan=growth`) as a link from anywhere. */
export function appHref(path: string, hosts: Hosts | null = currentHosts()): string {
	return join(hosts?.app, path);
}

/** A website path (`/docs`, `/pricing`, `/legal/terms`) as a link from anywhere. */
export function siteHref(path: string, hosts: Hosts | null = currentHosts()): string {
	return join(hosts?.site, path);
}

/** Any site-relative path, absolute on the host it belongs to (others unchanged). */
export function hostHref(path: string, hosts: Hosts | null = currentHosts()): string {
	if (!hosts || !path.startsWith('/') || path.startsWith('//')) return path;
	const area = routeArea(path.split(/[?#]/)[0]);
	return area === 'app' ? appHref(path, hosts) : area === 'site' ? siteHref(path, hosts) : path;
}

/**
 * The pre-paint guard as an inline script: the same rules as `hostRedirect`
 * (a test runs both over the same cases), hiding the page and replacing the
 * location before anything renders. Empty without two hosts.
 */
export function hostGuardScript(hosts: Hosts | null = currentHosts()): string {
	if (!hosts) return '';
	const cfg = JSON.stringify({ s: hosts.site, a: hosts.app, h: APP_HOME, r: ROUTE_RULES }).replace(
		/</g,
		'\\u003c'
	);
	return (
		'(function(c){var L=location,o=L.origin;if(o!==c.s&&o!==c.a)return;' +
		"var p=L.pathname.replace(/\\/+$/,'')||'/',r=c.r;" +
		"function u(l){for(var i=0;i<l.length;i++)if(p===l[i]||p.indexOf(l[i]+'/')===0)return 1;return 0}" +
		'var k=r.appExact.indexOf(p)>=0||u(r.app)?1:r.siteExact.indexOf(p)>=0||u(r.site)?2:0,t=null;' +
		'if(k===1&&o!==c.a)t=c.a+L.pathname;' +
		"else if(k===2&&o!==c.s)t=L.pathname==='/'?c.a+c.h:c.s+L.pathname;" +
		"if(t){document.documentElement.style.visibility='hidden';L.replace(t+L.search+L.hash)}" +
		`})(${cfg})`
	);
}
