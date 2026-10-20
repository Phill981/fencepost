import type { Handle } from '@sveltejs/kit';
import { hostGuardScript } from '$lib/hosts';

// Runs while the build prerenders the marketing pages and writes the SPA shell
// (and per request in `vite dev`): every HTML page gets the pre-paint host
// guard, so a page on the wrong host never shows before it is redirected.
export const handle: Handle = ({ event, resolve }) => {
	const guard = hostGuardScript();
	return resolve(event, {
		transformPageChunk: ({ html }) =>
			html.replace('%fp.hostguard%', guard ? `<script>${guard}</script>` : '')
	});
};
