import { defineConfig, devices } from '@playwright/test';

/**
 * Accessibility sweep: axe-core over every route, both themes, both
 * languages (a11y/axe.spec.ts). Runs against the production build served by
 * `vite preview` on the mock API, so it needs no control plane and no Docker.
 * A11Y_BASE_URL points it at an already running server instead.
 */
const PORT = 15232;
const external = process.env.A11Y_BASE_URL;

export default defineConfig({
	testDir: 'a11y',
	timeout: 60_000,
	fullyParallel: true,
	workers: process.env.CI ? 2 : 4,
	reporter: [['list']],
	use: {
		baseURL: external ?? `http://localhost:${PORT}`,
		viewport: { width: 1280, height: 900 },
		...devices['Desktop Chrome']
	},
	projects: [
		{ name: 'chromium', use: { browserName: 'chromium', viewport: { width: 1280, height: 900 } } }
	],
	webServer: external
		? undefined
		: {
				command: `pnpm build && pnpm preview --port ${PORT} --strictPort`,
				port: PORT,
				timeout: 180_000,
				reuseExistingServer: !process.env.CI
			}
});
