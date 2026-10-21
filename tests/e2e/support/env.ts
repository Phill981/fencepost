/**
 * Ports, URLs and the per-run temp directory, shared by the config (which
 * starts the servers) and the specs. The run directory is created once by the
 * runner process; workers inherit it through E2E_RUN_DIR.
 */
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const REPO = resolve(fileURLToPath(import.meta.url), '../../../..');
export const CONTROL_DIR = join(REPO, 'apps/control');

process.env.E2E_RUN_DIR ??= mkdtempSync(join(tmpdir(), 'fencepost-e2e-'));
export const RUN_DIR = process.env.E2E_RUN_DIR;

const base = Number(process.env.E2E_PORT_BASE ?? 18600);
const host = (port: number) => `http://127.0.0.1:${port}`;

/** Regular deployment: sign-in required. */
export const CONTROL = host(base + 11);
export const DASHBOARD = host(base + 1);

/**
 * Website and product on two hosts (PUBLIC_SITE_URL + PUBLIC_APP_URL), shaped
 * like production: site.test and app.site.test on one dashboard server,
 * control.site.test for the control plane — all one site (site.test), so the
 * SameSite=Lax session cookie travels. Chromium maps the names to 127.0.0.1
 * (`--host-resolver-rules`, the `split` project in playwright.config.ts).
 */
export const SPLIT_SITE = `http://site.test:${base + 3}`;
export const SPLIT_APP = `http://app.site.test:${base + 3}`;
export const SPLIT_CONTROL = `http://control.site.test:${base + 13}`;
/** The same control plane for Node-side setup calls (no custom resolver there). */
export const SPLIT_CONTROL_LOCAL = host(base + 13);
export const SPLIT_HOST_RULES =
	'MAP site.test 127.0.0.1, MAP app.site.test 127.0.0.1, MAP control.site.test 127.0.0.1';

/**
 * The admin panel on its own host (admin.spec.ts), with a control plane of
 * its own: publishing a material privacy change there must not put the
 * re-acceptance dialog in front of the other projects' users.
 */
export const ADMIN_SITE = `http://site.test:${base + 4}`;
export const ADMIN_APP = `http://app.site.test:${base + 4}`;
export const ADMIN_HOST = `http://admin.site.test:${base + 4}`;
export const ADMIN_CONTROL = `http://control.site.test:${base + 14}`;
export const ADMIN_CONTROL_LOCAL = host(base + 14);
/** FENCEPOST_ADMIN_EMAILS of that control plane: one admin per test. */
export const ADMIN_EMAIL = 'owner-admin@e2e.fencepost.dev';
export const ADMIN_EMAIL_2 = 'second-admin@e2e.fencepost.dev';
export const ADMIN_EMAIL_NO_TOTP = 'fresh-admin@e2e.fencepost.dev';
/** The admin of the language sweep (i18n.admin.spec.ts). */
export const ADMIN_EMAIL_I18N = 'i18n-admin@e2e.fencepost.dev';
/** The admin of the CSP check (csp.spec.ts). */
export const ADMIN_EMAIL_CSP = 'csp-admin@e2e.fencepost.dev';
export const ADMIN_HOST_RULES = `${SPLIT_HOST_RULES}, MAP admin.site.test 127.0.0.1`;

export const PORTS = {
	control: base + 11,
	splitControl: base + 13,
	adminControl: base + 14,
	dashboard: base + 1,
	splitDashboard: base + 3,
	adminDashboard: base + 4
};

/** Not the shipped dev values, so nothing here relies on them. */
export const INTERNAL_TOKEN = 'e2e-internal-token';
export const SECRET_KEY = 'e2e-secret-key';

export const OUTBOX = join(RUN_DIR, 'outbox');
