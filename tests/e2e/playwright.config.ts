import { defineConfig, devices } from '@playwright/test';
import { join } from 'node:path';
import {
	ADMIN_APP,
	ADMIN_CONTROL,
	ADMIN_EMAIL,
	ADMIN_EMAIL_2,
	ADMIN_EMAIL_CSP,
	ADMIN_EMAIL_I18N,
	ADMIN_EMAIL_NO_TOTP,
	ADMIN_HOST,
	ADMIN_HOST_RULES,
	ADMIN_SITE,
	CONTROL,
	CONTROL_DIR,
	DASHBOARD,
	INTERNAL_TOKEN,
	OUTBOX,
	PORTS,
	REPO,
	RUN_DIR,
	SECRET_KEY,
	SPLIT_APP,
	SPLIT_CONTROL,
	SPLIT_HOST_RULES,
	SPLIT_SITE
} from './support/env';

const CI = Boolean(process.env.CI);
const LOGS = join(REPO, 'tests/e2e/.logs');

/** One control plane: fresh SQLite file, `alembic upgrade head`, seed, uvicorn. */
function controlPlane(
	name: string,
	port: number,
	dashboard: string,
	extra: Record<string, string>
) {
	const db = join(RUN_DIR, `${name}.db`);
	return {
		// Server output goes to .logs/<name>.log (uploaded by CI on failure).
		command:
			`mkdir -p ${LOGS} && exec > ${join(LOGS, name)}.log 2>&1; ` +
			'uv run alembic upgrade head && uv run python -m fencepost_control.seed && ' +
			`exec uv run uvicorn fencepost_control.main:app --host 127.0.0.1 --port ${port}`,
		cwd: CONTROL_DIR,
		url: `http://127.0.0.1:${port}/healthz`,
		reuseExistingServer: false,
		timeout: 120_000,
		env: {
			// Never the operator's apps/control/.env (a real Resend key would send mail).
			FENCEPOST_ENV_FILE: '',
			FENCEPOST_ENVIRONMENT: 'test',
			FENCEPOST_DATABASE_URL: `sqlite+aiosqlite:///${db}`,
			FENCEPOST_AUTO_CREATE_DB: 'false',
			FENCEPOST_BASE_URL: `http://127.0.0.1:${port}`,
			FENCEPOST_DASHBOARD_URL: dashboard,
			FENCEPOST_CORS_ORIGINS: dashboard,
			FENCEPOST_SECRET_KEY: SECRET_KEY,
			FENCEPOST_INTERNAL_TOKEN: INTERNAL_TOKEN,
			FENCEPOST_EMAIL_OUTBOX_DIR: join(OUTBOX, name),
			// Every test signs in from 127.0.0.1; the per-email limit stays on.
			FENCEPOST_RATE_LIMIT_LOGIN_PER_IP: '100000',
			// Offline everything: console emailer, FakeStripe, demo stats, memory counters.
			FENCEPOST_RESEND_API_KEY: '',
			FENCEPOST_ALERT_FROM: '',
			FENCEPOST_STRIPE_SECRET_KEY: '',
			FENCEPOST_CLICKHOUSE_URL: '',
			FENCEPOST_CLICKHOUSE_URL_EU: '',
			FENCEPOST_CLICKHOUSE_URL_US: '',
			FENCEPOST_REDIS_URL: '',
			FENCEPOST_ENABLE_SCHEDULER: 'false',
			...extra
		}
	};
}

export default defineConfig({
	testDir: './specs',
	outputDir: './test-results',
	fullyParallel: true,
	forbidOnly: CI,
	retries: CI ? 1 : 0,
	workers: CI ? 3 : 4,
	timeout: 60_000,
	expect: { timeout: 10_000 },
	reporter: CI ? [['list'], ['html', { open: 'never' }]] : [['list']],
	globalTeardown: './support/teardown.ts',
	use: {
		baseURL: DASHBOARD,
		// Force English: selectors use the English accessible names.
		locale: 'en-US',
		timezoneId: 'Europe/Vienna',
		trace: 'retain-on-failure',
		screenshot: 'only-on-failure',
		video: 'off'
	},
	projects: [
		{
			name: 'chromium',
			use: { ...devices['Desktop Chrome'] },
			testIgnore: /(split|admin)\.spec\.ts/
		},
		{
			// Website and product on two hosts (support/env.ts, SPLIT_*).
			name: 'split',
			testMatch: /(split|csp)\.spec\.ts/,
			use: {
				...devices['Desktop Chrome'],
				baseURL: SPLIT_SITE,
				launchOptions: { args: [`--host-resolver-rules=${SPLIT_HOST_RULES}`] }
			}
		},
		{
			// The admin panel on admin.site.test, with its own control plane.
			name: 'admin',
			testMatch: /(admin|csp)\.spec\.ts/,
			use: {
				...devices['Desktop Chrome'],
				baseURL: ADMIN_HOST,
				launchOptions: { args: [`--host-resolver-rules=${ADMIN_HOST_RULES}`] }
			}
		}
	],
	webServer: [
		controlPlane('control', PORTS.control, DASHBOARD, {
			// alerts.webhooks.spec.ts posts to a local receiver (test-only switch)
			// and waits for the queue worker, so it polls often.
			FENCEPOST_WEBHOOK_ALLOW_PRIVATE: 'true',
			FENCEPOST_WEBHOOK_QUEUE_INTERVAL: '0.5'
		}),
		controlPlane('split', PORTS.splitControl, SPLIT_APP, {
			FENCEPOST_BASE_URL: SPLIT_CONTROL,
			FENCEPOST_SITE_URL: SPLIT_SITE,
			FENCEPOST_CORS_ORIGINS: `${SPLIT_APP},${SPLIT_SITE}`
		}),
		controlPlane('admin', PORTS.adminControl, ADMIN_APP, {
			FENCEPOST_BASE_URL: ADMIN_CONTROL,
			FENCEPOST_SITE_URL: ADMIN_SITE,
			FENCEPOST_ADMIN_URL: ADMIN_HOST,
			FENCEPOST_ADMIN_EMAILS: [
				ADMIN_EMAIL,
				ADMIN_EMAIL_2,
				ADMIN_EMAIL_NO_TOTP,
				ADMIN_EMAIL_I18N,
				ADMIN_EMAIL_CSP
			].join(','),
			FENCEPOST_CORS_ORIGINS: `${ADMIN_APP},${ADMIN_SITE}`,
			// Fast enough for a test; the pace itself is covered by pytest.
			FENCEPOST_BROADCAST_PER_SECOND: '20'
		}),
		{
			command: 'node support/serve-dashboard.mjs',
			cwd: join(REPO, 'tests/e2e'),
			url: DASHBOARD,
			reuseExistingServer: false,
			timeout: 240_000,
			stdout: 'ignore',
			env: {
				E2E_DASHBOARDS: [
					`${PORTS.dashboard}=${CONTROL}`,
					`${PORTS.splitDashboard}=${SPLIT_CONTROL}|${SPLIT_SITE}|${SPLIT_APP}`,
					`${PORTS.adminDashboard}=${ADMIN_CONTROL}|${ADMIN_SITE}|${ADMIN_APP}|${ADMIN_HOST}`
				].join(','),
				E2E_SKIP_BUILD: process.env.E2E_SKIP_BUILD ?? ''
			}
		}
	]
});
