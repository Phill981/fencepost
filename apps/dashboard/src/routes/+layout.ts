import { browser } from '$app/environment';
import { hostRedirect, routeArea } from '$lib/hosts';
import { releaseViewLocale, useLocaleForView } from '$lib/i18n';
import { urlLocale } from '$lib/marketing/lang';
import type { LayoutLoad } from './$types';

// SPA mode: the dashboard renders entirely client-side against the typed API
// client (control plane when configured, deterministic mocks otherwise).
export const ssr = false;
export const prerender = false;

// Website and product on two hosts ($lib/hosts): a page opened on the wrong
// one is replaced by the same path on the right one before anything renders.
export const load: LayoutLoad = async ({ url }) => {
	// A localized marketing page shows the language of its URL (/de/… German),
	// also before hydration; the product goes back to the visitor's own choice.
	const lang = urlLocale(url.pathname);
	if (lang) useLocaleForView(lang);
	else if (routeArea(url.pathname) !== 'site') releaseViewLocale();
	if (!browser) return;
	const here = new URL(url.pathname + url.search, location.origin);
	// `url` has no hash; on the first load it is the address bar's.
	if (location.pathname === url.pathname) here.hash = location.hash;
	const target = hostRedirect(here);
	if (target) {
		location.replace(target);
		await new Promise(() => {});
	}
};
