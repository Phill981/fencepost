import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import { loadEnv } from 'vite';
import { defineConfig } from 'vitest/config';
import { connectSources } from './src/lib/csp';

export default defineConfig(({ mode }) => {
	const env = { ...loadEnv(mode, process.cwd(), 'PUBLIC_'), ...process.env };
	return {
		plugins: [tailwindcss(), sveltekit()],
		// The two-host setup as the build sees it, for prerendered pages
		// (canonical/OG origin, cross-host links, the pre-paint host guard):
		// prerendering has no $env/dynamic/public. src/lib/hosts/index.ts.
		define: {
			__FP_BUILD_HOSTS__: JSON.stringify({
				site: env.PUBLIC_SITE_URL ?? '',
				app: env.PUBLIC_APP_URL ?? '',
				admin: env.PUBLIC_ADMIN_URL ?? ''
			}),
			// connect-src of the pages' CSP (src/lib/csp.ts).
			__FP_BUILD_CSP_CONNECT__: JSON.stringify(
				connectSources(
					[env.PUBLIC_CONTROL_URL, env.PUBLIC_DECIDE_URL],
					env.FENCEPOST_CSP_CONNECT_SRC ?? ''
				)
			)
		},
		server: {
			// `pnpm dev:split` serves the website on localhost, the product on
			// app.localhost and the admin panel on admin.localhost (any
			// *.localhost resolves to loopback).
			allowedHosts: ['.localhost'],
			// Same-origin control plane for the two-host dev setup: the browser
			// calls /_control/* on whichever host it is on, so the session cookie
			// is first-party there (localhost:8000 would be cross-site for
			// app.localhost). The prefix avoids the SPA's own /r and /fake-stripe.
			proxy: env.FP_DEV_CONTROL_PROXY
				? {
						'/_control': {
							target: env.FP_DEV_CONTROL_PROXY,
							rewrite: (path: string) => path.replace(/^\/_control/, '') || '/'
						}
					}
				: undefined
		},
		test: {
			include: ['src/**/*.{test,spec}.{js,ts}'],
			environment: 'node'
		}
	};
});
