import type { Handle } from '@sveltejs/kit';
import { dev } from '$app/environment';
import { withCsp } from '$lib/csp';
import { hostGuardScript } from '$lib/hosts';
import { urlLocale } from '$lib/marketing/lang';

// Runs while the build prerenders the marketing pages and writes the SPA shell
// (and per request in `vite dev`): every HTML page gets the pre-paint host
// guard, so a page on the wrong host never shows before it is redirected. A
// localized marketing page also gets the language of its URL in <html lang>
// and in `%fp.pagelang%`, which keeps the pre-paint script from replacing it
// with the stored choice; every other page (and the SPA shell) leaves it empty.
// Built pages then get their script policy (src/lib/csp.ts); `vite dev` does
// not (Vite's client injects scripts of its own).
export const handle: Handle = ({ event, resolve }) => {
	const guard = hostGuardScript();
	const lang = urlLocale(event.url.pathname) ?? '';
	return resolve(event, {
		transformPageChunk: ({ html }) => {
			const page = html
				.replace('%fp.hostguard%', guard ? `<script>${guard}</script>` : '')
				.replace('<html lang="en">', `<html lang="${lang || 'en'}">`)
				.replace('%fp.pagelang%', lang);
			return dev ? page : withCsp(page, __FP_BUILD_CSP_CONNECT__);
		}
	});
};
