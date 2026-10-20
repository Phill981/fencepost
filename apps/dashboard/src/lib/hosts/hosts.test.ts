import { readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({}) as Record<string, string | undefined>);
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import { DEFAULT_NEXT, loginHref, safeNext } from '$lib/auth/next';
import {
	adminHref,
	appHref,
	currentHosts,
	hostGuardScript,
	hostHref,
	hostRedirect,
	parseHosts,
	routeArea,
	siteHref,
	type Hosts
} from './index';

const SITE = 'https://fencepost.dev';
const APP = 'https://app.fencepost.dev';
const HOSTS: Hosts = { site: SITE, app: APP };

const ROUTES = join(process.cwd(), 'src/routes');

/** First-level route folders of a group, as paths (`/overview`, `/bots`). */
function sections(dir: string): string[] {
	return readdirSync(dir)
		.filter((name) => statSync(join(dir, name)).isDirectory() && !name.startsWith('['))
		.map((name) => `/${name}`);
}

describe('routeArea', () => {
	it.each([
		['/overview', 'app'],
		['/overview/', 'app'],
		['/traffic', 'app'],
		['/bots', 'app'],
		['/bots/', 'app'],
		['/settings', 'app'],
		['/login', 'app'],
		['/login/verify', 'app'],
		['/signup', 'app'],
		['/onboarding', 'app'],
		['/invite/abc', 'app'],
		['/fake-stripe/checkout/cs_1', 'app'],
		['/fake-stripe/portal/bps_1', 'app'],
		['/', 'site'],
		['/bots/gptbot', 'site'],
		['/crawlers', 'site'],
		['/docs', 'site'],
		['/docs/getting-started', 'site'],
		['/pricing', 'site'],
		['/legal/terms', 'site'],
		['/status', 'site'],
		['/radar', 'site'],
		['/r/tok_123', 'site'],
		['/resources/bot-free-analytics', 'site'],
		['/sitemap.xml', 'site'],
		['/de', 'site'],
		['/de/', 'site'],
		['/de/pricing', 'site'],
		['/de/bots/gptbot', 'site'],
		['/de/docs/getting-started', 'site'],
		['/og/de/bots-gptbot.png', 'site'],
		['/dex', 'any'],
		['/admin', 'admin'],
		['/admin/', 'admin'],
		['/admin/users/usr_1', 'admin'],
		['/admin/login/verify', 'admin'],
		['/adminx', 'any'],
		['/nope', 'any'],
		['/overviewx', 'any'],
		['/loginx', 'any'],
		['/robots.txt', 'any'],
		['/favicon.svg', 'any']
	])('%s → %s', (path, area) => {
		expect(routeArea(path)).toBe(area);
	});

	it('puts every (app) and (auth) screen, /invite and /fake-stripe on the app host', () => {
		const app = [
			...sections(join(ROUTES, '(app)')),
			...sections(join(ROUTES, '(auth)')),
			'/invite/x',
			'/fake-stripe/checkout/x'
		];
		expect(app.length).toBeGreaterThan(15);
		for (const path of app) expect([path, routeArea(path)]).toEqual([path, 'app']);
	});

	it('puts the whole (admin) group under /admin', () => {
		const admin = sections(join(ROUTES, '(admin)'));
		expect(admin).toEqual(['/admin']);
		for (const path of sections(join(ROUTES, '(admin)', 'admin'))) {
			expect(routeArea(`/admin${path}`)).toBe('admin');
		}
	});

	it('puts every (marketing) page, its German twin and the OG cards on the site host', () => {
		const site = [
			...sections(join(ROUTES, '(marketing)')),
			...sections(join(ROUTES, '(marketing)', '[[lang=lang]]'))
		].map((p) => (p === '/bots' ? '/bots/x' : p));
		expect(site).toContain('/pricing');
		for (const path of [...site, '/', '/sitemap.xml', '/og/en/home.png']) {
			expect([path, routeArea(path)]).toEqual([path, 'site']);
		}
		for (const path of [...site, '/']) {
			const de = path === '/' ? '/de' : `/de${path}`;
			expect([de, routeArea(de)]).toEqual([de, 'site']);
		}
	});
});

describe('parseHosts', () => {
	it('needs two different http(s) origins', () => {
		expect(parseHosts(SITE, APP)).toEqual(HOSTS);
		expect(parseHosts(`${SITE}/`, `${APP}/some/path`)).toEqual(HOSTS);
		expect(parseHosts(undefined, APP)).toBeNull();
		expect(parseHosts(SITE, '')).toBeNull();
		expect(parseHosts(SITE, SITE)).toBeNull();
		expect(parseHosts('javascript:alert(1)', APP)).toBeNull();
		expect(parseHosts('not a url', APP)).toBeNull();
	});

	it('reads PUBLIC_SITE_URL and PUBLIC_APP_URL', () => {
		envMock.PUBLIC_SITE_URL = 'http://localhost:5173';
		envMock.PUBLIC_APP_URL = 'http://app.localhost:5173/';
		expect(currentHosts()).toEqual({
			site: 'http://localhost:5173',
			app: 'http://app.localhost:5173'
		});
		envMock.PUBLIC_APP_URL = '';
		expect(currentHosts()).toBeNull();
		delete envMock.PUBLIC_SITE_URL;
		delete envMock.PUBLIC_APP_URL;
	});
});

const REDIRECTS: [string, string | null][] = [
	// app routes on the site host → app host, path + query + hash kept
	[`${SITE}/overview`, `${APP}/overview`],
	[`${SITE}/traffic?range=7d&site=s1#row`, `${APP}/traffic?range=7d&site=s1#row`],
	[`${SITE}/signup?plan=growth`, `${APP}/signup?plan=growth`],
	[`${SITE}/login?next=%2Fbilling`, `${APP}/login?next=%2Fbilling`],
	[`${SITE}/invite/tok`, `${APP}/invite/tok`],
	[`${SITE}/fake-stripe/checkout/cs_1`, `${APP}/fake-stripe/checkout/cs_1`],
	[`${SITE}/bots`, `${APP}/bots`],
	// marketing routes on the app host → site host
	[`${APP}/pricing`, `${SITE}/pricing`],
	[`${APP}/docs/getting-started#install`, `${SITE}/docs/getting-started#install`],
	[`${APP}/bots/gptbot`, `${SITE}/bots/gptbot`],
	[`${APP}/r/tok?view=1`, `${SITE}/r/tok?view=1`],
	[`${APP}/legal/terms?lang=de`, `${SITE}/legal/terms?lang=de`],
	[`${APP}/de/pricing#faq`, `${SITE}/de/pricing#faq`],
	[`${APP}/de`, `${SITE}/de`],
	// the app origin itself opens the dashboard
	[`${APP}/`, `${APP}/overview`],
	[`${APP}/?x=1`, `${APP}/overview?x=1`],
	// right host, unknown path, other origin: stay
	[`${SITE}/`, null],
	[`${SITE}/pricing`, null],
	[`${SITE}/de`, null],
	[`${SITE}/de/bots/gptbot`, null],
	[`${APP}/overview`, null],
	[`${APP}/nope`, null],
	[`${SITE}/nope`, null],
	['http://127.0.0.1:8080/overview', null],
	['https://www.fencepost.dev/overview', null],
	// a crafted path stays on the configured origin
	[`${SITE}//evil.example/overview`, null],
	[`${APP}//evil.example`, null]
];

describe('hostRedirect', () => {
	it.each(REDIRECTS)('%s → %s', (from, to) => {
		expect(hostRedirect(new URL(from), HOSTS)).toBe(to);
	});

	it('never redirects without two hosts', () => {
		expect(hostRedirect(new URL(`${SITE}/overview`), null)).toBeNull();
		expect(hostRedirect(new URL(`${APP}/pricing`), null)).toBeNull();
	});

	it('keeps an odd path on the target origin', () => {
		const to = hostRedirect(new URL(`${APP}/docs//evil.example`), HOSTS);
		expect(to).toBe(`${SITE}/docs//evil.example`);
		expect(new URL(to!).origin).toBe(SITE);
	});
});

describe('hostGuardScript', () => {
	function run(href: string, hosts: Hosts = HOSTS) {
		const url = new URL(href);
		const replaced: string[] = [];
		const location = {
			origin: url.origin,
			pathname: url.pathname,
			search: url.search,
			hash: url.hash,
			replace: (to: string) => replaced.push(to)
		};
		const document = { documentElement: { style: { visibility: '' } } };
		new Function('location', 'document', hostGuardScript(hosts))(location, document);
		return { to: replaced[0] ?? null, hidden: document.documentElement.style.visibility };
	}

	it.each(REDIRECTS)('agrees with hostRedirect: %s → %s', (from, to) => {
		const result = run(from);
		expect(result.to).toBe(to);
		expect(result.hidden).toBe(to ? 'hidden' : '');
	});

	it('is empty in the single-origin setup', () => {
		expect(hostGuardScript(null)).toBe('');
	});

	it('cannot be broken out of with a crafted origin', () => {
		const script = hostGuardScript({ site: SITE, app: 'https://a.test' });
		expect(script).not.toContain('</');
		const evil = hostGuardScript(parseHosts(SITE, 'https://x.test/</script><script>alert(1)'));
		expect(evil).not.toContain('</script>');
	});
});

describe('cross-host links', () => {
	it('are absolute on the host they belong to', () => {
		expect(appHref('/overview', HOSTS)).toBe(`${APP}/overview`);
		expect(appHref('/signup?plan=starter', HOSTS)).toBe(`${APP}/signup?plan=starter`);
		expect(siteHref('/docs', HOSTS)).toBe(`${SITE}/docs`);
		expect(siteHref('/', HOSTS)).toBe(`${SITE}/`);
	});

	it('stay relative on one origin', () => {
		expect(appHref('/overview', null)).toBe('/overview');
		expect(siteHref('/pricing', null)).toBe('/pricing');
		expect(hostHref('/monetize', null)).toBe('/monetize');
	});

	it('hostHref picks the host from the path', () => {
		expect(hostHref('/monetize', HOSTS)).toBe(`${APP}/monetize`);
		expect(hostHref('/settings#whitelabel', HOSTS)).toBe(`${APP}/settings#whitelabel`);
		expect(hostHref('/docs/privacy#public-report', HOSTS)).toBe(
			`${SITE}/docs/privacy#public-report`
		);
		expect(hostHref('/nope', HOSTS)).toBe('/nope');
		expect(hostHref('#faq', HOSTS)).toBe('#faq');
		expect(hostHref('https://example.com/overview', HOSTS)).toBe('https://example.com/overview');
		expect(hostHref('//evil.example/overview', HOSTS)).toBe('//evil.example/overview');
	});
});

describe('next= across hosts', () => {
	it('stays a relative path for the app host', () => {
		expect(safeNext(`${APP}/billing`)).toBe(DEFAULT_NEXT);
		expect(safeNext(`${SITE}/pricing`)).toBe(DEFAULT_NEXT);
		expect(safeNext('/billing?checkout=growth')).toBe('/billing?checkout=growth');
		const href = appHref(loginHref('/invite/tok?x=1'), HOSTS);
		expect(href).toBe(`${APP}/login?next=%2Finvite%2Ftok%3Fx%3D1`);
		const next = new URL(href).searchParams.get('next');
		expect(safeNext(next)).toBe('/invite/tok?x=1');
	});
});

const ADMIN = 'https://admin.fencepost.dev';
const HOSTS3: Hosts = { site: SITE, app: APP, admin: ADMIN };

const REDIRECTS3: [string, string | null][] = [
	// the admin panel lives on its own host, from anywhere
	[`${SITE}/admin`, `${ADMIN}/admin`],
	[`${APP}/admin/users?q=x#t`, `${ADMIN}/admin/users?q=x#t`],
	[`${ADMIN}/admin/legal/privacy`, null],
	// the admin host serves nothing else
	[`${ADMIN}/`, `${ADMIN}/admin`],
	[`${ADMIN}/?x=1`, `${ADMIN}/admin?x=1`],
	[`${ADMIN}/overview`, `${APP}/overview`],
	[`${ADMIN}/login?next=%2Fsettings`, `${APP}/login?next=%2Fsettings`],
	[`${ADMIN}/pricing`, `${SITE}/pricing`],
	[`${ADMIN}/legal/privacy?lang=de`, `${SITE}/legal/privacy?lang=de`],
	[`${ADMIN}/nope`, null],
	// the two other hosts keep their rules
	[`${SITE}/overview`, `${APP}/overview`],
	[`${APP}/pricing`, `${SITE}/pricing`],
	[`${APP}/`, `${APP}/overview`],
	[`${SITE}/`, null],
	['https://evil.example/admin', null],
	[`${ADMIN}//evil.example/admin`, null]
];

describe('three hosts', () => {
	it('parses an optional, distinct admin origin', () => {
		expect(parseHosts(SITE, APP, `${ADMIN}/x`)).toEqual(HOSTS3);
		expect(parseHosts(SITE, APP, '')).toEqual(HOSTS);
		expect(parseHosts(SITE, APP, APP)).toEqual(HOSTS);
		expect(parseHosts(SITE, APP, 'javascript:1')).toEqual(HOSTS);
		expect(parseHosts(undefined, APP, ADMIN)).toBeNull();
	});

	it('reads PUBLIC_ADMIN_URL', () => {
		envMock.PUBLIC_SITE_URL = 'http://localhost:5173';
		envMock.PUBLIC_APP_URL = 'http://app.localhost:5173';
		envMock.PUBLIC_ADMIN_URL = 'http://admin.localhost:5173/';
		expect(currentHosts()).toEqual({
			site: 'http://localhost:5173',
			app: 'http://app.localhost:5173',
			admin: 'http://admin.localhost:5173'
		});
		delete envMock.PUBLIC_SITE_URL;
		delete envMock.PUBLIC_APP_URL;
		delete envMock.PUBLIC_ADMIN_URL;
	});

	it.each(REDIRECTS3)('hostRedirect %s → %s', (from, to) => {
		expect(hostRedirect(new URL(from), HOSTS3)).toBe(to);
	});

	it.each(REDIRECTS3)('the guard agrees: %s → %s', (from, to) => {
		const url = new URL(from);
		const replaced: string[] = [];
		const location = {
			origin: url.origin,
			pathname: url.pathname,
			search: url.search,
			hash: url.hash,
			replace: (t: string) => replaced.push(t)
		};
		const document = { documentElement: { style: { visibility: '' } } };
		new Function('location', 'document', hostGuardScript(HOSTS3))(location, document);
		expect(replaced[0] ?? null).toBe(to);
	});

	it('without an admin origin /admin lives on the app host', () => {
		expect(hostRedirect(new URL(`${SITE}/admin`), HOSTS)).toBe(`${APP}/admin`);
		expect(hostRedirect(new URL(`${APP}/admin/users`), HOSTS)).toBeNull();
		expect(adminHref('/admin', HOSTS)).toBe(`${APP}/admin`);
		expect(adminHref('/admin', null)).toBe('/admin');
	});

	it('links cross to the admin host', () => {
		expect(adminHref('/admin/users', HOSTS3)).toBe(`${ADMIN}/admin/users`);
		expect(hostHref('/admin/legal', HOSTS3)).toBe(`${ADMIN}/admin/legal`);
		expect(hostHref('/settings#mfa', HOSTS3)).toBe(`${APP}/settings#mfa`);
	});
});
