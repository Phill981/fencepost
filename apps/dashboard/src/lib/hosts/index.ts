/**
 * Website and product on two hosts, the admin panel optionally on a third.
 * With both `PUBLIC_SITE_URL` and `PUBLIC_APP_URL` set (and different), app
 * routes belong on the app origin and marketing routes on the site origin
 * (`./routes.ts`); `PUBLIC_ADMIN_URL` moves the (admin) group (/admin/*) to
 * its own origin, which serves nothing else. Without it /admin stays on the
 * app origin; with either of the first two unset everything stays on the one
 * origin it is served from, exactly as before.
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
import { ADMIN_HOME, APP_HOME, ROUTE_RULES, routeArea } from './routes';

export { ADMIN_HOME, APP_HOME, routeArea, type Area } from './routes';

export interface Hosts {
	/** Origin of the website (no trailing slash). */
	site: string;
	/** Origin of the product. */
	app: string;
	/** Origin of the admin panel; absent = /admin on the product origin. */
	admin?: string;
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

/** The origins, or null for the single-origin setup (an admin origin equal to another is ignored). */
export function parseHosts(
	site: string | undefined,
	app: string | undefined,
	admin?: string | undefined
): Hosts | null {
	const s = originOf(site);
	const a = originOf(app);
	if (!s || !a || s === a) return null;
	const d = originOf(admin);
	return d && d !== s && d !== a ? { site: s, app: a, admin: d } : { site: s, app: a };
}

/**
 * The configured hosts. Prerendering has no dynamic env, so the build reads
 * the values it was built with (vite.config.ts `__FP_BUILD_HOSTS__`).
 */
export function currentHosts(): Hosts | null {
	if (building) {
		const b = __FP_BUILD_HOSTS__;
		return parseHosts(b.site, b.app, b.admin);
	}
	return parseHosts(env.PUBLIC_SITE_URL, env.PUBLIC_APP_URL, env.PUBLIC_ADMIN_URL);
}

/**
 * Where `url` must go instead, or null when it is on the right host. Only
 * acts on the configured origins (an IP, a preview host or a health check
 * is left alone); the app origin's bare `/` leads to the dashboard, the
 * admin origin's to the admin panel.
 */
export function hostRedirect(url: URL, hosts: Hosts | null = currentHosts()): string | null {
	if (!hosts) return null;
	const { site, app, admin } = hosts;
	if (url.origin !== site && url.origin !== app && url.origin !== admin) return null;
	const rest = url.search + url.hash;
	const area = routeArea(url.pathname);
	const adminOrigin = admin ?? app;
	if (area === 'admin') {
		return url.origin !== adminOrigin ? adminOrigin + url.pathname + rest : null;
	}
	if (admin && url.origin === admin) {
		if (url.pathname === '/') return admin + ADMIN_HOME + rest;
		if (area === 'app') return app + url.pathname + rest;
		if (area === 'site') return site + url.pathname + rest;
		return null;
	}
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

/** An admin panel path (`/admin/users`) as a link from anywhere. */
export function adminHref(path: string, hosts: Hosts | null = currentHosts()): string {
	return join(hosts?.admin ?? hosts?.app, path);
}

/** Any site-relative path, absolute on the host it belongs to (others unchanged). */
export function hostHref(path: string, hosts: Hosts | null = currentHosts()): string {
	if (!hosts || !path.startsWith('/') || path.startsWith('//')) return path;
	const area = routeArea(path.split(/[?#]/)[0]);
	if (area === 'admin') return adminHref(path, hosts);
	return area === 'app' ? appHref(path, hosts) : area === 'site' ? siteHref(path, hosts) : path;
}

/**
 * The pre-paint guard as an inline script: the same rules as `hostRedirect`
 * (a test runs both over the same cases), hiding the page and replacing the
 * location before anything renders. Empty without two hosts.
 */
export function hostGuardScript(hosts: Hosts | null = currentHosts()): string {
	if (!hosts) return '';
	const cfg = JSON.stringify({
		s: hosts.site,
		a: hosts.app,
		d: hosts.admin ?? null,
		h: APP_HOME,
		H: ADMIN_HOME,
		r: ROUTE_RULES
	}).replace(/</g, '\\u003c');
	return (
		'(function(c){var L=location,o=L.origin;if(o!==c.s&&o!==c.a&&o!==c.d)return;' +
		"var p=L.pathname.replace(/\\/+$/,'')||'/',r=c.r,D=c.d||c.a;" +
		"function u(l){for(var i=0;i<l.length;i++)if(p===l[i]||p.indexOf(l[i]+'/')===0)return 1;return 0}" +
		'var k=u(r.admin)?3:r.appExact.indexOf(p)>=0||u(r.app)?1:r.siteExact.indexOf(p)>=0||u(r.site)?2:0,t=null;' +
		'if(k===3){if(o!==D)t=D+L.pathname}' +
		"else if(c.d&&o===c.d){if(L.pathname==='/')t=c.d+c.H;else if(k===1)t=c.a+L.pathname;else if(k===2)t=c.s+L.pathname}" +
		'else if(k===1&&o!==c.a)t=c.a+L.pathname;' +
		"else if(k===2&&o!==c.s)t=L.pathname==='/'?c.a+c.h:c.s+L.pathname;" +
		"if(t){document.documentElement.style.visibility='hidden';L.replace(t+L.search+L.hash)}" +
		`})(${cfg})`
	);
}
